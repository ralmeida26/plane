# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What the TeamOS inbox (notify.py) is told about the tasks and the org chart. Rebuilt from test-plane's
org/rules.py (tell_owner, tell_done, tell_mentioned, due, manager_changes).

The reaction "inbox" (hooks.py) reads a person's change to a task of the Tasks project, wherever they made it:

  assigned     a task gets someone as its owner (not themselves)               "By Lena."
  reassigned   the other half: the one who had it, and the one who now has it  "Lena gave it to Hugo."
  done         a task someone else made is completed (not a record)           "Closed by Hugo."
  mentioned    a comment, new or edited, mentions someone                      "Lena mentioned you on WRK-4: …"

The system user's own changes never reach a reaction (hooks.load), so the rules tell people what they did
themselves (task_rules.py). The jobs, every five minutes and on "Run the rules now":

  send due and overdue notices   due tomorrow (the owner); overdue (the owner and the department's lead), once
                                 per task and deadline
  tell people of a new manager   the org chart gives someone another manager (teamos_manager_snapshot keeps who
                                 each person's manager was; the first look only records it)
"""

import re
import uuid
from datetime import timedelta

from . import notify
from .hooks import on_activity
from .models import ManagerSnapshot, Task
from .rolemap import RoleMap
from .task_rules import Rules, open_tasks, rule_job

MENTION_TAG = re.compile(r"<mention-component\b[^>]*>", re.IGNORECASE)
IDENTIFIER = re.compile(r'entity_identifier="([0-9a-fA-F-]{36})"')
USER_MENTION = re.compile(r'entity_name="user_mention"')
CHART_LINK = "teamos/chart/"


def mention_ids(comment_html):
    """The users a comment mentions, as Plane's editor writes a mention: <mention-component
    entity_name="user_mention" entity_identifier="<user id>">."""
    out = []
    for tag in MENTION_TAG.findall(comment_html or ""):
        found = IDENTIFIER.search(tag)
        if found and USER_MENTION.search(tag):
            try:
                user_id = uuid.UUID(found.group(1))
            except ValueError:
                continue
            if user_id not in out:
                out.append(user_id)
    return out


def as_uuid(value):
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


@on_activity("inbox")
def tell_people(workspace, rows):
    """Tell people about one person's change to a task. Returns how many notifications were put."""
    rules = Rules.of(workspace)
    issue = rules.issue(rows[-1].issue_id) if rules else None
    if issue is None:
        return None
    actor = rows[-1].actor_id
    who = rules.name_of(actor) if actor else "Someone"
    label = f"{rules.key(issue)}: {issue.name}"
    n = 0
    gained = [(row, as_uuid(row.new_identifier)) for row in rows if row.field == "assignees" and row.new_identifier]
    lost = [as_uuid(row.old_identifier) for row in rows if row.field == "assignees" and row.old_identifier]
    for row, user_id in gained:
        if user_id is None or user_id == actor:
            continue
        before = next((u for u in lost if u and u != user_id), None)
        if before:
            n += rules.tell(
                user_id,
                "reassigned",
                f"{label} was reassigned to you",
                f"By {who}, from {rules.name_of(before)}.",
                issue,
                dedupe=f"act:{row.id}",
            )
        else:
            n += rules.tell(
                user_id, "assigned", f"{label} is assigned to you", f"By {who}.", issue, dedupe=f"act:{row.id}"
            )
    now = [u for _, u in gained if u]
    for row in rows:
        user_id = as_uuid(row.old_identifier) if row.field == "assignees" else None
        if user_id is None or user_id == actor:
            continue
        after = next((u for u in now if u != user_id), None)
        body = f"{who} gave it to {rules.name_of(after)}." if after else f"{who} put it back in the department queue."
        n += rules.tell(user_id, "reassigned", f"{label} is no longer yours", body, issue, dedupe=f"act:{row.id}")
    if any(row.field == "state" for row in rows) and issue.state.group == "completed":
        maker = issue.created_by_id
        if maker and maker != actor and not Task.objects.filter(issue=issue, is_parent=True).exists():
            n += rules.tell(
                maker,
                "done",
                f"{rules.key(issue)} is done: {issue.name}",
                f"Closed by {who}.",
                issue,
                dedupe=f"done:{issue.id}:{issue.completed_at.isoformat() if issue.completed_at else ''}",
            )
    for row in rows:
        if row.field != "comment" or row.verb not in ("created", "updated"):
            continue
        before = set(mention_ids(row.old_value)) if row.verb == "updated" else set()
        for user_id in mention_ids(row.new_value):
            if user_id != actor and user_id not in before:
                n += rules.tell(
                    user_id,
                    "mentioned",
                    f"{who} mentioned you on {label}",
                    None,
                    issue,
                    dedupe=f"act:{row.id}:{user_id}",
                )
    return n


@rule_job("send due and overdue notices", "due or overdue notice sent", "due and overdue notices sent")
def due_notices(workspace, today):
    """Due tomorrow, to the owner; overdue, to the owner and the lead of the task's department: once per task and
    deadline (a new deadline tells again). Returns how many notifications were put."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    tomorrow = today + timedelta(days=1)
    n = 0
    for task in open_tasks(rules).filter(issue__target_date__lte=tomorrow).select_related("issue", "issue__project"):
        issue, owner = task.issue, rules.owner_of(task.issue)
        deadline = issue.target_date.isoformat()
        if issue.target_date == tomorrow:
            n += rules.tell(
                owner,
                "due_tomorrow",
                f"{rules.key(issue)} is due tomorrow: {issue.name}",
                None,
                issue,
                dedupe=f"due:{issue.id}:{deadline}",
            )
            continue
        if issue.target_date >= today:
            continue
        title, body = f"{rules.key(issue)} is overdue: {issue.name}", f"The deadline was {deadline}."
        n += rules.tell(owner, "overdue", title, body, issue, dedupe=f"overdue:{issue.id}:{deadline}")
        lead = rules.rolemap.department_lead(task.department_id) if task.department_id else None
        if lead and lead.get("user_id") and lead["user_id"] != owner:
            whose = rules.name_of(owner) if owner else "nobody (the department queue)"
            n += rules.tell(
                lead["user_id"],
                "overdue",
                title,
                f"{body} Owner: {whose}.",
                issue,
                dedupe=f"overdue:{issue.id}:{deadline}",
            )
    return n


@rule_job("tell people of a new manager", "person told of a new manager", "people told of a new manager")
def manager_changes(workspace, today):
    """Tell someone when the org chart gives them another manager. The first look at a person only records who
    their manager is. Returns how many were told."""
    rolemap = RoleMap.load(workspace.id, today)
    known = {row.person_id: row.manager_person_id for row in ManagerSnapshot.objects.filter(workspace=workspace)}
    n = 0
    for person_id, manager_id in rolemap.managers().items():
        if person_id in known and known[person_id] == manager_id:
            continue
        ManagerSnapshot.objects.update_or_create(
            person_id=person_id, defaults={"workspace": workspace, "manager_person_id": manager_id}
        )
        if person_id not in known:
            continue
        person, manager = rolemap.active[person_id], rolemap.active.get(manager_id) if manager_id else None
        if manager:
            title = f"Your manager is now {manager['full_name']}"
            body = f"{rolemap.roles[manager['role_id']]['name']}, by the org chart."
        else:
            title, body = "You no longer have a manager in the org chart", None
        n += notify.tell(
            workspace,
            person["user_id"],
            "manager_changed",
            title,
            body,
            link=CHART_LINK,
            dedupe=f"manager:{person_id}:{manager_id}:{today.isoformat()}",
        )
    return n
