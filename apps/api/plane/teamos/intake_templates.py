# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Intake templates: the forms that open a parent record (a claim, a case) and its first tasks. Rebuilt from
test-plane's org/tasks.py (its custom_intake_template table and the "Intake templates" tab of
static/admin.html).

A template has a name, what it is for, the fields its form asks for (the workspace's own, company_fields.py),
a title pattern that names them by key or label ("Claim {reference}: {customer}"), and the task types it
starts, in order. Each of those must have a default department, since its first task is made for it.

Every member of the workspace reads the templates (the Tasks page offers them); an admin of the workspace, or
a role that may manage the company set-up, adds, changes and retires them, each change in the audit trail (area
"settings"). Filling one in comes with the Tasks project; the key another system sends comes with inbound
webhooks.
"""

import re

from django.db import transaction
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .company_fields import FIELD_TYPES, RELOAD, clean_fields, fields_of_workspace, save_field_uses, uses_dict
from .errors import TeamosError
from .models import IntakeTemplate, IntakeTemplateField, IntakeTemplateFirstType
from .task_types import active_types, can_edit, invalid, require_edit, text, uuid_of
from .views import WorkspaceEndpoint

NAME_LIMIT, DESCRIPTION_LIMIT, TITLE_LIMIT = 120, 1000, 250
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
GONE = "This intake template no longer exists: it may have been retired. Reload the page."


def active_templates(workspace):
    return IntakeTemplate.objects.filter(workspace=workspace, retired_at__isnull=True)


def as_dict(template):
    uses = IntakeTemplateField.objects.filter(template=template).select_related("field").order_by("position")
    first = IntakeTemplateFirstType.objects.filter(template=template).select_related("task_type").order_by("position")
    return {
        "id": template.id,
        "name": template.name,
        "description": template.description,
        "title_pattern": template.title_pattern,
        "fields": uses_dict(uses),
        "first_types": [{"id": f.task_type_id, "name": f.task_type.name} for f in first],
        "updated_at": template.updated_at,
    }


def listing(access):
    return {
        "can_edit": can_edit(access),
        "templates": [as_dict(t) for t in active_templates(access.workspace).order_by(Lower("name"))],
        "options": {
            "fields": fields_of_workspace(access.workspace),
            "field_types": FIELD_TYPES,
            "task_types": [
                {"id": t.id, "name": t.name, "has_department": t.default_department_id is not None}
                for t in active_types(access.workspace).order_by(Lower("name"))
            ],
        },
    }


def template_of(access, template_id):
    template = active_templates(access.workspace).filter(id=template_id).first()
    if template is None:
        raise TeamosError(GONE, code="not_found", status=404)
    return template


def clean(access, body, current=None):
    if not isinstance(body, dict):
        raise invalid(None, "Send the intake template as a JSON object.")
    if current is not None:
        was = as_dict(current)
        was["fields"] = [{"field_id": str(f["field_id"]), "required": f["required"]} for f in was["fields"]]
        was["first_type_ids"] = [str(t["id"]) for t in was.pop("first_types")]
        body = {**was, **body}
    name = text(body, "name", "The intake template's name", NAME_LIMIT, required=True)
    taken = active_templates(access.workspace).filter(name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid("name", f'There is already an intake template called "{name}".', status=409, code="taken")
    fields = clean_fields(access.workspace, body.get("fields"), what="intake template")
    title = text(body, "title_pattern", "The title", TITLE_LIMIT, required=True)
    keys = set()
    for _field, key, label, _kind, _options, _required in fields:
        keys.add(key)
        keys.add(label.lower())
    for placeholder in PLACEHOLDER.findall(title):
        if " ".join(placeholder.split()).lower() not in keys:
            raise invalid(
                "title_pattern", f"The title uses {{{placeholder}}}, which is not one of this template's fields."
            )
    ids = body.get("first_type_ids")
    if ids in (None, ""):
        ids = []
    if not isinstance(ids, list):
        raise invalid("first_type_ids", "first_type_ids must be a list of task type ids.")
    types = {t.id: t for t in active_types(access.workspace)}
    first, seen = [], set()
    for value in ids:
        task_type = types.get(uuid_of(value))
        if task_type is None:
            raise invalid("first_type_ids", f"A task type chosen no longer exists: {RELOAD}.")
        if task_type.id in seen:
            continue
        if task_type.default_department_id is None:
            raise invalid(
                "first_type_ids",
                f'"{task_type.name}" has no default department, so an intake cannot start with it: give it one first.',
            )
        seen.add(task_type.id)
        first.append(task_type)
    if not first:
        raise invalid("first_type_ids", "Choose at least one task type the intake starts.")
    return {
        "name": name,
        "description": text(body, "description", "What it is for", DESCRIPTION_LIMIT),
        "title_pattern": title,
        "fields": fields,
        "first_types": first,
    }


def save(access, template, values):
    for key in ("name", "description", "title_pattern"):
        setattr(template, key, values[key])
    template.save()
    save_field_uses(
        access.workspace,
        values["fields"],
        IntakeTemplateField.objects.filter(template=template),
        lambda field, required, position: IntakeTemplateField.objects.create(
            template=template, field=field, required=required, position=position
        ),
    )
    IntakeTemplateFirstType.objects.filter(template=template).delete()
    for position, task_type in enumerate(values["first_types"]):
        IntakeTemplateFirstType.objects.create(template=template, task_type=task_type, position=position)


def trail(template):
    out = as_dict(template)
    return {
        "name": out["name"],
        "title_pattern": out["title_pattern"],
        "fields": [{"label": f["label"], "type": f["type"], "required": f["required"]} for f in out["fields"]],
        "first_types": [t["name"] for t in out["first_types"]],
    }


WORDS = {"name": "name", "title_pattern": "title", "fields": "fields", "first_types": "first tasks"}


def add(access, body):
    require_edit(access, "intake templates")
    values = clean(access, body)
    with transaction.atomic():
        template = IntakeTemplate(workspace=access.workspace)
        save(access, template, values)
        access.record(
            "settings",
            "intake_template_added",
            "intake_template",
            template.id,
            f'Added the intake template "{template.name}"',
            after=trail(template),
        )
    return as_dict(template)


def change(access, template_id, body):
    require_edit(access, "intake templates")
    with transaction.atomic():
        template = IntakeTemplate.objects.select_for_update().get(id=template_of(access, template_id).id)
        before = trail(template)
        values = clean(access, body, template)
        name = template.name
        save(access, template, values)
        after = trail(template)
        changed = [WORDS[k] for k in WORDS if before[k] != after[k]]
        if changed:
            access.record(
                "settings",
                "intake_template_changed",
                "intake_template",
                template.id,
                f'Changed the intake template "{name}": {", ".join(changed)}',
                before=before,
                after=after,
            )
    return as_dict(template)


def retire(access, template_id):
    require_edit(access, "intake templates")
    with transaction.atomic():
        template = template_of(access, template_id)
        before = trail(template)
        template.retired_at = timezone.now()
        # A key another system sends stops working with it.
        template.key_hash = template.key_hint = None
        template.save(update_fields=["retired_at", "key_hash", "key_hint", "updated_at"])
        access.record(
            "settings",
            "intake_template_retired",
            "intake_template",
            template.id,
            f'Retired the intake template "{template.name}"',
            before=before,
        )
    return {
        "retired": True,
        "message": f'Retired "{template.name}". What it opened stays; it can no longer be filled in.',
    }


class IntakeTemplateList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/intake-templates/."""

    def get(self, request, slug):
        return Response(listing(self.access), status=status.HTTP_200_OK)

    def post(self, request, slug):
        return Response(add(self.access, request.data), status=status.HTTP_201_CREATED)


class IntakeTemplateDetail(WorkspaceEndpoint):
    """PATCH, DELETE /api/teamos/workspaces/<slug>/intake-templates/<id>/ (DELETE retires it)."""

    def patch(self, request, slug, template_id):
        return Response(change(self.access, template_id, request.data), status=status.HTTP_200_OK)

    def delete(self, request, slug, template_id):
        return Response(retire(self.access, template_id), status=status.HTTP_200_OK)
