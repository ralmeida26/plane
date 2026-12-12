# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Tickets from anyone to anyone, on top of the tasks of work_tasks.py: one search box, a person's saved
filters, and moving every open ticket of one person at once. Rebuilt from test-plane's org/tickets.py.

- Search (GET .../search/?q=): tickets of the Tasks project by number ("CLM-12" or "12") or words of the
  name, as the caller may see them (task_scope.py), and the people, roles and departments of the org chart,
  which everyone sees. At most 12 of each, from 2 characters.
- Saved filters (.../filters/): a person's own, at most 50, each with a name (one per person, in any case),
  the Tasks page's filter settings, and whether it is pinned to the home page.
- Bulk reassign (POST .../tasks/bulk-reassign/): every open ticket of one person (a leaver, say), or those
  chosen, to one new owner or back to their department queues. Only the tickets of queues the caller runs
  move; the others are listed with the reason. Each change is Plane's own, with a handover note as a comment;
  one audit row (area "tickets") says what moved.

test-plane's duplicate links are Plane's own relations here (a work item's "Duplicate of"), so they are not
taken over.
"""

import datetime
import html
import re

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from rest_framework import status
from rest_framework.response import Response

from . import tasks_project, workspace_settings
from .errors import TeamosError
from .models import SavedFilter, Task
from .plane import Issue, User, add_comment, base_host, update_work_item
from .field_values import person_name
from .task_scope import OPEN_GROUPS, Scope, rows
from .views import WorkspaceEndpoint
from .work_tasks import a_text, a_uuid, invalid, open_tasks

SHOWN, LOOKED_AT = 12, 60
FILTER_KEYS = (
    "view",
    "department",
    "type",
    "status",
    "owner",
    "q",
    "overdue",
    "due_from",
    "due_to",
    "parents",
    "layout",
    "archived",
)
MAX_FILTERS, FILTER_NAME_LIMIT, FILTER_VALUE_LIMIT = 50, 80, 200
NOTE_LIMIT = 2000


# ---- search ---------------------------------------------------------------------------------------
def search(access, q):
    q = " ".join((q or "").split())
    out = {"q": q, "tasks": [], "people": [], "roles": [], "departments": []}
    if len(q) < 2:
        return out
    low, rolemap = q.lower(), access.rolemap
    project = tasks_project.project_of(access.workspace)
    if project is not None:
        number = re.fullmatch(rf"(?:{re.escape(project.identifier.lower())}-)?(\d+)", low)
        wanted = Q(name__icontains=q)
        if number:
            wanted |= Q(sequence_id=int(number.group(1)))
        issues = Issue.objects.filter(wanted, project=project, is_draft=False).order_by("-updated_at")[:LOOKED_AT]
        scope = Scope(access)
        found = [row for row in rows(access, Issue.objects.filter(id__in=[i.id for i in issues])) if scope.can_see(row)]
        exact = int(number.group(1)) if number else None
        found.sort(key=lambda row: (row["key"].split("-")[-1] != str(exact), row["name"].lower()))
        keep = ("id", "key", "name", "state", "owner_name", "department_name", "deadline", "is_parent", "archived")
        out["tasks"] = [{key: row[key] for key in keep} for row in found[:SHOWN]]
    people = []
    for person in rolemap.active.values():
        role = rolemap.roles[person["role_id"]]
        if any(low in (text or "").lower() for text in (person["full_name"], role["name"], person["email"])):
            people.append(
                {
                    "person_id": person["id"],
                    "user_id": person["user_id"],
                    "name": person["full_name"],
                    "role_name": role["name"],
                    "department_name": rolemap.departments[role["department_id"]]["name"],
                }
            )
    roles = [
        {
            "role_id": role["id"],
            "name": role["name"],
            "department_name": rolemap.departments[role["department_id"]]["name"],
            "level_name": rolemap.level_name(role["level_id"]),
            "holders": [holder["full_name"] for holder in rolemap.holders(role["id"])],
        }
        for role in rolemap.roles.values()
        if low in role["name"].lower()
    ]
    departments = [
        {
            "department_id": department["id"],
            "name": department["name"],
            "path": rolemap.department_path(department["id"]),
            "members": len(rolemap.department_members(department["id"])),
        }
        for department in rolemap.departments.values()
        if low in department["name"].lower()
    ]

    def by_name(row):
        return row["name"].lower()

    out["people"] = sorted(people, key=by_name)[:SHOWN]
    out["roles"] = sorted(roles, key=by_name)[:SHOWN]
    out["departments"] = sorted(departments, key=by_name)[:SHOWN]
    return out


# ---- saved filters --------------------------------------------------------------------------------
def clean_filter(value):
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise invalid("filter", "filter must be an object of the Tasks page's filter settings.")
    out = {}
    for key, setting in value.items():
        if key not in FILTER_KEYS:
            raise invalid("filter", f"There is no filter setting {key}. The settings are: {', '.join(FILTER_KEYS)}.")
        if setting in (None, ""):
            continue
        if isinstance(setting, bool) or not isinstance(setting, (str, int)) or len(str(setting)) > FILTER_VALUE_LIMIT:
            raise invalid("filter", f"The filter setting {key} must be a short text.")
        out[key] = str(setting)
    return out


def pinned_of(body, default=False):
    value = body.get("pinned", default)
    if not isinstance(value, bool):
        raise invalid("pinned", "pinned must be true or false.")
    return value


def filters_of(access):
    return SavedFilter.objects.filter(workspace=access.workspace, user=access.user)


def filter_dict(row):
    return {
        "id": row.id,
        "name": row.name,
        "filter": row.filter,
        "pinned": row.pinned,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def filter_name(access, body, current=None):
    name = a_text(body, "name", "The filter's name", FILTER_NAME_LIMIT, required=True)
    taken = filters_of(access).filter(name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid("name", f'You already have a saved filter called "{name}".', status=409, code="taken")
    return name


def filter_of(access, filter_id):
    row = filters_of(access).filter(id=filter_id).first()
    if row is None:
        raise TeamosError(
            "You have no such saved filter: it may have been deleted. Reload the page.", code="not_found", status=404
        )
    return row


def list_filters(access):
    return {"filters": [filter_dict(row) for row in filters_of(access).order_by("-pinned", Lower("name"))]}


def add_filter(access, body):
    if not isinstance(body, dict):
        raise invalid(None, "Send the filter as a JSON object.")
    if filters_of(access).count() >= MAX_FILTERS:
        raise invalid(None, f"You have {MAX_FILTERS} saved filters: delete one first.")
    row = SavedFilter.objects.create(
        workspace=access.workspace,
        user=access.user,
        name=filter_name(access, body),
        filter=clean_filter(body.get("filter")),
        pinned=pinned_of(body),
    )
    return {"filter": filter_dict(row)}


def change_filter(access, filter_id, body):
    if not isinstance(body, dict):
        raise invalid(None, "Send the changes as a JSON object.")
    row = filter_of(access, filter_id)
    if "name" in body:
        row.name = filter_name(access, body, row)
    if "filter" in body:
        row.filter = clean_filter(body["filter"])
    if "pinned" in body:
        row.pinned = pinned_of(body)
    row.save()
    return {"filter": filter_dict(row)}


def delete_filter(access, filter_id):
    row = filter_of(access, filter_id)
    row.delete()
    return {"deleted": True}


# ---- bulk reassign --------------------------------------------------------------------------------
def bulk_reassign(access, body, origin=None):
    if not isinstance(body, dict):
        raise invalid(None, "Send it as a JSON object.")
    project, states = tasks_project.require(access.workspace)
    scope = Scope(access)
    source = a_uuid(body, "from_user_id")
    if source is None:
        raise invalid("from_user_id", "Choose whose open tickets to move.")
    target = a_uuid(body, "to_user_id")
    if target == source:
        raise invalid("to_user_id", "Choose someone else, or their department queues.")
    wanted = body.get("task_ids")
    if wanted is not None:
        if not isinstance(wanted, list):
            raise invalid("task_ids", "task_ids must be a list of ticket ids.")
        wanted = {a_uuid({"id": value}, "id") for value in wanted}
    note = a_text(body, "handover_note", "The handover note", NOTE_LIMIT)
    issues = Issue.objects.filter(
        project=project,
        is_draft=False,
        archived_at__isnull=True,
        state__group__in=OPEN_GROUPS,
        issue_assignee__assignee_id=source,
        issue_assignee__deleted_at__isnull=True,
    ).distinct()
    found = [row for row in rows(access, issues) if not row["is_parent"] and row["owner_user_id"] == source]
    if wanted is not None:
        found = [row for row in found if row["id"] in wanted]
    found.sort(key=lambda row: (row["deadline"] or datetime.date.max, row["key"]))
    movable = [row for row in found if scope.leads(row["department_id"])]
    skipped = [
        {
            "id": row["id"],
            "key": row["key"],
            "name": row["name"],
            "reason": "You do not run this ticket's department queue.",
        }
        for row in found
        if not scope.leads(row["department_id"])
    ]
    source_user = User.objects.filter(id=source).first()
    target_user, target_department, to_name = None, None, None
    if target:
        person = access.rolemap.person_of_user(target)
        if person is None:
            raise invalid("to_user_id", "The new owner must be someone who is in the org chart today and has a login.")
        target_user = User.objects.get(id=target)
        to_name = person["full_name"]
        target_department = access.rolemap.roles[person["role_id"]]["department_id"]
        if not access.is_admin and scope.assignable is not None and target_department not in scope.assignable:
            department = access.rolemap.departments[target_department]["name"]
            raise TeamosError(f"Your role may not assign to {department}.", code="not_allowed", status=403)
        limit = workspace_settings.get(access.workspace, "open_task_limit")
        after = open_tasks(project, target) + len(movable)
        if movable and after > limit and body.get("confirm") is not True and body.get("dry_run") is not True:
            raise TeamosError(
                f"{to_name} would have {after} open tasks (the limit is {limit}). Reassign anyway?",
                code="needs_confirm",
                status=409,
                needs_confirm=True,
                open_tasks=after,
            )
    summary = {
        "from_name": person_name(source_user) if source_user else "that person",
        "to_name": to_name,
        "tasks": [
            {key: row[key] for key in ("id", "key", "name", "state", "department_name", "deadline")} for row in movable
        ],
        "skipped": skipped,
    }
    if body.get("dry_run") is True or not movable:
        return {**summary, "moved": 0}
    with transaction.atomic():
        if target_user is not None and not tasks_project.make_member(project, target_user):
            raise invalid(
                "to_user_id",
                f"{to_name} is a guest of the workspace or of the {project.name} project, so cannot own tickets.",
            )
        for row in movable:
            issue = Issue.objects.get(id=row["id"])
            data = {"assignee_ids": [str(target)] if target else []}
            if not target and row["state"]["group"] == "unstarted":
                data["state_id"] = str(states["backlog"].id)
            if target and row["state"]["group"] == "backlog":
                data["state_id"] = str(states["unstarted"].id)
            update_work_item(access.user, issue, data, origin)
            changes = {"moved_at": None, "moved_from_user": None, "moved_to_department": None}
            if target and target_department != row["department_id"]:
                changes["department_id"] = target_department  # the department follows an owner from another one
            Task.objects.update_or_create(
                issue=issue, defaults={"workspace": access.workspace, "project": project, **changes}
            )
            if note:
                add_comment(access.user, issue, f"<p><strong>Handover note:</strong> {html.escape(note)}</p>", origin)
        count = len(movable)
        access.record(
            "tickets",
            "bulk_reassigned",
            "user",
            source,
            f"Moved {count} open ticket{'s' if count != 1 else ''} of {summary['from_name']} to "
            + (to_name or "their department queues")
            + (f". Note: {note}" if note else ""),
            after={"tickets": [row["key"] for row in movable], "to": to_name},
        )
    return {**summary, "moved": len(movable)}


# ---- the endpoints --------------------------------------------------------------------------------
class SearchEndpoint(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/search/?q=: tickets, people, roles and departments."""

    def get(self, request, slug):
        return Response(search(self.access, request.query_params.get("q")), status=status.HTTP_200_OK)


class FilterList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/filters/: the caller's saved filters."""

    def get(self, request, slug):
        return Response(list_filters(self.access), status=status.HTTP_200_OK)

    def post(self, request, slug):
        return Response(add_filter(self.access, request.data), status=status.HTTP_201_CREATED)


class FilterDetail(WorkspaceEndpoint):
    """PATCH, DELETE /api/teamos/workspaces/<slug>/filters/<id>/."""

    def patch(self, request, slug, filter_id):
        return Response(change_filter(self.access, filter_id, request.data), status=status.HTTP_200_OK)

    def delete(self, request, slug, filter_id):
        return Response(delete_filter(self.access, filter_id), status=status.HTTP_200_OK)


class BulkReassign(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/tasks/bulk-reassign/."""

    def post(self, request, slug):
        answer = bulk_reassign(self.access, request.data, base_host(request=request, is_app=True))
        return Response(answer, status=status.HTTP_200_OK)
