# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Inbound webhooks (teamos_intake_hook): another system posts its own JSON, and a work item is made from it in
any project.

test-plane let another system submit an intake with a key in X-Intake-Key (org/tasks.py, external_intake), in
test-plane's own shape. Here any project gets hooks, as many as it needs (MAX_HOOKS): each has its own address
and secret, and a mapping that says where the work item's name, description, priority, dates, assignees and
external id, and the company's fields, are in the sender's JSON, so a monitoring tool's alert or a form
service's submission becomes a work item as it is sent. A sender that can shape its request as Plane's API
takes it uses that instead (teamos/docs/api.md).

A delivery: POST /api/teamos/hooks/<id>/, a JSON object, with the secret as "Authorization: Bearer <secret>"
or in the header X-TeamOS-Secret. There is no session and no CSRF check: the secret is how a sender gets in, and
the view has its own rate limit (RATE, per hook and sender). Only the secret's SHA-256 is kept, as test-plane
kept its intake keys: it is shown once, when it is made, and making a new one stops the old one at once.

The work item is made by the System user (system.py), through the same checks as Plane's create views: the
template's fields and rules (work_items.check_fields, create_rules.py). It starts from the template's defaults
(title, description, state, priority, labels, assignees); what the mapping finds is put over them. With no
assignee, Plane's default assignee of the project applies, as in Plane's API. With an external id, a delivery
naming one this hook made before updates that work item (its mapped name, description, priority, dates and
fields; people's own changes to its state and assignees are kept) instead of making another.

Who: an admin of the project, or of the workspace, as for templates, sees, adds, changes and removes a project's
hooks and makes a new secret; each change is in the audit trail (area "project").

One standard way in for any source (intake_sources.py, intake_pull.py; teamos/docs/backend.md#inbound-webhooks):
- mode: upsert (make, or update the one made before for the external id), create (only make) or update (only
  update: a record with no work item yet is refused). A clock-in hook is create, its clock-out hook update.
- match_key: hooks of the project with the same match key find each other's work items by external id
  (external_source "teamos-hook:<match key>"); without one a hook finds only its own ("teamos-hook:<its id>").
- adapter: json (the body as it is) or notion (a Notion page made plain: {props.<property name>}).
- records_path: a delivery holding a list of records makes or updates a work item for each, in one answer.
- signature: a sender that signs its body (Notion, GitHub, …) instead of sending the bearer secret.
- pull: the hook fetches records from the source on a schedule (intake_pull.py), through the same mapping.
- A mapping may name {$now}, the time the record was taken (ISO 8601, UTC), for a sender that sends no time.
  Dates take a date or a date and time: a time is moved to the workspace's time zone before its day is kept.

The delivery log (teamos_intake_delivery, record): every delivery to a hook that exists gets a row with its answer,
written after the delivery's own transaction, so a refused one is kept with the reason the sender got. What was
sent is kept with it when it carried the hook's secret and is at most BODY_KEPT bytes. A delivery the rate limit
refused is not logged, so a flood writes nothing; nor is one to an address with no hook. The admin reads the log
on the hook's page (list_deliveries, delivery_of).
"""

import datetime
import hashlib
import html
import json
import re
import secrets
import uuid

from django.core.exceptions import RequestDataTooBig
from django.db import connection, transaction
from django.db.models import Count
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import exceptions, status
from rest_framework.exceptions import ErrorDetail
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from . import intake_sources, surveys, system, work_item_templates, work_items
from .errors import TeamosError, describe
from .field_values import person_name, zone_of
from .intake_sources import Ignored, SourceError, Verification
from .models import IntakeDelivery, IntakeHook, WorkItemTemplate
from .models.intake import DeliveryChannel, DeliveryResult, HookAdapter, HookMode
from .permissions import Access
from .plane import Issue, State, base_host, create_work_item, log_exception, update_work_item
from .views import TeamosView, WorkspaceEndpoint
from .work_tasks import a_text, invalid

NAME_LIMIT, ABOUT_LIMIT, PATTERN_LIMIT, EXTERNAL_ID_LIMIT, WORK_ITEM_NAME_LIMIT = 120, 2000, 500, 255, 255
MAX_HOOKS = 20
MAX_DELIVERY = 256 * 1024  # bytes of JSON
RATE = "120/min"  # deliveries a minute, per hook and sender
BODY_KEPT = 64 * 1024  # bytes of a delivery kept in its log row
LOG_PAGE, LOG_PAGE_MAX = 50, 200  # deliveries in a page of the log
SECRET_PREFIX = "teamos_hook_"
SOURCE_PREFIX = "teamos-hook:"  # a work item's external_source: SOURCE_PREFIX + the hook's match key, or its id
PRIORITIES = ("urgent", "high", "medium", "low", "none")
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
# What a mapping fills, with its name in the reasons. "fields" maps the template's fields by key.
TARGETS = {
    "name": "Name",
    "description": "Description",
    "priority": "Priority",
    "start_date": "Start date",
    "target_date": "Due date",
    "assignees": "Assignees",
    "state": "State",
    "external_id": "External id",
}
MAX_RECORDS = 500  # records one delivery may carry
MODES = {
    "upsert": "Make or update",
    "create": "Only make",
    "update": "Only update (a record with no work item yet is refused)",
}
ADAPTERS = {"json": "JSON, as the sender sends it", "notion": "Notion database"}
NOT_FOUND = "There is no such hook in the {project} project: it may have been removed. Reload the page."


# ---- the secret ------------------------------------------------------------------------------------
def digest(secret):
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def new_secret(hook):
    """A new secret for the hook: only its hash and last four characters are kept. Returns the secret."""
    secret = SECRET_PREFIX + secrets.token_urlsafe(32)
    hook.secret_hash, hook.secret_hint, hook.secret_made_at = digest(secret), secret[-4:], timezone.now()
    return secret


def secret_of(request):
    """The secret a delivery carries, or ""."""
    given = request.headers.get("Authorization") or ""
    if given[:7].lower() == "bearer ":
        return given[7:].strip()
    return (request.headers.get("X-TeamOS-Secret") or "").strip()


# ---- the mapping -----------------------------------------------------------------------------------
def clean_pattern(where, value):
    """A mapping's text for one part of the work item, with the sender's fields in braces: {alert.title}."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise invalid(
            "mapping", f"{where}: write it as text, with the sender's fields in braces, such as {{alert.title}}."
        )
    value = value.strip()
    if len(value) > PATTERN_LIMIT:
        raise invalid("mapping", f"{where} is longer than {PATTERN_LIMIT} characters.")
    if any(not path.strip() for path in PLACEHOLDER.findall(value)):
        raise invalid(
            "mapping", f"{where}: name a field of the sender's JSON between the braces, such as {{alert.title}}."
        )
    if re.search(r"[{}]", PLACEHOLDER.sub("", value)):
        raise invalid("mapping", f'{where}: a brace is not closed in "{value}".')
    return value


def template_in_use(project, template):
    """The template a delivery fills: the hook's own, else the project's default (None: no fields)."""
    return template if template is not None else work_items.template_for(project, None)


def clean_mapping(project, template, raw, mode=HookMode.UPSERT):
    """The mapping as kept: {target: pattern, "fields": {field key: pattern}}, checked against the template. A hook
    that only updates needs no name, but needs the external id it finds its work item by."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise invalid("mapping", 'The mapping must be an object, such as {"name": "{alert.title}"}.')
    unknown = [key for key in raw if key not in TARGETS and key != "fields"]
    if unknown:
        raise invalid(
            "mapping",
            f"The mapping has no {', '.join(f'"{k}"' for k in unknown)}: it fills {', '.join(TARGETS)} and fields.",
        )
    out = {key: pattern for key, what in TARGETS.items() if (pattern := clean_pattern(what, raw.get(key)))}
    using = template_in_use(project, template)
    if mode == HookMode.UPDATE and "external_id" not in out:
        raise invalid(
            "mapping",
            "A hook that only updates finds its work item by external id: map where it is in the sender's JSON, "
            "such as {shift.id}.",
        )
    if mode != HookMode.UPDATE and "name" not in out and not (using and (using.title or "").strip()):
        raise invalid(
            "mapping",
            "Map the work item's name: where its title is in the sender's JSON, such as {alert.title}"
            + (f'. The template "{using.name}" has no title to use instead.' if using else "."),
        )
    fields = raw.get("fields") or {}
    if not isinstance(fields, dict):
        raise invalid("mapping", 'The mapping\'s fields must be an object: {"<field key>": "{its place}"}.')
    if fields:
        if using is None and mode == HookMode.UPDATE:
            raise invalid("mapping", f"The {project.name} project has no template, so a hook has no fields to fill.")
        if using is None:
            raise invalid("mapping", f"The {project.name} project has no template, so a hook has no fields to fill.")
        keys = [field.key for field, _ in work_items.template_fields(using)]
        unknown = [key for key in fields if key not in keys]
        if unknown:
            raise invalid(
                "mapping",
                f'The template "{using.name}" has no field {", ".join(f'"{k}"' for k in unknown)}. '
                f"Its fields are: {', '.join(keys) or 'none'}.",
            )
        cleaned = {key: pattern for key in keys if (pattern := clean_pattern(f'The field "{key}"', fields.get(key)))}
        if cleaned:
            out["fields"] = cleaned
    return out


lookup = intake_sources.lookup  # the value at a dotted path of the sender's JSON (alert.labels.0), or None


def as_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list) and all(not isinstance(v, (dict, list)) for v in value):
        return ", ".join(as_text(v) for v in value if v is not None)
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def render(pattern, payload, keep_type=False):
    """The pattern with each {path} replaced by what the sender sent there. With keep_type, a pattern that is
    one {path} and nothing else gives the value as sent (a number, true or false, a list)."""
    whole = PLACEHOLDER.fullmatch(pattern)
    if keep_type and whole:
        return lookup(payload, whole.group(1))
    return PLACEHOLDER.sub(lambda m: as_text(lookup(payload, m.group(1))), pattern).strip()


def title_from(template, values):
    """The template's title with each {key} or {label} replaced by that field's value, as the web app's create
    form fills it (template-picker.tsx, titleFor)."""
    fields = [field for field, _ in work_items.template_fields(template)]

    def value_of(match):
        wanted = match.group(1).strip().lower()
        field = next((f for f in fields if f.key == wanted or f.label.lower() == wanted), None)
        value = as_text(values.get(field.key)).strip() if field else ""
        return value or match.group(0)

    return PLACEHOLDER.sub(value_of, template.title or "").strip()


def as_html(text):
    """Plain text as a description: a paragraph for each block, a line break for each line."""
    blocks = [block.strip() for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if block.strip()]
    return "".join(f"<p>{html.escape(block).replace(chr(10), '<br>')}</p>" for block in blocks)


def a_day(what, text, workspace):
    """The day of a date, or of a date and time in the workspace's time zone (a clock-in at 23:30 UTC is the next
    day in Dubai)."""
    if len(text) > 10:
        moment = parse_datetime(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text.replace(" ", "T", 1))
        if moment is not None:
            if moment.tzinfo is not None:
                moment = moment.astimezone(zone_of(workspace))
            return moment.date().isoformat()
    try:
        return datetime.date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        raise invalid(
            "mapping", f'{what}: "{text}" is not a date; send it as YYYY-MM-DD, or a date and time.'
        ) from None


def state_id_of(project, text):
    """The project's state with this name (any case) or id."""
    states = State.objects.filter(project=project).exclude(group="triage")
    found = next((st for st in states if st.name.lower() == text.lower() or str(st.id) == text), None)
    if found is None:
        names = ", ".join(st.name for st in states.order_by("sequence"))
        raise invalid("mapping", f'State: the {project.name} project has no state "{text}". Its states are: {names}.')
    return str(found.id)


def assignee_ids(project, raw):
    """The members of the project with these addresses (a list, or text with commas): Plane's ids."""
    if isinstance(raw, list):
        addresses = [as_text(item).strip() for item in raw]
    else:
        addresses = [part.strip() for part in re.split(r"[,;\s]+", as_text(raw))]
    addresses = [a for a in addresses if a]
    members = {m.member.email.lower(): str(m.member_id) for m in work_item_templates.assignable(project)}
    unknown = [a for a in addresses if a.lower() not in members]
    if unknown:
        raise invalid(
            "mapping",
            f"Assignees: nobody who can be assigned in the {project.name} project has the address "
            f"{', '.join(unknown)}.",
        )
    return list(dict.fromkeys(members[a.lower()] for a in addresses))


# ---- hooks, for an admin --------------------------------------------------------------------------
def require_admin(access, project):
    """As for templates: an admin of the project, or of the workspace."""
    if not work_item_templates.can_edit(access, project):
        raise TeamosError(
            f"Only an admin of the {project.name} project, or of the workspace, sees and changes its hooks.",
            code="not_allowed",
            status=403,
        )


def hooks_of(project):
    return IntakeHook.objects.filter(project=project).select_related("template", "created_by", "updated_by")


def hook_of(project, hook_id):
    hook = hooks_of(project).filter(id=hook_id).first()
    if hook is None:
        raise TeamosError(NOT_FOUND.format(project=project.name), code="not_found", status=404)
    return hook


def address(request, hook):
    path = f"/api/teamos/hooks/{hook.id}/"
    try:
        return base_host(request=request, is_app=True).rstrip("/") + path
    except Exception:  # no WEB_URL: the path alone, which the page puts after its own address
        return path


def hook_dict(request, hook):
    template = hook.template if hook.template and hook.template.deleted_at is None else None
    return {
        "id": hook.id,
        "name": hook.name,
        "about": hook.about,
        "template": {"id": template.id, "name": template.name} if template else None,
        "template_removed": bool(hook.template_id and template is None),
        "mapping": hook.mapping,
        "paused": hook.paused,
        "mode": hook.mode,
        "match_key": hook.match_key,
        "adapter": hook.adapter,
        "records_path": hook.records_path,
        "signature": hook.signature,
        "has_signing_key": bool(hook.signing_key),
        "has_credentials": bool(hook.credentials),
        # Notion's token for a new subscription: the admin pastes it into Notion to verify the hook's address.
        "pending_verification_token": intake_sources.unsealed(hook.pending_verification),
        "pull": hook.pull,
        "pulled_at": hook.pulled_at,
        "pull_error": hook.pull_error,
        "pull_since": (hook.pull_state or {}).get("since"),
        "url": address(request, hook),
        "secret_hint": hook.secret_hint,
        "secret_made_at": hook.secret_made_at,
        "created_by_name": person_name(hook.created_by) if hook.created_by else None,
        "updated_by_name": person_name(hook.updated_by) if hook.updated_by else None,
        "created_at": hook.created_at,
        "updated_at": hook.updated_at,
        "last_delivery": hook.deliveries.order_by("-created_at").values("created_at", "result", "status").first(),
    }


def choices(project):
    """What the hook's form offers: the project's templates and their fields, and what a mapping fills."""
    templates = WorkItemTemplate.objects.filter(project=project, deleted_at__isnull=True).order_by(
        "-is_default", "name"
    )
    return {
        "templates": [
            {
                "id": t.id,
                "name": t.name,
                "is_default": t.is_default,
                "title": t.title,
                "fields": [
                    {"key": f.key, "label": f.label, "type": f.type, "required": required}
                    for f, required in work_items.template_fields(t)
                ],
            }
            for t in templates
        ],
        "targets": [{"key": key, "label": label} for key, label in TARGETS.items()],
        "modes": [{"key": key, "label": label} for key, label in MODES.items()],
        "adapters": [{"key": key, "label": label} for key, label in ADAPTERS.items()],
        "limits": {
            "rate": RATE,
            "max_delivery_bytes": MAX_DELIVERY,
            "max_hooks": MAX_HOOKS,
            "max_records": MAX_RECORDS,
            "pull_every_minutes": [intake_sources.PULL_EVERY_MIN, intake_sources.PULL_EVERY_MAX],
        },
    }


def template_given(project, body, current=None):
    if "template_id" not in body:
        return current
    raw = body.get("template_id")
    if raw in (None, ""):
        return None
    try:
        template_id = uuid.UUID(str(raw))
    except ValueError:
        raise invalid("template_id", f'"{raw}" is not a template id.') from None
    template = WorkItemTemplate.objects.filter(project=project, id=template_id, deleted_at__isnull=True).first()
    if template is None:
        raise invalid("template_id", f"The {project.name} project has no such template: it may have been removed.")
    return template


def a_name(project, body, current=None):
    name = a_text(body, "name", "Name", NAME_LIMIT, required=True)
    taken = IntakeHook.objects.filter(project=project, name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid("name", f'The {project.name} project already has a hook called "{name}".', status=409)
    return name


def a_flag(body, key, what):
    value = body.get(key)
    if not isinstance(value, bool):
        raise invalid(key, f"{what} must be true or false.")
    return value


def a_choice(body, key, choices, what):
    value = body.get(key)
    if value not in choices.values:
        raise invalid(key, f"{what}: one of {', '.join(choices.values)}.")
    return value


def apply_settings(hook, body):
    """The source settings in body, checked, on the hook (not saved): mode, match key, adapter, records path,
    signature and its key, credentials and pull. Keys and credentials are kept encrypted and never shown again;
    "" or null for one removes it."""
    if "mode" in body:
        hook.mode = a_choice(body, "mode", HookMode, "Mode")
    if "match_key" in body:
        hook.match_key = intake_sources.clean_match_key(body.get("match_key"))
    adapter_changed = "adapter" in body and body.get("adapter") != hook.adapter
    if "adapter" in body:
        hook.adapter = a_choice(body, "adapter", HookAdapter, "Adapter")
    if "records_path" in body:
        hook.records_path = intake_sources.a_path("Records", body.get("records_path"))
    if "signature" in body or adapter_changed:
        hook.signature = intake_sources.clean_signature(
            hook.adapter, body.get("signature", {} if adapter_changed else hook.signature)
        )
    if "signing_key" in body:
        key = body.get("signing_key")
        if key in (None, ""):
            hook.signing_key = None
        elif not isinstance(key, str) or len(key) > 500:
            raise invalid("signing_key", "Signing key: the text the sender signs with, at most 500 characters.")
        else:
            hook.signing_key = intake_sources.sealed(key.strip())
    if "credentials" in body or adapter_changed:
        raw = body.get("credentials") if "credentials" in body else None
        hook.credentials = intake_sources.sealed(intake_sources.clean_credentials(hook.adapter, raw)) if raw else None
    if "pull" in body or adapter_changed:
        pull = intake_sources.clean_pull(hook.adapter, body.get("pull") if "pull" in body else {})
        where = ("url", "database_id", "method", "body", "records_path")
        if any(pull.get(k) != (hook.pull or {}).get(k) for k in where):
            hook.pull_state, hook.pull_error = {}, None  # another source: start from its beginning
        hook.pull = pull
    if "pending_verification" in body and body.get("pending_verification") in (None, ""):
        hook.pending_verification = None
    if hook.adapter == HookAdapter.NOTION and hook.records_path:
        raise invalid("records_path", "Records: a Notion hook reads Notion's pages itself; leave it empty.")


def trail(hook):
    """What the audit trail shows of a hook. Of a key or credentials, only the end of the encrypted text, which
    changes whenever they do and tells nothing of them."""
    return {
        "name": hook.name,
        "about": hook.about,
        "template": hook.template.name if hook.template else None,
        "mapping": hook.mapping,
        "paused": hook.paused,
        "secret_hint": hook.secret_hint,
        "mode": hook.mode,
        "match_key": hook.match_key,
        "adapter": hook.adapter,
        "records_path": hook.records_path,
        "signature": hook.signature,
        "signing_key": hook.signing_key[-6:] if hook.signing_key else None,
        "credentials": hook.credentials[-6:] if hook.credentials else None,
        "pull": hook.pull,
    }


def as_object(body):
    if not isinstance(body, dict):
        raise invalid(None, "Send it as a JSON object.")
    return body


def list_hooks(request, access, project_id):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    return {
        "project": {"id": project.id, "name": project.name, "identifier": project.identifier},
        "hooks": [hook_dict(request, hook) for hook in hooks_of(project).order_by("name")],
        **choices(project),
    }


def add_hook(request, access, project_id, body):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    body = as_object(body)
    if IntakeHook.objects.filter(project=project).count() >= MAX_HOOKS:
        raise invalid(None, f"The {project.name} project has {MAX_HOOKS} hooks: remove one first.", status=409)
    with transaction.atomic():
        template = template_given(project, body)
        hook = IntakeHook(
            workspace=access.workspace,
            project=project,
            name=a_name(project, body),
            about=a_text(body, "about", "What it is for", ABOUT_LIMIT),
            template=template,
            paused=a_flag(body, "paused", "Paused") if "paused" in body else False,
            created_by=access.user,
            updated_by=access.user,
        )
        apply_settings(hook, {"adapter": HookAdapter.JSON, **body} if "adapter" not in body else body)
        hook.mapping = clean_mapping(project, template, body.get("mapping"), hook.mode)
        secret = new_secret(hook)
        hook.save()
        access.record(
            "project",
            "hook_added",
            "intake_hook",
            hook.id,
            f'Added the hook "{hook.name}" to the {project.name} project',
            after=trail(hook),
        )
    return {"hook": hook_dict(request, hook), "secret": secret}


def change_hook(request, access, project_id, hook_id, body):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    body = as_object(body)
    with transaction.atomic():
        hook = hook_of(project, hook_id)
        before = trail(hook)
        if "name" in body:
            hook.name = a_name(project, body, hook)
        if "about" in body:
            hook.about = a_text(body, "about", "What it is for", ABOUT_LIMIT)
        apply_settings(hook, body)
        if "template_id" in body or "mapping" in body or "mode" in body:
            current = hook.template if hook.template and hook.template.deleted_at is None else None
            hook.template = template_given(project, body, current)
            hook.mapping = clean_mapping(project, hook.template, body.get("mapping", hook.mapping), hook.mode)
        if "paused" in body:
            hook.paused = a_flag(body, "paused", "Paused")
        after = trail(hook)
        changed = [key for key in after if after[key] != before[key]]
        if not changed and "pending_verification" in body:
            hook.save(update_fields=["pending_verification", "updated_at"])  # the admin copied it into Notion
        if changed:
            hook.updated_by = access.user
            hook.save()
            words = {
                "about": "what it is for",
                "match_key": "match key",
                "records_path": "where its records are",
                "signing_key": "signing key",
                "pull": "what it pulls",
            }
            if "paused" in changed:
                words["paused"] = "paused" if hook.paused else "turned back on"
            access.record(
                "project",
                "hook_changed",
                "intake_hook",
                hook.id,
                f'Changed the hook "{hook.name}" of the {project.name} project: '
                + ", ".join(words.get(key, key) for key in changed),
                before={key: before[key] for key in changed},
                after={key: after[key] for key in changed},
            )
    return {"hook": hook_dict(request, hook)}


def replace_secret(request, access, project_id, hook_id):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    with transaction.atomic():
        hook = hook_of(project, hook_id)
        old_hint = hook.secret_hint
        secret = new_secret(hook)
        hook.updated_by = access.user
        hook.save()
        access.record(
            "project",
            "hook_secret_replaced",
            "intake_hook",
            hook.id,
            f'Made a new secret for the hook "{hook.name}" of the {project.name} project; the old one '
            f"(…{old_hint}) no longer works",
            before={"secret_hint": old_hint},
            after={"secret_hint": hook.secret_hint},
        )
    return {"hook": hook_dict(request, hook), "secret": secret}


def remove_hook(access, project_id, hook_id):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    with transaction.atomic():
        hook = hook_of(project, hook_id)
        name, before = hook.name, trail(hook)
        hook.delete()
        access.record(
            "project",
            "hook_removed",
            "intake_hook",
            hook_id,
            f'Removed the hook "{name}" from the {project.name} project',
            before=before,
        )
    return {
        "removed": hook_id,
        "message": f'Removed the hook "{name}" and its delivery log. Its address no longer takes deliveries; '
        "the work items it made stay.",
    }


# ---- a delivery -----------------------------------------------------------------------------------
def refused(message, code, status_code=status.HTTP_400_BAD_REQUEST):
    return TeamosError(message, code=code, status=status_code)


class Outcome:
    """What became of one record of a delivery of several, or of a pull: one row in the log."""

    def __init__(self, status_code, result, code=None, reason=None, issue=None, external_id=None):
        self.status, self.result, self.code, self.reason = status_code, result, code, reason
        self.issue, self.external_id = issue, external_id

    def as_answer(self):
        item = None
        if self.issue is not None:
            item = {"id": self.issue.id, "sequence_id": self.issue.sequence_id, "name": self.issue.name}
        return {
            "result": self.result,
            "code": self.code,
            "reason": self.reason,
            "external_id": self.external_id,
            "work_item": item,
        }


class Seen:
    """What is known of a delivery as it goes, for its row in the log (record)."""

    def __init__(self, channel=DeliveryChannel.PUSH):
        self.hook = None
        self.channel = channel
        self.trusted = False  # it carried the hook's secret, or its signature
        self.secret_body = False  # what was sent is itself a secret (Notion's verification token): never kept
        self.raw = None  # the body, once read
        self.external_id = None
        self.issue = None
        self.outcomes = []  # a row each, for a delivery of several records; none: one row from the answer


def hook_for_delivery(hook_id, request, seen):
    hook = IntakeHook.objects.select_related("project", "project__workspace", "template").filter(id=hook_id).first()
    seen.hook = hook
    if hook is None:
        raise refused(
            "There is no hook at this address: it may have been removed. Ask for its new address.",
            "not_found",
            status.HTTP_404_NOT_FOUND,
        )
    if intake_sources.signed(hook):
        signed_by_sender(hook, request, seen)
    else:
        bearer(hook, request)
    seen.trusted = True
    project = hook.project
    if hook.paused:
        raise refused(
            f'The hook "{hook.name}" is paused: an admin of the {project.name} project turns it back on.',
            "paused",
            status.HTTP_409_CONFLICT,
        )
    if project.archived_at is not None or project.deleted_at is not None:
        raise refused(
            f"The {project.name} project is archived: it takes no new work items.", "archived", status.HTTP_409_CONFLICT
        )
    return hook


def signed_by_sender(hook, request, seen):
    """A signed hook: the body must carry a valid signature. Before a Notion hook has its key, it takes Notion's
    verification request alone, unsigned, and keeps its token as the key (deliver)."""
    raw = raw_of(request, seen)
    if intake_sources.signature_ok(hook, raw, request.headers):
        return
    if hook.adapter == HookAdapter.NOTION and not hook.signing_key:
        try:
            body = json.loads(raw or b"null")
        except ValueError:
            body = None
        if intake_sources.notion_verification(hook, body):
            seen.secret_body = True
            return
        raise refused(
            "This Notion hook is not verified yet: create the subscription in Notion with this address, and an "
            "admin of the project copies the token Notion sends into Notion.",
            "not_verified",
            status.HTTP_401_UNAUTHORIZED,
        )
    header = (hook.signature or intake_sources.NOTION_SIGNATURE)["header"]
    if not hook.signing_key:
        raise refused(
            f'The hook "{hook.name}" checks signatures but has no signing key: an admin of the project adds it.',
            "no_signing_key",
            status.HTTP_409_CONFLICT,
        )
    raise refused(
        f"The signature in {header} is missing or does not match the body: check the sender's signing key.",
        "wrong_signature",
        status.HTTP_403_FORBIDDEN,
    )


def bearer(hook, request):
    given = secret_of(request)
    if not given:
        raise refused(
            'This hook needs its secret: send it as "Authorization: Bearer <secret>" or in the header X-TeamOS-Secret.',
            "no_secret",
            status.HTTP_401_UNAUTHORIZED,
        )
    if not secrets.compare_digest(hook.secret_hash, digest(given)):
        raise refused(
            "This is not the hook's secret: it may have been replaced by a new one. Ask an admin of the project "
            "for it.",
            "wrong_secret",
            status.HTTP_403_FORBIDDEN,
        )


def size_of(request):
    """The delivery's size as its sender said it (Content-Length), before reading it."""
    try:
        return max(0, int(request.META.get("CONTENT_LENGTH") or 0))
    except ValueError:
        return 0


def raw_of(request, seen):
    """The body as sent, read once."""
    if seen.raw is not None:
        return seen.raw
    too_large = refused(
        f"The delivery is larger than {MAX_DELIVERY // 1024} KB.", "too_large", status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    )
    if size_of(request) > MAX_DELIVERY:
        raise too_large  # not read: Plane refuses to read a body over its own limit (FILE_SIZE_LIMIT)
    try:
        raw = request.body or b""
    except RequestDataTooBig:
        raise too_large from None
    seen.raw = raw
    if len(raw) > MAX_DELIVERY:
        raise too_large
    return raw


def payload_of(request, seen):
    raw = raw_of(request, seen)
    try:
        payload = json.loads(raw or b"null")
    except ValueError as problem:
        raise refused(f"The delivery is not JSON: {problem}.", "not_json") from None
    if not isinstance(payload, dict):
        raise refused("Send the delivery as a JSON object: {…}.", "not_json")
    return payload


def plane_values(hook, payload):
    """What the mapping finds in the payload, as Plane's create request takes it. A part the delivery leaves
    empty is left out: a new work item takes the template's default for it, and one being updated keeps its own."""
    mapping, project, out = hook.mapping, hook.project, {}
    if "name" in mapping and (name := render(mapping["name"], payload)):
        out["name"] = short(name)
    if "description" in mapping and (text := render(mapping["description"], payload)):
        out["description_html"] = as_html(text)
    if "priority" in mapping and (word := render(mapping["priority"], payload).lower()):
        if word not in PRIORITIES:
            raise invalid("mapping", f'Priority: "{word}" is not one of Plane\'s: {", ".join(PRIORITIES)}.')
        out["priority"] = word
    for key in ("start_date", "target_date"):
        if key in mapping and (text := render(mapping[key], payload)):
            out[key] = a_day(TARGETS[key], text, project.workspace)
    if "state" in mapping and (text := render(mapping["state"], payload)):
        out["state_id"] = state_id_of(project, text)
    if "assignees" in mapping:
        ids = assignee_ids(project, render(mapping["assignees"], payload, keep_type=True))
        if ids:
            out["assignee_ids"] = ids
    return out


def field_values_of(hook, payload):
    return {key: render(pattern, payload, keep_type=True) for key, pattern in hook.mapping.get("fields", {}).items()}


def external_id_of(hook, payload):
    if "external_id" not in hook.mapping:
        return None
    text = render(hook.mapping["external_id"], payload)
    if len(text) > EXTERNAL_ID_LIMIT:
        raise invalid("mapping", f"External id: at most {EXTERNAL_ID_LIMIT} characters.")
    return text or None


def short(name):
    name = " ".join(name.split())
    return name if len(name) <= WORK_ITEM_NAME_LIMIT else name[: WORK_ITEM_NAME_LIMIT - 1].rstrip() + "…"


def answer_for(request, hook, issue, created):
    project = hook.project
    key = f"{project.identifier}-{issue.sequence_id}"
    try:
        url = f"{base_host(request=request, is_app=True).rstrip('/')}/{project.workspace.slug}/browse/{key}/"
    except Exception:
        url = f"/{project.workspace.slug}/browse/{key}/"
    return {"created": created, "work_item": {"id": issue.id, "key": key, "name": issue.name, "url": url}}


def fill_from(hook, missing):
    """Where a required field missing from a delivery is given: the hook's mapping and the sender's JSON."""
    it = "it" if len(missing) == 1 else "them"
    return (
        f'This delivery has no value for {it}: check where the hook "{hook.name}" maps {it} from, and that the '
        "sender sends it."
    )


def make(hook, actor, access, template, payload, external_id):
    project = hook.project
    data = plane_values(hook, payload)
    values = field_values_of(hook, payload)
    if template is not None:
        data.setdefault("description_html", template.description_html or "<p></p>")
        if template.state_id:
            data.setdefault("state_id", str(template.state_id))
        if template.priority:
            data.setdefault("priority", template.priority)
        labels = [str(i) for i in template.labels.values_list("id", flat=True)]
        if labels:
            data["label_ids"] = labels
        if "assignee_ids" not in data:
            members = {str(m.member_id) for m in work_item_templates.assignable(project)}
            data["assignee_ids"] = [
                str(i) for i in template.assignees.values_list("id", flat=True) if str(i) in members
            ]
    if not data.get("assignee_ids"):
        default = str(project.default_assignee_id) if project.default_assignee_id else None
        members = {str(m.member_id) for m in work_item_templates.assignable(project)}
        data["assignee_ids"] = [default] if default in members else []
    if not data.get("name") and template is not None:
        data["name"] = title_from(template, values)
    if not data.get("name"):
        said = hook.mapping.get("name")
        raise invalid(
            "mapping",
            f'The work item has no name: the mapping\'s name, "{said}", found nothing in this delivery.'
            if said
            else "The work item has no name: map where its title is in the sender's JSON.",
        )
    data["name"] = short(data["name"])
    if external_id:
        data["external_source"], data["external_id"] = source_of(hook), external_id
    if refusal_ := surveys.priority_refusal(project, data, creating=True):
        raise refused(refusal_.data["error"], refusal_.data["error_code"], refusal_.status_code)
    refusal_, found = work_items.check_fields(
        access, project, template, values, data["assignee_ids"], fill=lambda missing: fill_from(hook, missing)
    )
    if refusal_ is not None:
        raise refused(refusal_.data["error"], refusal_.data["error_code"], refusal_.status_code)
    issue = create_work_item(actor, project, data, origin="teamos-hook")
    work_items.store(found, issue)
    return issue


def update(hook, actor, access, issue, payload):
    project = hook.project
    data = plane_values(hook, payload)
    data.pop("assignee_ids", None)  # people's own changes to who has it are kept
    if refusal_ := surveys.priority_refusal(project, data, creating=False):
        raise refused(refusal_.data["error"], refusal_.data["error_code"], refusal_.status_code)
    if data:
        issue = update_work_item(actor, issue, data, origin="teamos-hook")
    values = field_values_of(hook, payload)
    rows = {row.field.key: row for row in work_items.rows_of(issue)}
    missing = [key for key, value in values.items() if key not in rows and value not in (None, "")]
    if missing:
        raise refused(
            f"{project.identifier}-{issue.sequence_id} has no field {', '.join(missing)}: it was made from a template "
            f"without {'it' if len(missing) == 1 else 'them'}. Add the field to the template the work item is made "
            "from (a clock-in's template holds its clock-out field too).",
            "no_such_field",
            status.HTTP_409_CONFLICT,
        )
    kept = {key: value for key, value in values.items() if key in rows}
    if kept:
        work_items.change(access, project, issue, {"values": kept})
    return issue


def source_of(hook):
    """The external_source of the work items a hook makes and finds: its match key's, or its own."""
    return SOURCE_PREFIX + (hook.match_key or str(hook.id))


def context_of(hook):
    """(actor, access, template) a record of the hook is applied with: the System user, and the template."""
    project = hook.project
    if hook.template_id and (hook.template is None or hook.template.deleted_at is not None):
        raise refused(
            f"The template this hook fills was removed from the {project.name} project: an admin of the project "
            "chooses another for the hook.",
            "template_removed",
            status.HTTP_409_CONFLICT,
        )
    actor = system.system_user(project.workspace)
    return actor, Access.of(actor, project.workspace.slug), template_in_use(project, hook.template)


def with_builtins(record, now):
    """The record with what any mapping may name besides the sender's own: {$now}."""
    return {**record, "$now": now.isoformat().replace("+00:00", "Z")}


def apply_record(hook, context, record, seen, now=None):
    """Make or update the work item for one record, as the hook's mode allows. Returns (work item, created);
    raises a refusal with its reason. seen.issue and seen.external_id say how far it got."""
    actor, access, template = context
    project = hook.project
    record = with_builtins(record, now or timezone.now())
    external_id = external_id_of(hook, record)
    seen.external_id = external_id
    if hook.mode == HookMode.UPDATE and not external_id:
        said = hook.mapping.get("external_id")
        raise refused(
            f'The hook "{hook.name}" only updates, and finds its work item by external id: "{said}" found nothing '
            "in this record.",
            "no_external_id",
        )
    with transaction.atomic():
        existing = None
        if external_id:
            source = source_of(hook)
            # One record at a time for this source and id, so two sent at once make one work item, not two.
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"{source}:{external_id}"])
            existing = (
                Issue.objects.select_for_update()
                .filter(project=project, external_source=source, external_id=external_id)
                .first()
            )
        if existing is not None:
            seen.issue = existing
            key = f"{project.identifier}-{existing.sequence_id}"
            if hook.mode == HookMode.CREATE:
                raise refused(
                    f'{key} was made for "{external_id}" already, and the hook "{hook.name}" only makes work items.',
                    "already_made",
                    status.HTTP_409_CONFLICT,
                )
            if existing.archived_at is not None:
                raise refused(
                    f'{key}, which was made for "{external_id}", is archived: restore it in Plane for a delivery to '
                    "update it.",
                    "archived",
                    status.HTTP_409_CONFLICT,
                )
            issue = update(hook, actor, access, existing, record)
            seen.issue = issue
            return issue, False
        if hook.mode == HookMode.UPDATE:
            others = f'with the match key "{hook.match_key}"' if hook.match_key else "itself"
            raise refused(
                f'No work item of the {project.name} project was made for "{external_id}" by this hook or the hooks '
                f'{others}, and the hook "{hook.name}" only updates. Send the record that makes it first (a '
                "clock-in before its clock-out).",
                "no_match",
                status.HTTP_404_NOT_FOUND,
            )
        issue = make(hook, actor, access, template, record, external_id)
        seen.issue = issue
    return issue, True


def outcome_of(problem, seen):
    """A refused record as a row in the log, with the reason the sender would have read (errors.describe, which
    also logs an unexpected error)."""
    status_code, body, _ = describe(problem)
    issue = seen.issue if seen.issue is not None and seen.issue.pk else None
    code = body.get("code")
    code = code if isinstance(code, str) else "error"
    return Outcome(
        status_code, DeliveryResult.REFUSED, code[:40], str(body.get("error") or ""), issue, seen.external_id
    )


def apply_records(hook, context, records, channel, now=None):
    """Each record in a savepoint of its own, so one refused leaves the others done. [Outcome]."""
    outcomes = []
    for record in records:
        seen = Seen(channel)
        try:
            with transaction.atomic():
                issue, created = apply_record(hook, context, record, seen, now)
            result = DeliveryResult.CREATED if created else DeliveryResult.UPDATED
            outcomes.append(Outcome(201 if created else 200, result, issue=issue, external_id=seen.external_id))
        except Exception as problem:
            outcomes.append(outcome_of(problem, seen))
    return outcomes


def counts_of(outcomes):
    counts = {result: 0 for result in DeliveryResult.values}
    for outcome in outcomes:
        counts[outcome.result] += 1
    return counts


def deliver(request, hook_id, seen):
    hook = hook_for_delivery(hook_id, request, seen)
    payload = payload_of(request, seen)
    try:
        records = intake_sources.push_records(hook, payload)
    except Verification as verification:
        if hook.signing_key:
            raise refused(
                f'The hook "{hook.name}" is verified already. To subscribe Notion again, an admin of the project '
                "removes its signing key first.",
                "verified_already",
                status.HTTP_409_CONFLICT,
            ) from None
        token = intake_sources.sealed(verification.token)
        hook.signing_key = hook.pending_verification = token
        hook.save(update_fields=["signing_key", "pending_verification", "updated_at"])
        reason = "Notion's verification token is kept: an admin of the project copies it from the hook into Notion."
        seen.outcomes.append(Outcome(200, DeliveryResult.IGNORED, "verification", reason))
        return Response({"ignored": True, "reason": reason}, status=status.HTTP_200_OK)
    except Ignored as ignored:
        seen.outcomes.append(Outcome(200, DeliveryResult.IGNORED, ignored.code, ignored.reason))
        return Response({"ignored": True, "reason": ignored.reason}, status=status.HTTP_200_OK)
    except SourceError as problem:
        raise refused(
            f"The hook could not read the source: {problem}", "source_error", status.HTTP_502_BAD_GATEWAY
        ) from None
    context = context_of(hook)
    if len(records) > MAX_RECORDS:
        raise refused(f"The delivery holds {len(records)} records: at most {MAX_RECORDS} at a time.", "too_many")
    if not hook.records_path and len(records) == 1:
        # One record, answered as it always was: the work item, or the reason it was refused.
        issue, created = apply_record(hook, context, records[0], seen)
        return Response(
            answer_for(request, hook, issue, created=created),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
    seen.outcomes = apply_records(hook, context, records, DeliveryChannel.PUSH)
    return Response(
        {"counts": counts_of(seen.outcomes), "records": [outcome.as_answer() for outcome in seen.outcomes]},
        status=status.HTTP_200_OK,
    )


def log_rows(hook, outcomes, channel, sender=None, size=0, body=None):
    """A row in the hook's log for each outcome; what was sent is kept with the first only."""
    IntakeDelivery.objects.bulk_create(
        [
            IntakeDelivery(
                workspace_id=hook.workspace_id,
                hook_id=hook.id,
                channel=channel,
                status=outcome.status,
                result=outcome.result,
                code=outcome.code,
                reason=outcome.reason,
                work_item=outcome.issue if outcome.issue is not None and outcome.issue.pk else None,
                external_id=(outcome.external_id or "")[:EXTERNAL_ID_LIMIT] or None,
                sender=sender,
                size=size,
                body=body if i == 0 else None,
            )
            for i, outcome in enumerate(outcomes)
        ]
    )


def record(request, seen, response):
    """The delivery's rows in the log, once its answer is known. They are written after the delivery's own
    transaction, so a refused delivery is kept with its reason. A failure here is logged and changes no answer."""
    if seen.hook is None:
        return
    outcomes = seen.outcomes
    if not outcomes:
        data = response.data if isinstance(response.data, dict) else {}
        if response.status_code < 400:
            created = response.status_code == status.HTTP_201_CREATED
            result, code, reason = (DeliveryResult.CREATED if created else DeliveryResult.UPDATED), None, None
        else:
            result = DeliveryResult.REFUSED
            code = str(data.get("code") or "error")[:40]
            reason = str(data.get("error") or "")
        issue = seen.issue if seen.issue is not None and seen.issue.pk else None
        outcomes = [Outcome(response.status_code, result, code, reason, issue, seen.external_id)]
    raw = seen.raw
    keep = seen.trusted and not seen.secret_body and raw is not None and len(raw) <= BODY_KEPT
    try:
        log_rows(
            seen.hook,
            outcomes,
            seen.channel,
            sender=(DeliveryRate().get_ident(request) or "")[:100] or None,
            size=len(raw) if raw is not None else size_of(request),
            body=raw.decode("utf-8", errors="replace") if keep else None,
        )
    except Exception as problem:  # the hook removed meanwhile, or the database: the sender still gets its answer
        log_exception(problem)


# ---- the delivery log, for an admin ------------------------------------------------------------------
def delivery_dict(delivery, slug, with_body=False):
    issue, project = delivery.work_item, delivery.hook.project
    item = None
    if issue is not None:
        key = f"{project.identifier}-{issue.sequence_id}"
        item = {
            "id": issue.id,
            "key": key,
            "name": issue.name,
            "url": f"/{slug}/browse/{key}/",
            "gone": "deleted" if issue.deleted_at else "archived" if issue.archived_at else None,
        }
    answer = {
        "id": delivery.id,
        "at": delivery.created_at,
        "channel": delivery.channel,
        "status": delivery.status,
        "result": delivery.result,
        "code": delivery.code,
        "reason": delivery.reason,
        "work_item": item,
        "external_id": delivery.external_id,
        "sender": delivery.sender,
        "size": delivery.size,
        "body_kept": delivery.body is not None,
    }
    if with_body:
        answer["body"] = delivery.body
        answer["body_note"] = (
            None
            if delivery.body is not None
            else "Not kept: it did not carry the hook's secret, or its signature."
            if delivery.code in ("no_secret", "wrong_secret", "wrong_signature", "not_verified", "no_signing_key")
            else "Not kept: what Notion sent is the hook's new signing key."
            if delivery.code == "verification"
            else "Not kept: it was pulled from the source."
            if delivery.channel == DeliveryChannel.PULL
            else f"Not kept: it is larger than {BODY_KEPT // 1024} KB."
            if delivery.size > BODY_KEPT
            else "Not kept."
        )
    return answer


def list_deliveries(access, project_id, hook_id, query):
    """A page of the hook's log, newest first. Query: result (created, updated or refused), before (a delivery's
    time, for the next page), limit."""
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    hook = hook_of(project, hook_id)
    rows = IntakeDelivery.objects.filter(hook=hook).select_related("work_item", "hook__project")
    result = (query.get("result") or "").strip()
    if result:
        if result not in DeliveryResult.values:
            raise invalid("result", f'Result: choose one of {", ".join(DeliveryResult.values)}, not "{result}".')
        rows = rows.filter(result=result)
    before = (query.get("before") or "").strip()
    if before:
        moment = parse_datetime(before)
        if moment is None:
            raise invalid("before", f'Before: "{before}" is not a time; send a delivery\'s "at" as it came.')
        rows = rows.filter(created_at__lt=moment)
    try:
        limit = min(LOG_PAGE_MAX, max(1, int(query.get("limit") or LOG_PAGE)))
    except ValueError:
        raise invalid("limit", f"Limit: a number from 1 to {LOG_PAGE_MAX}.") from None
    page = list(rows.order_by("-created_at")[: limit + 1])
    counts = dict(
        IntakeDelivery.objects.filter(hook=hook)
        .values_list("result")
        .annotate(n=Count("id"))
        .values_list("result", "n")
    )
    return {
        "deliveries": [delivery_dict(d, project.workspace.slug) for d in page[:limit]],
        "more": len(page) > limit,
        "counts": {r: counts.get(r, 0) for r in DeliveryResult.values},
    }


def delivery_of(access, project_id, hook_id, delivery_id):
    project = work_items.project_of(access, project_id)
    require_admin(access, project)
    hook = hook_of(project, hook_id)
    delivery = (
        IntakeDelivery.objects.select_related("work_item", "hook__project").filter(hook=hook, id=delivery_id).first()
    )
    if delivery is None:
        raise TeamosError(
            "There is no such delivery in this hook's log: it may have been removed with old entries. Reload the page.",
            code="not_found",
            status=status.HTTP_404_NOT_FOUND,
        )
    return delivery_dict(delivery, project.workspace.slug, with_body=True)


# ---- the endpoints ----------------------------------------------------------------------------------
class DeliveryRate(SimpleRateThrottle):
    """RATE deliveries a minute for each hook and sender's address, in Plane's cache."""

    def get_rate(self):
        return RATE

    def get_cache_key(self, request, view):
        return f"teamos_hook_{view.kwargs.get('hook_id')}_{self.get_ident(request)}"


class HookDelivery(TeamosView):
    """POST /api/teamos/hooks/<id>/: a delivery from another system. No session: the hook's secret."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [DeliveryRate]

    def throttled(self, request, wait):
        exc = exceptions.Throttled(wait)
        seconds = max(1, int(wait or 1))
        exc.detail = ErrorDetail(
            f"Too many deliveries to this hook: at most {RATE.split('/')[0]} a minute from one sender. Send it "
            f"again in {seconds} second{'s' if seconds != 1 else ''}.",
            "throttled",
        )
        raise exc

    def post(self, request, hook_id):
        seen = Seen()
        try:
            response = deliver(request, hook_id, seen)
        except Exception as exc:
            response = self.handle_exception(exc)
        record(request, seen, response)
        return response


class HookList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/projects/<project_id>/hooks/: the project's hooks, with what
    their form offers, and a new one (its secret is in the answer, this once)."""

    def get(self, request, slug, project_id):
        return Response(list_hooks(request, self.access, project_id), status=status.HTTP_200_OK)

    def post(self, request, slug, project_id):
        return Response(add_hook(request, self.access, project_id, request.data), status=status.HTTP_201_CREATED)


class HookDetail(WorkspaceEndpoint):
    """GET, PATCH, DELETE /api/teamos/workspaces/<slug>/projects/<project_id>/hooks/<id>/."""

    def get(self, request, slug, project_id, hook_id):
        project = work_items.project_of(self.access, project_id)
        require_admin(self.access, project)
        return Response({"hook": hook_dict(request, hook_of(project, hook_id))}, status=status.HTTP_200_OK)

    def patch(self, request, slug, project_id, hook_id):
        answer = change_hook(request, self.access, project_id, hook_id, request.data)
        return Response(answer, status=status.HTTP_200_OK)

    def delete(self, request, slug, project_id, hook_id):
        return Response(remove_hook(self.access, project_id, hook_id), status=status.HTTP_200_OK)


class HookSecret(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/projects/<project_id>/hooks/<id>/secret/: a new secret, shown this
    once; the old one stops working."""

    def post(self, request, slug, project_id, hook_id):
        return Response(replace_secret(request, self.access, project_id, hook_id), status=status.HTTP_200_OK)


class HookDeliveries(WorkspaceEndpoint):
    """GET …/projects/<project_id>/hooks/<id>/deliveries/: the hook's delivery log, newest first."""

    def get(self, request, slug, project_id, hook_id):
        return Response(
            list_deliveries(self.access, project_id, hook_id, request.query_params), status=status.HTTP_200_OK
        )


class HookDeliveryDetail(WorkspaceEndpoint):
    """GET …/projects/<project_id>/hooks/<id>/deliveries/<delivery_id>/: one delivery, with what was sent."""

    def get(self, request, slug, project_id, hook_id, delivery_id):
        return Response(delivery_of(self.access, project_id, hook_id, delivery_id), status=status.HTTP_200_OK)
