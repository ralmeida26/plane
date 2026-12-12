# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Who sees and runs which tasks, by the org chart: test-plane's Scope (org/tasks.py), and the rows of tasks
that ticket search, bulk reassign and the Tasks page read.

- A person sees a task they own or made, a task of a department their role sees (visibility_scope: all,
  their own and those below, or only themself), and a task waiting with no owner in their own department's
  queue. An admin of the workspace sees every task.
- A person runs a department's queue (assigns and reassigns in it) when their role may assign or reassign
  (can_assign, can_reassign) and its assign scope takes that department in. An admin runs every queue.

Plane's own pages show every work item of a project to its members; these rules are for TeamOS's pages.
"""

from .field_values import person_name
from .models import Task
from .plane import IssueAssignee

OPEN_GROUPS = ("backlog", "unstarted", "started")


class Scope:
    def __init__(self, access):
        self.access = access
        rolemap, me = access.rolemap, access.person
        self.visible = rolemap.visible_department_ids(me, access.is_admin)  # None: every department
        self.assignable = rolemap.assignable_department_ids(me, access.is_admin)  # None: any
        self.own_department = rolemap.roles[me["role_id"]]["department_id"] if me else None

    def leads(self, department_id):
        """True when the caller runs this department's queue."""
        if self.access.is_admin:
            return True
        if department_id is None or not (self.access.can("can_assign") or self.access.can("can_reassign")):
            return False
        return self.assignable is None or department_id in self.assignable

    def can_see(self, row):
        user_id = self.access.user.id
        if self.visible is None or user_id in (row["owner_user_id"], row["created_by_id"]):
            return True
        if row["department_id"] is not None and row["department_id"] in self.visible:
            return True
        return (
            row["owner_user_id"] is None
            and row["department_id"] is not None
            and (row["department_id"] == self.own_department)
        )

    def can_edit(self, row):
        user_id = self.access.user.id
        return user_id in (row["owner_user_id"], row["created_by_id"]) or self.leads(row["department_id"])


def department_name(access, department_id):
    row = access.rolemap.departments.get(department_id) if department_id else None
    return row["name"] if row else None


def rows(access, issues):
    """The tasks of an Issue queryset, as dicts: id, key, name, state, open, owner (the latest assignee, as in
    test-plane), who made it, department, type, priority, dates, parent, origin, whether it is a parent record,
    moved or archived."""
    issues = list(issues.select_related("state", "project"))
    ids = [issue.id for issue in issues]
    tasks = {task.issue_id: task for task in Task.objects.filter(issue_id__in=ids).select_related("type")}
    owners = {}
    for row in (
        IssueAssignee.objects.filter(issue_id__in=ids, deleted_at__isnull=True)
        .select_related("assignee")
        .order_by("created_at")
    ):
        owners[row.issue_id] = row.assignee
    out = []
    for issue in issues:
        task, owner = tasks.get(issue.id), owners.get(issue.id)
        department_id = task.department_id if task else None
        out.append(
            {
                "id": issue.id,
                "key": f"{issue.project.identifier}-{issue.sequence_id}",
                "name": issue.name,
                "state": {"id": issue.state_id, "name": issue.state.name, "group": issue.state.group},
                "open": issue.state.group in OPEN_GROUPS,
                "owner_user_id": owner.id if owner else None,
                "owner_name": person_name(owner) if owner else None,
                "created_by_id": issue.created_by_id,
                "department_id": department_id,
                "department_name": department_name(access, department_id),
                "type_id": task.type_id if task else None,
                "type_name": task.type.name if task and task.type_id else None,
                "priority": issue.priority or "none",
                "start_date": issue.start_date,
                "deadline": issue.target_date,
                "parent_id": issue.parent_id,
                "is_parent": bool(task and task.is_parent),
                "origin": task.origin if task and task.origin else "plane",
                # The owner moved to another department; the task waits for the old lead to release it.
                "moved": bool(task and task.moved_at),
                "moved_to_department_id": task.moved_to_department_id if task else None,
                "archived": issue.archived_at is not None,
                "created_at": issue.created_at,
            }
        )
    return out
