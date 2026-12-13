# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Making tasks and intakes on the company's Tasks project (tasks_project.py). Rebuilt from test-plane's
org/tasks.py: create_task(), check_owner(), submit_intake(), run_intake() and spawn().

A task is a Plane work item of the Tasks project, made as Plane's own create request makes one
(plane.create_work_item), so Plane's history, notifications and webhooks see it as any other; its
teamos_task row holds what Plane has no field for: its type, its department and where it came from. Its
field values are teamos_field_value rows on the work item, as a template's are.

- A person makes a task (POST .../tasks/): a name, and optionally a type, an owner, a department, a
  priority, dates, a parent and the type's field values. The owner is checked as test-plane did: someone in
  the org chart today with a login, whom the caller's role may assign to (themself always); otherwise the
  task waits in that person's department queue, and the answer says so ("routed"). Over the open task
  limit, an assignment asks to be confirmed. The type gives the default department, priority and deadline
  (its turnaround in working days, Monday to Friday) and the Plane label that shows it.
- A person fills in an intake (POST .../intake-templates/<id>/submit/): a parent record, titled by the
  template's title, with the values; and a first task of each type the template starts, for the lead of
  the type's default department (in its queue when the lead has no login or is not in the project).

Someone whose role says "Create tickets: No" makes neither (an admin of the workspace has every right).
Changing, taking and listing tasks come with the Tasks page.
"""

import datetime
import html
import re
import uuid

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from . import field_values, notify, tasks_project, workspace_settings
from .create_rules import MAY_NOT_CREATE, and_list
from .errors import TeamosError
from .intake_templates import template_of
from .models import FieldValue, IntakeTemplateField, IntakeTemplateFirstType, Task, TaskTypeField
from .models.base import Priority
from .models.tasks import TaskOrigin
from .permissions import workspace_today
from .plane import ROLE, Issue, IssueAssignee, ProjectMember, User, base_host, create_work_item
from .task_types import active_types
from .views import WorkspaceEndpoint

NAME_LIMIT, DESCRIPTION_LIMIT = 255, 20000
OPEN_GROUPS = ("backlog", "unstarted", "started")
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


def invalid(field, message, status=400, code="invalid", **extra):
    return TeamosError(message, code=code, status=status, fields={field: message} if field else None, **extra)


# ---- small helpers ----------------------------------------------------------------------------------
def add_working_days(start, days):
    """`days` working days (Monday to Friday) after start; 0 is start itself, moved to Monday from a
    weekend. Public holidays are not known (test-plane's taskrules.add_working_days)."""
    day = start
    while day.weekday() >= 5:
        day += datetime.timedelta(days=1)
    left = days
    while left > 0:
        day += datetime.timedelta(days=1)
        if day.weekday() < 5:
            left -= 1
    return day


def text_html(text):
    """Plain text as the HTML Plane stores: escaped, one paragraph a line."""
    lines = [html.escape(line) for line in (text or "").replace("\r", "").split("\n")]
    return "".join(f"<p>{line}</p>" for line in lines) or "<p></p>"


def a_text(body, key, what, limit, required=False):
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise invalid(key, f"{what}: type it.")
        return None
    if not isinstance(value, str):
        raise invalid(key, f"{what} must be text.")
    value = value.strip() if key == "description" else " ".join(value.split())
    if len(value) > limit:
        raise invalid(key, f"{what} is longer than {limit} characters.")
    return value


def a_date(body, key, what):
    value = body.get(key)
    if value in (None, ""):
        return None
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise invalid(key, f"{what}: give a date as YYYY-MM-DD.") from None


def a_uuid(body, key):
    value = body.get(key)
    if value in (None, ""):
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise invalid(key, f'"{value}" is not an id.') from None


def may_create(access, what):
    reason = access.refusal("can_create_tickets")
    if reason:
        raise TeamosError(f"{what}: y{reason[1:]}", code=MAY_NOT_CREATE, status=403)


def join_project(access, project, what):
    """The caller as a member of the Tasks project, as test-plane's setup made every member: Plane keeps work
    items to its project's members."""
    if not tasks_project.make_member(project, access.user):
        raise TeamosError(
            f"{what}: you are a guest here, so you do not make work items in the {project.name} project.",
            code="not_allowed",
            status=403,
        )


def is_member(project, user_id):
    return ProjectMember.objects.filter(
        project=project, member_id=user_id, is_active=True, role__gte=ROLE.MEMBER.value
    ).exists()


def open_tasks(project, user_id):
    return (
        Issue.objects.filter(
            project=project,
            issue_assignee__assignee_id=user_id,
            issue_assignee__deleted_at__isnull=True,
            state__group__in=OPEN_GROUPS,
            archived_at__isnull=True,
            is_draft=False,
        )
        .distinct()
        .count()
    )


def department_name(access, department_id):
    row = access.rolemap.departments.get(department_id) if department_id else None
    return row["name"] if row else None


# ---- the values of fields -------------------------------------------------------------------------
def parse_values(uses, values, workspace, owner_name):
    """[(field, columns)] for each field of uses [(field, required)], refused with every reason at once.
    owner_name names what the fields belong to in a refusal ('the task type "Inspection"')."""
    if values in (None, ""):
        values = {}
    if not isinstance(values, dict):
        raise invalid("values", '"values" must be an object: {field key: value}.')
    by_key = {field.key: field for field, _ in uses}
    unknown = [key for key in values if key not in by_key]
    if unknown:
        known = ", ".join(by_key) or "none"
        raise invalid(
            "values",
            f"{owner_name[0].upper()}{owner_name[1:]} has no field {and_list(unknown)}. Its fields are: {known}.",
        )
    options = field_values.options_by_field([field for field, _ in uses])
    rows, problems, missing = [], [], []
    for field, required in uses:
        try:
            columns = field_values.parse(field, values.get(field.key), options.get(field.id, []), workspace)
        except ValueError as problem:
            problems.append(str(problem))
            continue
        if required and not columns:
            missing.append(field.label)
        rows.append((field, columns))
    return rows, problems, missing, options


def value_texts(rows, options):
    """{key and lower-case label: the value as a person reads it}."""
    out = {}
    for field, columns in rows:
        text = field_values.shown(field, FieldValue(field=field, **columns), options.get(field.id, []))["text"]
        out[field.key] = text
        out[field.label.lower()] = text
    return out


def render_title(pattern, texts):
    """A title pattern with the values: {key} or {label}; a field with no value leaves nothing."""
    title = PLACEHOLDER.sub(lambda m: texts.get(" ".join(m.group(1).split()).lower(), m.group(0)), pattern or "")
    return re.sub(r"\s+", " ", title).strip(" :-")[:NAME_LIMIT]


def store_values(issue, rows):
    for field, columns in rows:
        if columns:
            FieldValue.objects.create(workspace_id=issue.workspace_id, issue=issue, field=field, **columns)


# ---- what a task looks like ------------------------------------------------------------------------
def task_dict(access, issue, task=None):
    task = task if task is not None else Task.objects.filter(issue=issue).select_related("type").first()
    # The latest assignee is the owner, as in test-plane (a second one is for the task rules to settle).
    owners = list(
        IssueAssignee.objects.filter(issue=issue, deleted_at__isnull=True)
        .select_related("assignee")
        .order_by("created_at")
    )
    owner = owners[-1].assignee if owners else None
    rows = list(
        FieldValue.objects.filter(issue=issue)
        .select_related("field", "value_option", "value_user")
        .order_by("created_at", "field__label")
    )
    options = field_values.options_by_field([row.field for row in rows])
    return {
        "id": issue.id,
        "key": f"{issue.project.identifier}-{issue.sequence_id}",
        "name": issue.name,
        "state": {"id": issue.state_id, "name": issue.state.name, "group": issue.state.group},
        "priority": issue.priority or "none",
        "start_date": issue.start_date,
        "deadline": issue.target_date,
        "owner": {"user_id": owner.id, "name": field_values.person_name(owner)} if owner else None,
        "created_by_id": issue.created_by_id,
        "parent_id": issue.parent_id,
        "type": {"id": task.type_id, "name": task.type.name} if task and task.type_id else None,
        "department": {"id": task.department_id, "name": department_name(access, task.department_id)}
        if task and task.department_id
        else None,
        "is_parent": bool(task and task.is_parent),
        "origin": task.origin if task and task.origin else TaskOrigin.PLANE,
        "values": [field_values.shown(row.field, row, options.get(row.field_id, [])) for row in rows],
    }


# ---- a person makes a task --------------------------------------------------------------------------
def check_owner(access, project, user_id, confirm):
    """(person, their department id, the routing message or None) for a wanted owner, refused with the
    reason when they cannot own it."""
    rolemap = access.rolemap
    person = rolemap.person_of_user(user_id)
    if person is None:
        raise invalid("owner_user_id", "The owner must be someone who is in the org chart today and has a login.")
    department = rolemap.roles[person["role_id"]]["department_id"]
    name = person["full_name"]
    if user_id != access.user.id:
        assignable = rolemap.assignable_department_ids(access.person, access.is_admin)
        if not access.can("can_assign") or (assignable is not None and department not in assignable):
            queue = department_name(access, department) or "their department's"
            return (
                person,
                department,
                f"Your role may not assign to {name} directly, so the task is waiting in the {queue} queue. "
                "You follow it as the person who made it.",
            )
    limit = workspace_settings.get(access.workspace, "open_task_limit")
    count = open_tasks(project, user_id)
    if count >= limit and not confirm:
        who = "You already have" if user_id == access.user.id else f"{name} already has"
        raise TeamosError(
            f"{who} {count} open task{'s' if count != 1 else ''} (the limit is {limit}). Assign anyway?",
            code="needs_confirm",
            status=409,
            needs_confirm=True,
            open_tasks=count,
        )
    if not tasks_project.make_member(project, person_user(user_id)):
        raise invalid(
            "owner_user_id",
            f"{name} is a guest of the workspace or of the {project.name} project, so cannot own a task.",
        )
    return person, department, None


def person_user(user_id):
    return User.objects.get(id=user_id)


def create_task(access, body, origin=None):
    what = "Task not created"
    may_create(access, what)
    if not isinstance(body, dict):
        raise invalid(None, "Send the task as a JSON object.")
    project, states = tasks_project.require(access.workspace)
    join_project(access, project, what)
    name = a_text(body, "name", "The task's name", NAME_LIMIT, required=True)
    description = a_text(body, "description", "The description", DESCRIPTION_LIMIT)
    type_id = a_uuid(body, "type_id")
    task_type = active_types(access.workspace).filter(id=type_id).first() if type_id else None
    if type_id and task_type is None:
        raise invalid("type_id", "The task type chosen no longer exists: reload the page and choose again.")
    department = a_uuid(body, "department_id")
    if department and department_name(access, department) is None:
        raise invalid(
            "department_id", "The department chosen is no longer in the org chart: reload the page and choose again."
        )
    owner_id, routed = a_uuid(body, "owner_user_id"), None
    if owner_id:
        _, department, routed = check_owner(access, project, owner_id, body.get("confirm") is True)
        if routed:
            owner_id = None
    else:
        own = access.rolemap.roles[access.person["role_id"]]["department_id"] if access.person else None
        department = department or (task_type.default_department_id if task_type else None) or own
        if department is None:
            raise invalid(
                "department_id", "Choose a department: the task has no owner, and its type has no default department."
            )
    priority = body.get("priority") or (task_type.default_priority if task_type else Priority.NONE)
    if priority not in Priority.values:
        raise invalid("priority", f"The priority must be one of: {', '.join(Priority.values)}.")
    start, deadline = a_date(body, "start_date", "The start date"), a_date(body, "deadline", "The deadline")
    if deadline is None and task_type and task_type.turnaround_days is not None:
        deadline = add_working_days(start or workspace_today(access.workspace), task_type.turnaround_days)
    if start and deadline and start > deadline:
        raise invalid("start_date", "The start date cannot be after the deadline.")
    parent_id = a_uuid(body, "parent_id")
    if parent_id and not Issue.objects.filter(id=parent_id, project=project, is_draft=False).exists():
        raise invalid("parent_id", f"The parent chosen is not a work item of the {project.name} project.")
    uses = []
    if task_type:
        uses = [
            (use.field, use.required)
            for use in TaskTypeField.objects.filter(task_type=task_type).select_related("field").order_by("position")
        ]
    elif body.get("values"):
        raise invalid("values", "A task without a type has no fields.")
    rows, problems, missing, _ = parse_values(
        uses, body.get("values"), access.workspace, f'the task type "{task_type.name}"' if task_type else "it"
    )
    if missing:
        problems.insert(0, f'the task type "{task_type.name}" requires {and_list(missing)}.')
    if problems:
        raise invalid("values", f"{what}: " + " ".join(problems))
    with transaction.atomic():
        data = {
            "name": name,
            "description_html": text_html(description) if description else "<p></p>",
            "state_id": str(states["unstarted" if owner_id else "backlog"].id),
            "priority": priority,
            "assignee_ids": [str(owner_id)] if owner_id else [],
            "label_ids": [str(tasks_project.label_of(task_type, project).id)] if task_type else [],
            "start_date": start.isoformat() if start else None,
            "target_date": deadline.isoformat() if deadline else None,
            "parent_id": str(parent_id) if parent_id else None,
        }
        issue = create_work_item(access.user, project, data, origin)
        task = Task.objects.create(
            workspace=access.workspace,
            issue=issue,
            project=project,
            type=task_type,
            department_id=department,
            origin=TaskOrigin.PERSON,
        )
        store_values(issue, rows)
    if not owner_id:
        tell_queue(access, project, issue, department)
    return {"task": task_dict(access, Issue.objects.get(id=issue.id), task), "routed": routed}


def tell_queue(access, project, issue, department_id):
    """Tell the lead of a department that a task with no owner waits in its queue, unless they made it."""
    lead = access.rolemap.department_lead(department_id)
    if not lead or not lead.get("user_id") or lead["user_id"] == access.user.id:
        return False
    return notify.tell(
        access.workspace,
        lead["user_id"],
        "queue",
        f"{project.identifier}-{issue.sequence_id} is waiting in the {department_name(access, department_id)} queue: "
        f"{issue.name}",
        f"Made by {field_values.person_name(access.user)}, no owner yet.",
        issue,
        dedupe=f"queue:{issue.id}",
    )


# ---- a person fills in an intake --------------------------------------------------------------------
def first_owner(access, project, department_id):
    """The lead of the department, when they have a login and are in the project."""
    lead = access.rolemap.department_lead(department_id) if department_id else None
    user_id = lead.get("user_id") if lead else None
    return user_id if user_id and is_member(project, user_id) else None


def spawn(
    access, project, states, task_type, parent, name, origin, kind=TaskOrigin.INTAKE, department_id=None, **links
):
    """One task of a type, the way TeamOS makes it on its own (test-plane's spawn): named `name`, in the
    department given or the type's default, owned by that department's lead (when in the project), else in its
    queue, with the type's priority and a deadline from its turnaround. links: Task's previous_issue and
    transition (what follows a task), or schedule and scheduled_for (a schedule's task)."""
    department_id = department_id or task_type.default_department_id
    owner = first_owner(access, project, department_id)
    deadline = None
    if task_type.turnaround_days is not None:
        deadline = add_working_days(workspace_today(access.workspace), task_type.turnaround_days)
    data = {
        "name": name[:NAME_LIMIT],
        "description_html": "<p></p>",
        "state_id": str(states["unstarted" if owner else "backlog"].id),
        "priority": task_type.default_priority,
        "assignee_ids": [str(owner)] if owner else [],
        "label_ids": [str(tasks_project.label_of(task_type, project).id)],
        "target_date": deadline.isoformat() if deadline else None,
        "parent_id": str(parent.id) if parent else None,
    }
    issue = create_work_item(access.user, project, data, origin)
    Task.objects.create(
        workspace=access.workspace,
        issue=issue,
        project=project,
        type=task_type,
        department_id=department_id,
        origin=kind,
        **links,
    )
    return issue


def submit_intake(access, template_id, body, origin=None):
    what = "Intake not submitted"
    may_create(access, what)
    template = template_of(access, template_id)
    project, states = tasks_project.require(access.workspace)
    join_project(access, project, what)
    values = body.get("values") if isinstance(body, dict) else None
    uses = [
        (use.field, use.required)
        for use in IntakeTemplateField.objects.filter(template=template).select_related("field").order_by("position")
    ]
    rows, problems, missing, options = parse_values(
        uses, values, access.workspace, f'the intake template "{template.name}"'
    )
    if missing:
        problems.insert(0, f"fill in {and_list(missing)}.")
    if problems:
        raise invalid("values", f"{what}: " + " ".join(problems))
    first = [
        row.task_type
        for row in IntakeTemplateFirstType.objects.filter(template=template, task_type__retired_at__isnull=True)
        .select_related("task_type")
        .order_by("position")
    ]
    if not first:
        raise TeamosError(
            f'{what}: the intake template "{template.name}" starts no task type any more. '
            "Choose its first tasks again.",
            code="invalid",
            status=409,
        )
    title = render_title(template.title_pattern, value_texts(rows, options)) or template.name
    today = workspace_today(access.workspace)
    shown = [
        field_values.shown(field, FieldValue(field=field, **columns), options.get(field.id, []))
        for field, columns in rows
    ]
    listed = "".join(
        f"<li><strong>{html.escape(row['label'])}:</strong> {html.escape(row['text'] or '—')}</li>" for row in shown
    )
    who = field_values.person_name(access.user)
    with transaction.atomic():
        parent = create_work_item(
            access.user,
            project,
            {
                "name": title,
                "description_html": f"<p>{html.escape(template.name)}, received {today.isoformat()}, entered by "
                f"{html.escape(who)}.</p>" + (f"<ul>{listed}</ul>" if listed else ""),
                "state_id": str(states["backlog"].id),
                "priority": Priority.NONE,
            },
            origin,
        )
        Task.objects.create(
            workspace=access.workspace,
            issue=parent,
            project=project,
            department_id=first[0].default_department_id,
            origin=TaskOrigin.INTAKE,
            is_parent=True,
            template=template,
        )
        store_values(parent, rows)
        made = [spawn(access, project, states, t, parent, f"{t.name}: {title}", origin) for t in first]
    return {
        "parent": task_dict(access, Issue.objects.get(id=parent.id)),
        "tasks": [task_dict(access, Issue.objects.get(id=issue.id)) for issue in made],
    }


class TaskList(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/tasks/: make a task."""

    def post(self, request, slug):
        answer = create_task(self.access, request.data, base_host(request=request, is_app=True))
        return Response(answer, status=status.HTTP_201_CREATED)


class IntakeSubmit(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/intake-templates/<id>/submit/: fill in an intake."""

    def post(self, request, slug, template_id):
        answer = submit_intake(self.access, template_id, request.data, base_host(request=request, is_app=True))
        return Response(answer, status=status.HTTP_201_CREATED)
