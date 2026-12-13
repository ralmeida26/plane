# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A work item's template fields: given when it is created, and read and changed afterwards.

Plane's "Create new work item" form shows the project's templates (work_item_templates.py) and the fields
of the one picked, and sends their values with Plane's own create request, as

    "teamos": {"template_id": "<a template of the project>", "values": {"<field key>": <value>, ...}}

Plane's work item create view (app/views/issue/base.py) calls check_create() in marked lines before it
saves, and store() after: a value that does not fit its field is refused with the reason and nothing is
created; otherwise every field of the template gets a teamos_field_value row (an empty one for a field left
blank), so the work item keeps its fields, in the template's order, even if the template changes later.
With no template_id (a quick add, Plane's API) the project's default template applies, as in test-plane.

Afterwards the fields show under "Fields" in the work item's properties, and whoever may edit the work item
in Plane changes them there (views.WorkItemFieldsEndpoint), each change written to the audit trail (area "tickets").
A draft keeps no field values: Plane's draft has nowhere for them.
"""

import uuid

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from . import create_rules, field_values
from .errors import TeamosError
from .models import FieldValue, WorkItemTemplate, WorkItemTemplateField
from .plane import ROLE, Issue, Project, ProjectMember

INVALID = "TEMPLATE_FIELD_INVALID"
GONE = (
    'The template "{name}" is no longer in the {project} project: it may have been removed. Choose another '
    "template, or reload the page."
)


# ---- the project ------------------------------------------------------------------------------------
def project_of(access, project_id):
    project = Project.objects.filter(id=project_id, workspace=access.workspace, archived_at__isnull=True).first()
    if project is None:
        raise TeamosError(
            f"There is no such project in the {access.workspace.name} workspace.", code="not_found", status=404
        )
    return project


def project_role(project, user):
    """The user's role in the project (Plane's 20, 15 or 5), or None when they are not an active member."""
    return (
        ProjectMember.objects.filter(project=project, member=user, is_active=True)
        .values_list("role", flat=True)
        .first()
    )


# ---- a new work item --------------------------------------------------------------------------------
class Fields:
    """What check_create() found: the template that applies, and the values for each of its fields."""

    def __init__(self, template, rows):
        self.template = template
        self.rows = rows  # [(field, {column: value})] in the template's order


def refusal(message, status_code=status.HTTP_400_BAD_REQUEST, code=INVALID):
    return Response({"error": message, "error_code": code}, status=status_code)


def template_fields(template):
    """[(field, required)] of the template, in its order."""
    uses = WorkItemTemplateField.objects.filter(template=template).select_related("field")
    return [(use.field, use.required) for use in uses]


def template_for(project, template_id):
    """The template a new work item of the project is made from: the one named, else the project's default."""
    templates = WorkItemTemplate.objects.filter(project=project, deleted_at__isnull=True)
    if template_id:
        return templates.filter(id=template_id).first()
    return templates.filter(is_default=True).first()


def check_create(request, project, api=False):
    """(None, Fields) for a new work item of the project, or (a Response with the reason, None): 403 when the
    org chart does not let the person create tickets, 400 when a survey job is given a priority (surveys.py), or
    when a value does not fit or the template's rules are not met (create_rules.py). api: the public API's
    request, which names assignees as "assignees"."""
    access = create_rules.access_of(request.user, project.workspace)
    if refusal_ := create_rules.refuse_work_item(access):
        return refusal_, None
    from .surveys import priority_refusal  # here: surveys.py uses this module

    if refusal_ := priority_refusal(project, request.data, creating=True):
        return refusal_, None
    given = request.data.get("teamos") if hasattr(request.data, "get") else None
    if given is None:
        given = {}
    if not isinstance(given, dict):
        return refusal('"teamos" must be an object: {"template_id": …, "values": {field key: value}}.'), None
    raw_id, values = given.get("template_id"), given.get("values") or {}
    if not isinstance(values, dict):
        return refusal('"teamos.values" must be an object: {field key: value}.'), None
    template_id = None
    if raw_id:
        try:
            template_id = uuid.UUID(str(raw_id))
        except ValueError:
            return refusal(f'"{raw_id}" is not a template id.'), None
    template = template_for(project, template_id)
    if template_id and template is None:
        named = WorkItemTemplate.objects.filter(id=template_id).values_list("name", flat=True).first()
        return refusal(GONE.format(name=named or "you chose", project=project.name)), None
    return check_fields(access, project, template, values, create_rules.effective_assignees(project, request.data, api))


def check_fields(access, project, template, values, assignees, fill=create_rules.fill_in_the_form):
    """(None, Fields), or (a Response with the reason, None): the values for the template's fields, its
    required fields and its assignee rule, for a new work item of the project that will have these assignees.
    check_create() and an inbound webhook's delivery (intake_hooks.py) both end here; fill says where a missing
    required field is given (create_rules.template_refusal)."""
    if template is None:
        if values:
            return refusal(f"The {project.name} project has no template here, so the work item has no fields."), None
        return None, Fields(None, [])
    uses = template_fields(template)
    fields = [field for field, _ in uses]
    by_key = {field.key: field for field in fields}
    unknown = [key for key in values if key not in by_key]
    if unknown:
        names = ", ".join(f'"{key}"' for key in unknown)
        known = ", ".join(by_key) or "none"
        return refusal(f'The template "{template.name}" has no field {names}. Its fields are: {known}.'), None
    options = field_values.options_by_field(fields)
    rows, problems = [], []
    for field in fields:
        try:
            columns = field_values.parse(field, values.get(field.key), options.get(field.id, []), project.workspace)
            rows.append((field, columns))
        except ValueError as problem:
            problems.append(str(problem))
    if problems:
        return refusal("Work item not created: " + " ".join(problems)), None
    missing = [field.label for (field, required), (_, columns) in zip(uses, rows) if required and not columns]
    if refusal_ := create_rules.template_refusal(access, project, template, missing, assignees, fill):
        return refusal_, None
    return None, Fields(template, rows)


def store(found, issue):
    """A teamos_field_value row for each field of the template, one at a time so they keep its order."""
    if found is None:
        return
    for field, columns in found.rows:
        FieldValue.objects.create(workspace_id=issue.workspace_id, issue=issue, field=field, **columns)


# ---- afterwards: the work item's fields ------------------------------------------------------------
def work_item_of(access, project, issue_id):
    issue = Issue.objects.filter(id=issue_id, project=project).first()
    if issue is None:
        raise TeamosError(f"There is no such work item in the {project.name} project.", code="not_found", status=404)
    return issue


def name_of(issue, project):
    return f"{project.identifier}-{issue.sequence_id}"


def require_read(access, project):
    if not (access.is_admin or project_role(project, access.user) is not None):
        raise TeamosError(
            f"You are not a member of the {project.name} project, so you cannot see its work items.",
            code="not_allowed",
            status=403,
        )


def require_edit(access, project, issue):
    """As Plane: an admin or member of the project, the work item's creator, or an admin of the workspace."""
    role = project_role(project, access.user)
    if access.is_admin or (role is not None and (role >= ROLE.MEMBER.value or issue.created_by_id == access.user.id)):
        return
    raise TeamosError(
        f"Only a member of the {project.name} project, or whoever created {name_of(issue, project)}, changes its "
        "fields.",
        code="not_allowed",
        status=403,
    )


def rows_of(issue):
    return list(
        FieldValue.objects.filter(issue=issue)
        .select_related("field", "field__workspace", "value_option", "value_user")
        .order_by("created_at", "field__label")
    )


def listing(issue):
    rows = rows_of(issue)
    options = field_values.options_by_field([row.field for row in rows])
    return [field_values.shown(row.field, row, options.get(row.field_id, [])) for row in rows]


def change(access, project, issue, body):
    values = body.get("values") if isinstance(body, dict) else None
    if not isinstance(values, dict) or not values:
        raise TeamosError('Send the fields to change as "values": {field key: value}.', fields={"values": "required"})
    with transaction.atomic():
        rows = {row.field.key: row for row in rows_of(issue)}
        unknown = [key for key in values if key not in rows]
        if unknown:
            raise TeamosError(
                f"{name_of(issue, project)} has no field {', '.join(f'"{k}"' for k in unknown)}. "
                f"Its fields are: {', '.join(rows) or 'none'}.",
                code="not_found",
                status=404,
            )
        options = field_values.options_by_field([rows[key].field for key in values])
        changes = []
        for key, raw in values.items():
            row = rows[key]
            field_options = options.get(row.field_id, [])
            try:
                columns = field_values.parse(row.field, raw, field_options, project.workspace)
            except ValueError as problem:
                raise TeamosError(str(problem), fields={key: str(problem)}) from None
            before = field_values.shown(row.field, row, field_options)["text"]
            for column in field_values.COLUMNS.values():
                setattr(row, column, columns.get(column))
            row.save()
            after = field_values.shown(row.field, row, field_options)["text"]
            if before != after:
                changes.append((row.field.label, before, after))
        if changes:
            said = "; ".join(f'{label}, "{before}" → "{after}"' for label, before, after in changes)
            access.record(
                "tickets",
                "fields_changed",
                "work_item",
                issue.id,
                f"Changed the fields of {name_of(issue, project)}: {said}",
                before={label: before for label, before, _ in changes},
                after={label: after for label, _, after in changes},
            )
    return {"fields": listing(issue)}
