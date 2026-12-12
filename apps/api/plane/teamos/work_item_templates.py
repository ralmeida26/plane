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

from .company_fields import FIELD_TYPES, RELOAD, clean_fields, field_dict, fields_of_workspace, save_field_uses
from .errors import TeamosError
from .models import Role, WorkItemTemplate, WorkItemTemplateField
from .models.base import Priority
from .plane import ROLE, Label, ProjectMember, State, validate_html_content
from .views import WorkspaceEndpoint
from .work_items import project_of, project_role

NAME_LIMIT, ABOUT_LIMIT, TITLE_LIMIT = 80, 300, 255
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
GONE = "This template no longer exists: it may have been removed. Reload the page."


def invalid(field, message, status=400, code="invalid"):
    return TeamosError(message, code=code, status=status, fields={field: message} if field else None)


# ---- who may do what ----------------------------------------------------------------------------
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
    save_field_uses(
        workspace,
        fields,
        WorkItemTemplateField.objects.filter(template=template),
        lambda field, required, position: WorkItemTemplateField.objects.create(
            template=template, field=field, required=required, position=position
        ),
    )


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
