# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Work item templates of a project: what a new work item starts with, and the fields it asks for.
Rebuilt from test-plane's org/templates.py (its custom_work_item_template table) and
static/worktemplates.html.

Plane Community Edition has no templates and no custom fields. A template belongs to one project and holds
a name, what it is for, a title, a description, a state, a priority, labels, and who is assigned: chosen
people, or the holder of a role of the org chart. Its fields are the workspace's own (models/fields.py),
shared by every template that uses them: a field is added by naming it on a template, and another template
that names a field with the same label uses that one. Each template says which of its fields are required.

Every member of the project (and every admin of the workspace) reads the project's templates; its admins,
and the workspace's, add, change and remove them, each change written to the audit trail (area "project").
Picking a template in Plane's create form, and refusing a work item without its required fields, come with
the next rows of the plan.
"""

import re

from django.db import transaction
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .errors import TeamosError
from .models import Field, FieldOption, Role, WorkItemTemplate, WorkItemTemplateField
from .models.base import Priority
from .plane import ROLE, Label, Project, ProjectMember, State, validate_html_content
from .views import WorkspaceEndpoint

# The field types a template offers (the model has more, for later rows).
FIELD_TYPES = {"text": "Text", "number": "Number", "date": "Date", "choice": "Choice"}
NAME_LIMIT, ABOUT_LIMIT, TITLE_LIMIT = 80, 300, 255
FIELD_LABEL_LIMIT, OPTION_LIMIT = 60, 80
MAX_FIELDS, MAX_OPTIONS = 30, 50
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
GONE = "This template no longer exists: it may have been removed. Reload the page."
RELOAD = "reload the page and choose again"


def invalid(field, message, status=400, code="invalid"):
    return TeamosError(message, code=code, status=status, fields={field: message} if field else None)


# ---- who may do what ----------------------------------------------------------------------------
def project_of(access, project_id):
    project = Project.objects.filter(id=project_id, workspace=access.workspace, archived_at__isnull=True).first()
    if project is None:
        raise TeamosError(
            f"There is no such project in the {access.workspace.name} workspace.", code="not_found", status=404
        )
    return project


def project_role(project, user):
    return (
        ProjectMember.objects.filter(project=project, member=user, is_active=True)
        .values_list("role", flat=True)
        .first()
    )


def can_read(access, project):
    return access.is_admin or project_role(project, access.user) is not None


def can_edit(access, project):
    return access.is_admin or project_role(project, access.user) == ROLE.ADMIN.value


def require_read(access, project):
    if not can_read(access, project):
        raise TeamosError(
            f"You are not a member of the {project.name} project, so you cannot see its templates.",
            code="not_allowed",
            status=403,
        )


def require_edit(access, project):
    if not can_edit(access, project):
        raise TeamosError(
            f"Only an admin of the {project.name} project, or of the workspace, adds, changes and removes its "
            "templates.",
            code="not_allowed",
            status=403,
        )


# ---- what a template may choose from ------------------------------------------------------------
def states_of(project):
    return State.objects.filter(project=project, is_triage=False).exclude(group="triage").order_by("sequence")


def assignable(project):
    """The people Plane lets be assigned in the project: active members with the role Member or Admin."""
    return ProjectMember.objects.filter(
        project=project,
        is_active=True,
        role__gte=ROLE.MEMBER.value,
        member__is_active=True,
        member__is_bot=False,
    ).select_related("member")


def person_name(user):
    return " ".join(x for x in (user.first_name, user.last_name) if x) or user.display_name or user.email


def roles_with_holders(access, project, role_ids=None):
    """Roles of the org chart with who holds each today (its acting holder while it is vacant), in the order
    given (every role, by department and name, when role_ids is None). in_project: whether the holder's login
    can be assigned in the project."""
    rolemap = access.rolemap
    members = {str(m.member_id) for m in assignable(project)}

    def department(role):
        return (rolemap.departments.get(role["department_id"]) or {}).get("name") or ""

    roles = {str(role_id): role for role_id, role in rolemap.roles.items()}
    if role_ids is None:
        ordered = sorted(roles.values(), key=lambda r: (department(r).lower(), r["name"].lower()))
        role_ids = [str(r["id"]) for r in ordered]
    out = []
    for role_id in role_ids:
        role = roles.get(str(role_id))
        if not role:
            continue
        out.append(
            {
                "id": str(role_id),
                "name": role["name"],
                "department": department(role) or None,
                "holders": [
                    {
                        "user_id": p.get("user_id"),
                        "name": p["full_name"],
                        "in_project": bool(p.get("user_id")) and str(p["user_id"]) in members,
                    }
                    for p in rolemap.effective_holders(role["id"])
                ],
            }
        )
    return out


def field_dict(field, options=None):
    return {
        "id": field.id,
        "key": field.key,
        "label": field.label,
        "type": field.type,
        "options": [
            {"id": o.id, "label": o.label}
            for o in (options if options is not None else field.options.filter(retired_at__isnull=True))
        ],
    }


def fields_of_workspace(workspace):
    fields = Field.objects.filter(workspace=workspace, retired_at__isnull=True, type__in=list(FIELD_TYPES))
    return [field_dict(f) for f in fields.order_by(Lower("label"))]


def options_of(access, project):
    return {
        "states": [
            {"id": s.id, "name": s.name, "group": s.group, "color": s.color, "is_default": s.default}
            for s in states_of(project)
        ],
        "labels": [
            {"id": label.id, "name": label.name, "color": label.color}
            for label in Label.objects.filter(project=project).order_by("sort_order", Lower("name"))
        ],
        "people": [
            {"id": m.member_id, "name": person_name(m.member), "display_name": m.member.display_name, "role": m.role}
            for m in sorted(assignable(project), key=lambda m: (m.member.display_name or "").lower())
        ],
        "roles": roles_with_holders(access, project),
        "fields": fields_of_workspace(access.workspace),
    }


# ---- reading ------------------------------------------------------------------------------------
def templates_of(project):
    return (
        WorkItemTemplate.objects.filter(project=project, deleted_at__isnull=True)
        .select_related("updated_by")
        .order_by("-is_default", Lower("name"))
    )


def template_fields(template):
    uses = WorkItemTemplateField.objects.filter(template=template).select_related("field").order_by("position")
    out = []
    for use in uses:
        row = field_dict(use.field)
        row["field_id"] = row.pop("id")
        row["required"] = use.required
        out.append(row)
    return out


def as_dict(access, project, template):
    role_ids = [str(r) for r in template.assignee_roles.order_by(Lower("name")).values_list("id", flat=True)]
    roles = roles_with_holders(access, project, role_ids) if role_ids else []
    updated_by = template.updated_by
    return {
        "id": template.id,
        "project_id": template.project_id,
        "name": template.name,
        "about": template.about,
        "is_default": template.is_default,
        "title": template.title,
        "description_html": template.description_html,
        "state_id": template.state_id,
        "priority": template.priority,
        "label_ids": sorted(str(i) for i in template.labels.values_list("id", flat=True)),
        "assignee_ids": sorted(str(i) for i in template.assignees.values_list("id", flat=True)),
        "assignee_required": template.assignee_required,
        "assignee_role_ids": role_ids,
        "assignee_roles": roles,
        # The user ids that may be assigned under the template's role rule; None means anyone.
        "assignee_allowed": [h["user_id"] for r in roles for h in r["holders"] if h["in_project"]]
        if role_ids
        else None,
        "fields": template_fields(template),
        "created_at": template.created_at,
        "updated_at": template.updated_at,
        "updated_by_name": (updated_by.display_name or updated_by.first_name) if updated_by else None,
    }


def listing(access, project):
    require_read(access, project)
    return {
        "project": {"id": project.id, "name": project.name, "identifier": project.identifier},
        "can_edit": can_edit(access, project),
        "templates": [as_dict(access, project, t) for t in templates_of(project)],
        "options": options_of(access, project),
        "field_types": FIELD_TYPES,
    }


def template_of(access, project, template_id):
    template = WorkItemTemplate.objects.filter(id=template_id, project=project, deleted_at__isnull=True).first()
    if template is None:
        raise TeamosError(GONE, code="not_found", status=404)
    return template


# ---- checking what is sent ----------------------------------------------------------------------
def text(body, key, what, limit, required=False):
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise invalid(key, f"{what}: type it.")
        return None
    if not isinstance(value, str):
        raise invalid(key, f"{what} must be text.")
    value = value.strip()
    if len(value) > limit:
        raise invalid(key, f"{what} is longer than {limit} characters.")
    return value


def boolean(body, key, what):
    value = body.get(key, False)
    if not isinstance(value, bool):
        raise invalid(key, f"{what} must be true or false.")
    return value


def id_list(body, key):
    value = body.get(key) or []
    if not isinstance(value, list):
        raise invalid(key, f"{key} must be a list of ids.")
    out = []
    for item in value:
        item = str(item)
        if not re.fullmatch(r"[0-9a-fA-F-]{32,36}", item):
            raise invalid(key, f"{key} must be a list of ids.")
        if item.lower() not in out:
            out.append(item.lower())
    return out


def known(ids, queryset, key, what):
    """The ids, once each is one of the queryset's; else the reason."""
    found = {str(i) for i in queryset.filter(id__in=ids).values_list("id", flat=True)}
    missing = [i for i in ids if i not in found]
    if missing:
        many = (
            f"{len(missing)} of the {what} chosen no longer belong"
            if len(missing) > 1
            else f"One of the {what} chosen no longer belongs"
        )
        raise invalid(key, f"{many} to this project: {RELOAD}.")
    return ids


def key_for(label, taken):
    """A field key from its label: Policy number -> policy_number, unique in the workspace."""
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:36] or "field"
    if not base[0].isalpha():
        base = f"f_{base}"[:36]
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def clean_options(label, raw):
    if not isinstance(raw, list):
        raise invalid("fields", f'The options of "{label}" must be a list.')
    out = []
    for option in raw:
        option = " ".join(str(option).split())
        if not option or option.lower() in (o.lower() for o in out):
            continue
        if len(option) > OPTION_LIMIT:
            raise invalid("fields", f'An option of "{label}" is longer than {OPTION_LIMIT} characters.')
        out.append(option)
    if len(out) > MAX_OPTIONS:
        raise invalid("fields", f'The choice field "{label}" has more than {MAX_OPTIONS} options.')
    return out


def clean_fields(workspace, value):
    """[(field or None, key, label, type, options, required)]: an existing field of the workspace, or one to add."""
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise invalid("fields", "fields must be a list.")
    if len(value) > MAX_FIELDS:
        raise invalid("fields", f"A template has at most {MAX_FIELDS} fields.")
    active = Field.objects.filter(workspace=workspace, retired_at__isnull=True)
    by_id = {str(f.id): f for f in active}
    by_label = {f.label.lower(): f for f in by_id.values()}
    taken = {f.key for f in by_id.values()}
    out, seen = [], set()
    for n, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise invalid("fields", f"Field {n} must be an object.")
        required = item.get("required", False)
        if not isinstance(required, bool):
            raise invalid("fields", f"required of field {n} must be true or false.")
        field = None
        if item.get("field_id"):
            field = by_id.get(str(item["field_id"]).lower())
            if field is None:
                raise invalid("fields", f"Field {n} is no longer one of this workspace's fields: {RELOAD}.")
            label, kind = field.label, field.type
        else:
            label = " ".join(str(item.get("label") or "").split())
            if not label:
                raise invalid("fields", f"Field {n} has no name.")
            if len(label) > FIELD_LABEL_LIMIT:
                raise invalid("fields", f'The field name "{label[:FIELD_LABEL_LIMIT]}…" is longer than 60 characters.')
            kind = item.get("type") or "text"
            if kind not in FIELD_TYPES:
                raise invalid("fields", f'The field "{label}" has an unknown type: use {", ".join(FIELD_TYPES)}.')
            field = by_label.get(label.lower())
            if field is not None and field.type != kind:
                raise invalid(
                    "fields",
                    f'This workspace already has a field called "{field.label}", of the type '
                    f"{FIELD_TYPES.get(field.type, field.type)}. Choose that one as it is, or give the new field "
                    "another name.",
                )
        if kind not in FIELD_TYPES:
            raise invalid("fields", f'The field "{label}" is of a type templates do not offer yet.')
        if label.lower() in seen:
            raise invalid("fields", f'Two fields are called "{label}": each field of a template needs its own name.')
        seen.add(label.lower())
        options = clean_options(label, item.get("options") or []) if kind == "choice" else []
        if kind == "choice" and not options and (field is None or not field.options.filter(retired_at__isnull=True)):
            raise invalid("fields", f'The choice field "{label}" needs at least one option.')
        if field is None:
            # The key a new field will get, so the title may name it already.
            key = key_for(label, taken)
            taken.add(key)
        else:
            key = field.key
        out.append((field, key, label, kind, options, required))
    return out


def clean(access, project, body, current=None):
    """Everything a template will hold: the current one's values (on a change) with the body's over them."""
    if not isinstance(body, dict):
        raise invalid(None, "Send the template as a JSON object.")
    if current is not None:
        was = as_dict(access, project, current)
        was["fields"] = [{"field_id": str(f["field_id"]), "required": f["required"]} for f in was["fields"]]
        body = {**was, **body}
    name = text(body, "name", "The template's name", NAME_LIMIT, required=True)
    if "\n" in name:
        raise invalid("name", "The template's name must be one line.")
    fields = clean_fields(access.workspace, body.get("fields"))
    title = text(body, "title", "The title", TITLE_LIMIT)
    keys = set()
    for _field, key, label, _kind, _options, _required in fields:
        keys.add(key)
        keys.add(label.lower())
    for placeholder in PLACEHOLDER.findall(title or ""):
        if " ".join(placeholder.split()).lower() not in keys:
            raise invalid("title", f"The title uses {{{placeholder}}}, which is not one of this template's fields.")
    state_id = body.get("state_id") or None
    if state_id and not states_of(project).filter(id=state_id).exists():
        raise invalid("state_id", f"The state chosen no longer belongs to this project: {RELOAD}.")
    priority = body.get("priority") or None
    if priority is not None and priority not in Priority.values:
        raise invalid("priority", f"The priority must be one of: {', '.join(Priority.values)}.")
    label_ids = known(id_list(body, "label_ids"), Label.objects.filter(project=project), "label_ids", "labels")
    assignee_ids = id_list(body, "assignee_ids")
    found = {str(m.member_id) for m in assignable(project).filter(member_id__in=assignee_ids)}
    if any(i not in found for i in assignee_ids):
        raise invalid("assignee_ids", f"Someone chosen can no longer be assigned in this project: {RELOAD}.")
    role_ids = id_list(body, "assignee_role_ids")
    if role_ids:
        if any(r not in {str(k) for k in access.rolemap.roles} for r in role_ids):
            raise invalid(
                "assignee_role_ids", f"The role chosen for the assignee is no longer in the org chart: {RELOAD}."
            )
        if assignee_ids:
            raise invalid(
                "assignee_role_ids", "Choose either the assignees or a role whose holder is assigned, not both."
            )
    description = body.get("description_html")
    if description is not None and not isinstance(description, str):
        raise invalid("description_html", "The description must be HTML text.")
    ok, problem, description = validate_html_content(description or "")
    if not ok:
        raise invalid("description_html", f"The description cannot be kept: {problem}.")
    if description and not re.sub(r"<[^>]*>", "", description).strip() and "<hr" not in description:
        description = None
    return {
        "name": name,
        "about": text(body, "about", "What the template is for", ABOUT_LIMIT),
        "is_default": boolean(body, "is_default", "Default for this project"),
        "title": title,
        "description_html": description or None,
        "state_id": state_id,
        "priority": priority,
        "label_ids": label_ids,
        "assignee_ids": assignee_ids,
        "assignee_required": boolean(body, "assignee_required", "An assignee is required"),
        "assignee_role_ids": role_ids,
        "fields": fields,
    }


# ---- writing ------------------------------------------------------------------------------------
def name_taken(project, name, but=None):
    rows = WorkItemTemplate.objects.annotate(lower_name=Lower("name")).filter(
        project=project, deleted_at__isnull=True, lower_name=name.lower()
    )
    return rows.exclude(id=but).exists() if but else rows.exists()


def save_fields(workspace, template, fields):
    """The template's fields as cleaned: a new label adds a field to the workspace, and a choice field gets
    the options it did not have yet (an option is never taken away here: other templates may use it)."""
    WorkItemTemplateField.objects.filter(template=template).delete()
    for position, (field, key, label, kind, options, required) in enumerate(fields):
        if field is None:
            field = Field.objects.create(workspace=workspace, key=key, label=label, type=kind)
        if kind == "choice":
            have = {o.label.lower() for o in field.options.filter(retired_at__isnull=True)}
            last = field.options.count()
            for option in options:
                if option.lower() not in have:
                    FieldOption.objects.create(field=field, label=option, position=last)
                    have.add(option.lower())
                    last += 1
        WorkItemTemplateField.objects.create(template=template, field=field, required=required, position=position)


def apply(template, values, user):
    for key in (
        "name",
        "about",
        "is_default",
        "title",
        "description_html",
        "state_id",
        "priority",
        "assignee_required",
    ):
        setattr(template, key, values[key])
    template.updated_by = user
    template.save()
    template.labels.set(values["label_ids"])
    template.assignees.set(values["assignee_ids"])
    template.assignee_roles.set(Role.objects.filter(id__in=values["assignee_role_ids"]))


def trail(access, project, template):
    """What the audit trail keeps of a template: its settings, and its fields by name."""
    row = as_dict(access, project, template)
    out = {k: row[k] for k in ("name", "about", "is_default", "title", "state_id", "priority")}
    out.update({k: row[k] for k in ("label_ids", "assignee_ids", "assignee_required", "assignee_role_ids")})
    out["fields"] = [{"label": f["label"], "type": f["type"], "required": f["required"]} for f in row["fields"]]
    return out


def unset_default(project, but=None):
    rows = WorkItemTemplate.objects.filter(project=project, is_default=True, deleted_at__isnull=True)
    if but:
        rows = rows.exclude(id=but)
    rows.update(is_default=False, updated_at=timezone.now())


def add(access, project, body):
    require_edit(access, project)
    values = clean(access, project, body)
    with transaction.atomic():
        if name_taken(project, values["name"]):
            raise invalid(
                "name", f'The {project.name} project already has a template called "{values["name"]}".', 409, "conflict"
            )
        if values["is_default"]:
            unset_default(project)
        template = WorkItemTemplate(workspace=access.workspace, project=project, created_by=access.user)
        apply(template, values, access.user)
        save_fields(access.workspace, template, values["fields"])
        access.record(
            "project",
            "template_created",
            "work_item_template",
            template.id,
            f'Added the work item template "{template.name}" to the {project.name} project',
            after=trail(access, project, template),
        )
    return as_dict(access, project, template)


def change(access, project, template_id, body):
    require_edit(access, project)
    with transaction.atomic():
        template = (
            WorkItemTemplate.objects.select_for_update()
            .filter(id=template_id, project=project, deleted_at__isnull=True)
            .first()
        )
        if template is None:
            raise TeamosError(GONE, code="not_found", status=404)
        before = trail(access, project, template)
        values = clean(access, project, body, template)
        if name_taken(project, values["name"], but=template.id):
            raise invalid(
                "name", f'The {project.name} project already has a template called "{values["name"]}".', 409, "conflict"
            )
        if values["is_default"] and not template.is_default:
            unset_default(project, but=template.id)
        apply(template, values, access.user)
        save_fields(access.workspace, template, values["fields"])
        after = trail(access, project, template)
        if after != before:
            access.record(
                "project",
                "template_changed",
                "work_item_template",
                template.id,
                f'Changed the work item template "{template.name}" of the {project.name} project',
                before=before,
                after=after,
            )
    return as_dict(access, project, template)


def remove(access, project, template_id):
    require_edit(access, project)
    with transaction.atomic():
        template = (
            WorkItemTemplate.objects.select_for_update()
            .filter(id=template_id, project=project, deleted_at__isnull=True)
            .first()
        )
        if template is None:
            raise TeamosError(GONE, code="not_found", status=404)
        before = trail(access, project, template)
        template.deleted_at = timezone.now()
        template.is_default = False
        template.updated_by = access.user
        template.save(update_fields=["deleted_at", "is_default", "updated_by", "updated_at"])
        access.record(
            "project",
            "template_removed",
            "work_item_template",
            template.id,
            f'Removed the work item template "{template.name}" from the {project.name} project',
            before=before,
        )
    return {"removed": True, "message": f'Removed "{template.name}". New work items no longer offer it.'}


# ---- the API ------------------------------------------------------------------------------------
class TemplateList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/projects/<project_id>/templates/: the project's templates, and
    what they may choose from; add one."""

    def get(self, request, slug, project_id):
        return Response(listing(self.access, project_of(self.access, project_id)), status=status.HTTP_200_OK)

    def post(self, request, slug, project_id):
        template = add(self.access, project_of(self.access, project_id), request.data)
        return Response(template, status=status.HTTP_201_CREATED)


class TemplateDetail(WorkspaceEndpoint):
    """PATCH, DELETE /api/teamos/workspaces/<slug>/projects/<project_id>/templates/<template_id>/."""

    def patch(self, request, slug, project_id, template_id):
        project = project_of(self.access, project_id)
        return Response(change(self.access, project, template_id, request.data), status=status.HTTP_200_OK)

    def delete(self, request, slug, project_id, template_id):
        return Response(
            remove(self.access, project_of(self.access, project_id), template_id), status=status.HTTP_200_OK
        )
