# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What the Tasks page reads and changes. Rebuilt from test-plane's org/tasks.py (meta(), list_tasks(),
get_task(), update_task(), take_task(), release_task(), add_comment(), restore_task()).

- GET .../tasks/meta/: whether tasks are set up, the Tasks project and its states, the task types and intake
  templates with their fields, the departments, the people of the chart who have a login (their open tasks,
  and whether they are in the project), what the caller may do, the open task limit and today.
- GET .../tasks/?view=: mine (the caller owns), team (a department's queue, with its people), created (the
  caller made), waiting (the caller made, open, and someone else or nobody owns), all (every task the caller
  sees); filtered by department, type, status, owner, words, overdue, a deadline range, parent records and the
  archive.
- GET .../tasks/<id>/: one task, with its values, its record or its tasks, its comments, and its page in Plane.
- PATCH .../tasks/<id>/: its name, description, priority, dates (moving a deadline needs a reason), state,
  owner (with a handover note) or department.
- POST .../tasks/<id>/take/, release/, comments/, restore/.

Every change is Plane's own (plane.update_work_item, add_comment, restore_work_item) as the caller, so Plane's
history, notifications and webhooks see it. Attachments, links, relations, mentions and the whole history are on
the work item's own page in Plane (plane_url), and Plane's board and calendar layouts show the same project.
"""

import html
import re
import uuid

from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Lower
from rest_framework import status
from rest_framework.response import Response

from . import intake_templates, tasks_project, work_tasks, workspace_settings
from .company_fields import uses_dict
from .errors import TeamosError
from .field_values import person_name
from .models import Task, TaskTypeField
from .permissions import workspace_today
from .plane import (
    Issue,
    IssueAssignee,
    IssueComment,
    ProjectMember,
    State,
    User,
    add_comment,
    base_host,
    restore_work_item,
    update_work_item,
)
from .task_scope import OPEN_GROUPS, Scope, rows
from .task_types import active_types
from .views import WorkspaceEndpoint
from .work_tasks import DESCRIPTION_LIMIT, NAME_LIMIT, a_date, a_text, a_uuid, invalid, open_tasks, text_html

VIEWS = ("mine", "team", "created", "waiting", "all")
PRIORITIES = ("urgent", "high", "medium", "low", "none")
GROUP_ORDER = ("backlog", "unstarted", "started", "completed", "cancelled")
LIST_LIMIT, COMMENT_LIMIT, REASON_LIMIT, NOTE_LIMIT = 1000, 10000, 1000, 2000

NOT_FOUND = "There is no such task in the Tasks project: it may have been deleted. Reload the page."
NOT_SEEN = "This task is outside what your role lets you see."
NOT_YOURS = "Only its owner, the person who made it, or whoever runs its department's queue changes this task."
NO_OWNER = "A record has no owner: its tasks have."
MENTION = re.compile(
    r'<mention-component\b[^>]*?entity_identifier="([0-9a-fA-F-]{36})"[^>]*>(?:\s*</mention-component>)?'
)
BREAK = re.compile(r"<br\s*/?>|</p>|</li>|</h[1-6]>", re.I)
TAG = re.compile(r"<[^>]+>")


def html_text(value):
    """Plane's HTML as plain text: a line for each paragraph, the tags left out."""
    text = TAG.sub("", BREAK.sub("\n", value or ""))
    return "\n".join(line.strip() for line in html.unescape(text).strip().split("\n")).strip()


def comment_text(comment_html, names):
    """A comment as text; Plane keeps a mention as an empty <mention-component>, shown here as @Name."""

    def mention(match):
        try:
            who = names.get(uuid.UUID(match.group(1)))
        except ValueError:
            who = None
        return f"@{html.escape(who or 'someone')}"

    return html_text(MENTION.sub(mention, comment_html or ""))


def forbidden(message):
    return TeamosError(message, code="not_allowed", status=403)


def conflict(message, **extra):
    return TeamosError(message, code="conflict", status=409, **extra)


# ---- what the page needs --------------------------------------------------------------------------
def open_counts(project, user_ids):
    """{user id: their open tasks in the Tasks project}, as work_tasks.open_tasks() counts them."""
    found = (
        IssueAssignee.objects.filter(
            issue__project=project,
            assignee_id__in=user_ids,
            deleted_at__isnull=True,
            issue__state__group__in=OPEN_GROUPS,
            issue__archived_at__isnull=True,
            issue__is_draft=False,
            issue__deleted_at__isnull=True,
        )
        .values("assignee_id")
        .annotate(n=Count("issue_id", distinct=True))
    )
    return {row["assignee_id"]: row["n"] for row in found}


def states_list(project):
    """The project's states, Triage left out, in the order of Plane's groups and then its own."""
    states = list(State.objects.filter(project=project).exclude(group="triage"))
    states.sort(key=lambda s: (GROUP_ORDER.index(s.group) if s.group in GROUP_ORDER else len(GROUP_ORDER), s.sequence))
    return [{"id": s.id, "name": s.name, "group": s.group, "color": s.color} for s in states]


def person_dict(access, person, counts, members):
    rolemap = access.rolemap
    role = rolemap.roles[person["role_id"]]
    return {
        "person_id": person["id"],
        "user_id": person["user_id"],
        "name": person["full_name"],
        "role_name": role["name"],
        "department_id": role["department_id"],
        "open_tasks": counts.get(person["user_id"], 0),
        "in_project": person["user_id"] in members,
    }


def meta(access):
    workspace, rolemap = access.workspace, access.rolemap
    project = tasks_project.project_of(workspace)
    states = tasks_project.states_of(project) if project else {}
    people = sorted(
        (p for p in rolemap.active.values() if p.get("user_id")), key=lambda p: (p["full_name"] or "").lower()
    )
    counts = open_counts(project, [p["user_id"] for p in people]) if project else {}
    members = (
        set(
            ProjectMember.objects.filter(project=project, is_active=True, role__gte=15).values_list(
                "member_id", flat=True
            )
        )
        if project
        else set()
    )
    values = rolemap.permissions(access.person, access.is_admin)[0]
    scope = Scope(access)
    types = active_types(workspace).order_by(Lower("name"))
    uses = {}
    for use in TaskTypeField.objects.filter(task_type__in=types).select_related("field").order_by("position"):
        uses.setdefault(use.task_type_id, []).append(use)
    departments = sorted(rolemap.departments.values(), key=lambda d: d["name"].lower())
    return {
        "ready": project is not None and not tasks_project.missing_groups(states),
        "project": tasks_project.project_dict(project, states),
        "states": states_list(project) if project else [],
        "priorities": list(PRIORITIES),
        "open_limit": workspace_settings.get(workspace, "open_task_limit"),
        "today": workspace_today(workspace),
        "types": [
            {
                "id": t.id,
                "name": t.name,
                "description": t.description,
                "default_department_id": t.default_department_id,
                "default_priority": t.default_priority,
                "turnaround_days": t.turnaround_days,
                "fields": uses_dict(uses.get(t.id, [])),
            }
            for t in types
        ],
        "templates": [
            intake_templates.as_dict(t) for t in intake_templates.active_templates(workspace).order_by(Lower("name"))
        ],
        "departments": [
            {
                "id": d["id"],
                "name": d["name"],
                "path": rolemap.department_path(d["id"]),
                "lead_user_id": (rolemap.department_lead(d["id"]) or {}).get("user_id"),
            }
            for d in departments
        ],
        "people": [person_dict(access, p, counts, members) for p in people],
        "me": {
            "user_id": access.user.id,
            "person_id": access.person["id"] if access.person else None,
            "department_id": scope.own_department,
            "is_admin": access.is_admin,
            "can_create": values["can_create_tickets"],
            "can_assign": values["can_assign"],
            "can_reassign": values["can_reassign"],
            "visible_department_ids": scope.visible,
            "assignable_department_ids": scope.assignable,
            "can_run_rules": access.can("can_edit_chart"),
        },
    }


# ---- the lists ------------------------------------------------------------------------------------
def owned_by(user_id=None):
    """The work items someone owns (or anyone, without a user), for an id__in filter."""
    found = IssueAssignee.objects.filter(deleted_at__isnull=True)
    if user_id is not None:
        found = found.filter(assignee_id=user_id)
    return found.values("issue_id")


def with_extras(access, scope, row, today):
    department = row["department_id"]
    row["overdue"] = bool(row["open"] and row["deadline"] and row["deadline"] < today)
    row["can_edit"] = scope.can_edit(row)
    row["can_take"] = bool(
        row["owner_user_id"] is None
        and row["open"]
        and not row["is_parent"]
        and not row["archived"]
        and access.person is not None
        and (department == scope.own_department or scope.leads(department))
    )
    return row


def a_query_uuid(query, key):
    return a_uuid({key: query.get(key)}, key)


def task_list(access, query):
    project, _ = tasks_project.require(access.workspace)
    scope, me = Scope(access), access.user.id
    today = workspace_today(access.workspace)
    view = query.get("view") or "mine"
    if view not in VIEWS:
        raise invalid("view", "The view is one of: mine, team, created, waiting, all.")
    issues = Issue.objects.filter(project=project, is_draft=False)
    archived = query.get("archived") == "1"
    issues = issues.filter(archived_at__isnull=not archived)
    if view == "mine":
        issues = issues.filter(id__in=owned_by(me))
    elif view == "created":
        issues = issues.filter(created_by_id=me)
    elif view == "waiting":
        issues = issues.filter(created_by_id=me, state__group__in=OPEN_GROUPS).exclude(id__in=owned_by(me))
    department = a_query_uuid(query, "department")
    if view == "team":
        department = department or scope.own_department
        if department is None:
            raise invalid(
                "department", "You are not in the org chart, so you have no department queue: choose a department."
            )
    if department:
        if department not in access.rolemap.departments:
            raise invalid("department", "The department chosen is no longer in the org chart: choose again.")
        issues = issues.filter(id__in=Task.objects.filter(department_id=department).values("issue"))
    task_type = a_query_uuid(query, "type")
    if task_type:
        issues = issues.filter(id__in=Task.objects.filter(type_id=task_type).values("issue"))
    parent = a_query_uuid(query, "parent")
    if parent:
        issues = issues.filter(parent_id=parent)
    owner = query.get("owner")
    if owner == "none":
        issues = issues.exclude(id__in=owned_by())
    elif owner:
        issues = issues.filter(id__in=owned_by(a_query_uuid(query, "owner")))
    words = " ".join((query.get("q") or "").split())
    if words:
        number = re.fullmatch(rf"(?:{re.escape(project.identifier)}-)?(\d+)", words, re.I)
        issues = issues.filter(Q(name__icontains=words) | Q(sequence_id=int(number.group(1)) if number else -1))
    for key, lookup in (("due_from", "target_date__gte"), ("due_to", "target_date__lte")):
        day = a_date(query, key, "That date")
        if day:
            issues = issues.filter(**{lookup: day})
    if query.get("overdue") == "1":
        issues = issues.filter(target_date__lt=today, state__group__in=OPEN_GROUPS)
    wanted = [s for s in (query.get("status") or "").split(",") if s]
    if wanted == ["open"]:
        wanted = list(OPEN_GROUPS)
    if wanted:
        unknown = [s for s in wanted if s not in GROUP_ORDER]
        if unknown:
            raise invalid("status", f"The status is open, or some of: {', '.join(GROUP_ORDER)}.")
        issues = issues.filter(state__group__in=wanted)
    parents = query.get("parents")
    if parents == "only":
        issues = issues.filter(id__in=Task.objects.filter(is_parent=True).values("issue"))
    elif parents != "1" and not parent:
        issues = issues.exclude(id__in=Task.objects.filter(is_parent=True).values("issue"))
    ordered = list(
        issues.order_by(F("target_date").asc(nulls_last=True), "created_at").values_list("id", flat=True)[:LIST_LIMIT]
    )
    position = {issue_id: n for n, issue_id in enumerate(ordered)}
    found = sorted(rows(access, Issue.objects.filter(id__in=ordered)), key=lambda row: position[row["id"]])
    found = [with_extras(access, scope, row, today) for row in found if scope.can_see(row)]
    parent_rows = {
        row["id"]: row
        for row in rows(access, Issue.objects.filter(id__in={r["parent_id"] for r in found if r["parent_id"]}))
    }
    for row in found:
        record = parent_rows.get(row["parent_id"])
        row["parent"] = (
            {"id": record["id"], "key": record["key"], "name": record["name"], "can_open": scope.can_see(record)}
            if record
            else None
        )
    out = {"view": view, "department_id": department, "tasks": found}
    if view == "team":
        out.update(team(access, project, scope, department))
    return out


def team(access, project, scope, department_id):
    """A department's queue: the department, its people with their open tasks, and whether the caller runs it."""
    rolemap = access.rolemap
    people = [p for p in rolemap.department_members(department_id) if p.get("user_id")]
    counts = open_counts(project, [p["user_id"] for p in people])
    lead = rolemap.department_lead(department_id)
    return {
        "department": {"id": department_id, "name": rolemap.departments[department_id]["name"]},
        "lead_user_id": lead.get("user_id") if lead else None,
        "members": [
            person_dict(access, p, counts, set()) for p in sorted(people, key=lambda p: (p["full_name"] or "").lower())
        ],
        "can_run_queue": scope.leads(department_id),
    }


# ---- one task -------------------------------------------------------------------------------------
def load(access, task_id):
    """(project, states, the work item, its row), or 404."""
    project, states = tasks_project.require(access.workspace)
    issue = Issue.objects.filter(id=task_id, project=project, is_draft=False).select_related("state", "project").first()
    if issue is None:
        raise TeamosError(NOT_FOUND, code="not_found", status=404)
    return project, states, issue, rows(access, Issue.objects.filter(id=issue.id))[0]


def seen(access, task_id):
    project, states, issue, row = load(access, task_id)
    scope = Scope(access)
    if not scope.can_see(row):
        raise forbidden(NOT_SEEN)
    return project, states, issue, with_extras(access, scope, row, workspace_today(access.workspace)), scope


def short(scope, row):
    keep = ("id", "key", "name", "state", "owner_name", "deadline", "is_parent", "archived")
    return {**{key: row[key] for key in keep}, "can_open": scope.can_see(row)}


def detail(access, task_id):
    project, _, issue, row, scope = seen(access, task_id)
    record = rows(access, Issue.objects.filter(id=issue.parent_id)) if issue.parent_id else []
    children = Issue.objects.filter(parent_id=issue.id, project=project, is_draft=False).order_by("sequence_id")
    comments = list(IssueComment.objects.filter(issue=issue).select_related("actor").order_by("created_at"))
    mentioned = {match.group(1) for c in comments for match in MENTION.finditer(c.comment_html or "")}
    people = [c.actor for c in comments if c.actor_id] + list(User.objects.filter(id__in=mentioned))
    names = {person.id: person_name(person) for person in people}
    return {
        "task": {**work_tasks.task_dict(access, issue), **row},
        "description": html_text(issue.description_html),
        "can_edit": row["can_edit"],
        "can_take": row["can_take"],
        "can_run_queue": scope.leads(row["department_id"]),
        "parent": short(scope, record[0]) if record else None,
        "tasks": [short(scope, r) for r in rows(access, children)],
        "comments": [
            {
                "id": c.id,
                "text": comment_text(c.comment_html, names),
                "at": c.created_at,
                "actor_name": names.get(c.actor_id) or "Someone",
            }
            for c in comments
        ],
        "plane_url": f"/{access.workspace.slug}/browse/{row['key']}/",
    }


# ---- an owner -------------------------------------------------------------------------------------
def check_new_owner(access, project, user_id, confirm, reassign):
    """(person, their department) for someone the caller hands a task to; refused with the reason. Unlike
    making a task, a change does not route to a queue: the caller leaves the owner empty for that."""
    rolemap = access.rolemap
    person = rolemap.person_of_user(user_id)
    if person is None:
        raise invalid("owner_user_id", "The owner must be someone who is in the org chart today and has a login.")
    department = rolemap.roles[person["role_id"]]["department_id"]
    if user_id != access.user.id and not access.is_admin:
        if not access.can("can_reassign" if reassign else "can_assign"):
            raise forbidden(
                "Your role may not "
                + ("reassign tasks" if reassign else "assign tasks to other people")
                + ": leave the owner empty, and the task waits in the department's queue."
            )
        assignable = rolemap.assignable_department_ids(access.person, access.is_admin)
        if assignable is not None and department not in assignable:
            raise forbidden(
                f"Your role may not assign to {rolemap.departments[department]['name']}: leave the owner empty, "
                "and the task waits in that department's queue."
            )
    limit = workspace_settings.get(access.workspace, "open_task_limit")
    count = open_tasks(project, user_id)
    if count >= limit and not confirm:
        who = "You already have" if user_id == access.user.id else f"{person['full_name']} already has"
        raise TeamosError(
            f"{who} {count} open task{'s' if count != 1 else ''} (the limit is {limit}). Assign anyway?",
            code="needs_confirm",
            status=409,
            needs_confirm=True,
            open_tasks=count,
        )
    if not tasks_project.make_member(project, work_tasks.person_user(user_id)):
        raise invalid(
            "owner_user_id",
            f"{person['full_name']} is a guest of the workspace or of the {project.name} project, "
            "so cannot own a task.",
        )
    return person, department


def check_taker(access, project, row, scope):
    """The caller's department, when they may take this task from its queue; refused with the reason."""
    if row["is_parent"]:
        raise invalid("owner_user_id", NO_OWNER)
    if row["archived"]:
        raise conflict("This task is archived: restore it first.")
    if row["owner_user_id"] is not None:
        raise conflict(f"{row['owner_name']} already owns this task: reload the page.")
    if not row["open"]:
        raise conflict("This task is closed.")
    if access.person is None:
        raise forbidden("You are not in the org chart, so you take no tasks: whoever keeps the chart can add you.")
    if row["department_id"] != scope.own_department and not scope.leads(row["department_id"]):
        raise forbidden("You take tasks from your own department's queue.")
    limit = workspace_settings.get(access.workspace, "open_task_limit")
    count = open_tasks(project, access.user.id)
    if count >= limit:
        raise conflict(
            f"You already have {count} open task{'s' if count != 1 else ''}: the limit for taking more is {limit}.",
            over_limit=True,
        )
    if not tasks_project.make_member(project, access.user):
        raise forbidden(f"You are a guest of the workspace or of the {project.name} project, so you own no tasks.")
    return scope.own_department


def keep_task(access, project, issue, **changes):
    Task.objects.update_or_create(issue=issue, defaults={"workspace": access.workspace, "project": project, **changes})


# ---- the changes ----------------------------------------------------------------------------------
def change(access, task_id, body, origin=None):
    if not isinstance(body, dict):
        raise invalid(None, "Send the changes as a JSON object.")
    project, states, issue, row, scope = seen(access, task_id)
    if row["archived"]:
        raise conflict("This task is archived: restore it first.")
    if not row["can_edit"]:
        raise forbidden(NOT_YOURS)
    me = access.user.id
    data, kept, notes = {}, {}, []
    if "name" in body:
        data["name"] = a_text(body, "name", "The task's name", NAME_LIMIT, required=True)
    if "description" in body:
        data["description_html"] = text_html(a_text(body, "description", "The description", DESCRIPTION_LIMIT))
    if "priority" in body:
        if body["priority"] not in PRIORITIES:
            raise invalid("priority", f"The priority is one of: {', '.join(PRIORITIES)}.")
        data["priority"] = body["priority"]
    start = a_date(body, "start_date", "The start date") if "start_date" in body else row["start_date"]
    deadline = a_date(body, "deadline", "The deadline") if "deadline" in body else row["deadline"]
    if "start_date" in body and start != row["start_date"]:
        data["start_date"] = start.isoformat() if start else None
    if "deadline" in body and deadline != row["deadline"]:
        reason = a_text(body, "deadline_reason", "The reason", REASON_LIMIT)
        if row["deadline"] is not None and not reason:
            raise invalid("deadline_reason", "Give a reason for moving the deadline.", needs_reason=True)
        data["target_date"] = deadline.isoformat() if deadline else None
        if row["deadline"] is not None:
            notes.append(
                f"<p><strong>Deadline moved</strong> from {row['deadline'].isoformat()} to "
                f"{deadline.isoformat() if deadline else 'none'}. Reason: {html.escape(reason)}</p>"
            )
    if start and deadline and start > deadline:
        raise invalid("start_date", "The start date is after the deadline.")

    group = row["state"]["group"]
    if "state_id" in body:
        state_id = a_uuid(body, "state_id")
        state = State.objects.filter(id=state_id, project=project).exclude(group="triage").first() if state_id else None
        if state is None:
            raise invalid(
                "state_id", "The state chosen is not one of the Tasks project's: reload the page and choose again."
            )
        if state.id != row["state"]["id"]:
            data["state_id"] = str(state.id)
            group = state.group
            today = workspace_today(access.workspace)
            # Work started today. An overdue task keeps an empty start date: Plane refuses a start after the
            # due date, and the history says when it started anyway.
            if state.group == "started" and start is None and (deadline is None or today <= deadline):
                data["start_date"] = today.isoformat()

    if "owner_user_id" in body:
        owner = a_uuid(body, "owner_user_id")
        if owner is not None and row["is_parent"]:
            raise invalid("owner_user_id", NO_OWNER)
        if owner != row["owner_user_id"]:
            if owner is None:
                if me != row["owner_user_id"] and not scope.leads(row["department_id"]):
                    raise forbidden(
                        "Only its owner, or whoever runs its department's queue, puts a task back in the queue."
                    )
            else:
                if owner == me and row["owner_user_id"] is None:
                    department = check_taker(access, project, row, scope)
                else:
                    if (
                        not access.is_admin
                        and owner != me
                        and not (scope.leads(row["department_id"]) or me == row["owner_user_id"])
                    ):
                        raise forbidden(
                            "Only its owner, or whoever runs its department's queue, hands this task to someone else."
                        )
                    _, department = check_new_owner(
                        access, project, owner, body.get("confirm") is True, row["owner_user_id"] is not None
                    )
                if department != row["department_id"]:
                    kept["department_id"] = department  # the department follows an owner from another one
                kept.update(moved_at=None, moved_from_user=None, moved_to_department=None)
            data["assignee_ids"] = [str(owner)] if owner else []
            note = a_text(body, "handover_note", "The handover note", NOTE_LIMIT)
            if note:
                notes.append(f"<p><strong>Handover note:</strong> {html.escape(note)}</p>")
            if "state_id" not in body:
                if owner and group == "backlog":
                    data["state_id"] = str(states["unstarted"].id)
                if owner is None and group == "unstarted":
                    data["state_id"] = str(states["backlog"].id)

    if "department_id" in body and "department_id" not in kept:
        department = a_uuid(body, "department_id")
        if department not in access.rolemap.departments:
            raise invalid("department_id", "The department chosen is no longer in the org chart: choose again.")
        if department != row["department_id"]:
            owners = data.get("assignee_ids", [row["owner_user_id"]] if row["owner_user_id"] else [])
            if owners:
                raise invalid(
                    "department_id",
                    "A task follows its owner's department: put it back in the queue (no owner) to send it to "
                    "another department.",
                )
            kept["department_id"] = department

    with transaction.atomic():
        if data:
            update_work_item(access.user, issue, data, origin)
        if kept:
            keep_task(access, project, issue, **kept)
        for note in notes:
            add_comment(access.user, issue, note, origin)
    return detail(access, task_id)


def take(access, task_id, origin=None):
    project, states, issue, row, scope = seen(access, task_id)
    department = check_taker(access, project, row, scope)
    data = {"assignee_ids": [str(access.user.id)]}
    if row["state"]["group"] == "backlog":
        data["state_id"] = str(states["unstarted"].id)
    with transaction.atomic():
        update_work_item(access.user, issue, data, origin)
        if department != row["department_id"]:
            keep_task(access, project, issue, department_id=department)
    return detail(access, task_id)


def release(access, task_id, origin=None):
    """An owner moved to another department and their open task stayed, marked, in the old queue. Whoever runs
    the old queue releases it: the task goes with its owner to their new department."""
    project, _, issue, row, scope = seen(access, task_id)
    if not row["moved"]:
        raise conflict("This task is not waiting to be released.")
    if not scope.leads(row["department_id"]):
        raise forbidden("Only whoever runs the old department's queue releases this task.")
    rolemap = access.rolemap
    owner = rolemap.person_of_user(row["owner_user_id"]) if row["owner_user_id"] else None
    department = (rolemap.roles[owner["role_id"]]["department_id"] if owner else row["moved_to_department_id"]) or row[
        "department_id"
    ]
    name = rolemap.departments[department]["name"] if department in rolemap.departments else "the new department"
    with transaction.atomic():
        keep_task(
            access,
            project,
            issue,
            department_id=department,
            moved_at=None,
            moved_from_user=None,
            moved_to_department=None,
        )
        add_comment(
            access.user,
            issue,
            f"<p>Released to {html.escape(name)}: the task follows its owner to their new department.</p>",
            origin,
        )
    return detail(access, task_id)


def comment(access, task_id, body, origin=None):
    if not isinstance(body, dict):
        raise invalid(None, "Send the comment as a JSON object.")
    _, _, issue, _, _ = seen(access, task_id)
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise invalid("text", "The comment: type it.")
    if len(text) > COMMENT_LIMIT:
        raise invalid("text", f"The comment is longer than {COMMENT_LIMIT} characters.")
    add_comment(access.user, issue, text_html(text.strip()), origin)
    return detail(access, task_id)


def restore(access, task_id, origin=None):
    _, _, issue, row, _ = seen(access, task_id)
    if not row["archived"]:
        raise conflict("This task is not archived.")
    if not row["can_edit"]:
        raise forbidden(
            "Only its owner, the person who made it, or whoever runs its department's queue restores this task."
        )
    restore_work_item(access.user, issue, origin)
    return detail(access, task_id)


# ---- the endpoints --------------------------------------------------------------------------------
def origin_of(request):
    return base_host(request=request, is_app=True)


class TaskMeta(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/tasks/meta/."""

    def get(self, request, slug):
        return Response(meta(self.access), status=status.HTTP_200_OK)


class TaskList(work_tasks.TaskList):
    """GET (the lists), POST (a new task: work_tasks.py) /api/teamos/workspaces/<slug>/tasks/."""

    def get(self, request, slug):
        return Response(task_list(self.access, request.query_params), status=status.HTTP_200_OK)


class TaskDetail(WorkspaceEndpoint):
    """GET, PATCH /api/teamos/workspaces/<slug>/tasks/<id>/."""

    def get(self, request, slug, task_id):
        return Response(detail(self.access, task_id), status=status.HTTP_200_OK)

    def patch(self, request, slug, task_id):
        return Response(change(self.access, task_id, request.data, origin_of(request)), status=status.HTTP_200_OK)


class TaskTake(WorkspaceEndpoint):
    def post(self, request, slug, task_id):
        return Response(take(self.access, task_id, origin_of(request)), status=status.HTTP_200_OK)


class TaskRelease(WorkspaceEndpoint):
    def post(self, request, slug, task_id):
        return Response(release(self.access, task_id, origin_of(request)), status=status.HTTP_200_OK)


class TaskComments(WorkspaceEndpoint):
    def post(self, request, slug, task_id):
        answer = comment(self.access, task_id, request.data, origin_of(request))
        return Response(answer, status=status.HTTP_201_CREATED)


class TaskRestore(WorkspaceEndpoint):
    def post(self, request, slug, task_id):
        return Response(restore(self.access, task_id, origin_of(request)), status=status.HTTP_200_OK)
