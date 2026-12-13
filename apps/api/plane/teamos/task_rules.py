# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The task rules: what happens to the tasks of the Tasks project on its own, whoever changed them and
wherever (our pages, Plane's own screens, Plane's API). Rebuilt from test-plane's org/rules.py and
org/taskrules.py, on the rows a company sets for its flows (models/flow.py, ADR 0006).

Reactions to a change of a work item (hooks.py), seconds after it:

  adopt   A work item made in Plane's own screens gets its task row: its type from its label, its
          department from its owner, else its maker, else the type's default.
  status  A task moved to a state of Plane's "started" group gets today as its start date, when it has
          none and is not overdue. A task completed or cancelled makes the tasks its type's transitions
          name for that (once each). A record (a parent) follows its tasks: started when one of them is,
          completed (or cancelled) once all are closed and none still owes what follows it.
  owner   A task has one owner: of several assignees the latest is kept, with a comment. Its department
          follows an owner from another department, unless it waits to be released.

Jobs (jobs.py), every five minutes, and at once on "Run the rules now" (RULE_JOBS):

  adopt work items made in Plane   what the adopt reaction missed
  return leavers' tasks            open tasks of someone whose end date has come go back to the queue
  mark movers' tasks               open tasks whose owner now sits in another department wait to be released
  add Tasks project members        people in the chart, with a login, join the Tasks project
  escalate overdue tasks           one escalation step per task and run (EscalationStep rows, or the
                                   escalation_days setting when the workspace has none)
  archive closed tasks             archive_days after they closed, as Plane's own Archive does
  make scheduled tasks             each schedule's task for today

Everything the rules write goes through Plane's own code (plane.py) as the system user, so Plane's history
shows it as TeamOS's, and the hooks leave it alone. So the rules tell people themselves (notify.py) what they
did: the owner of a task they made, an assignee they dropped, the person a task is escalated to. The rest of the
inbox (people's changes, deadlines, a new manager) is task_notices.py's.
"""

import calendar
import html
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import audit, jobs, notify, tasks_project, workspace_settings
from .errors import TeamosError
from .field_values import person_name
from .hooks import on_activity
from .models import EscalationStep, FieldValue, Task, TaskSchedule, TaskTypeTransition
from .models.flow import EscalateTo, Frequency
from .models.tasks import TaskOrigin, TaskType
from .permissions import Access, workspace_today
from .plane import (
    ROLE,
    Issue,
    IssueAssignee,
    ProjectMember,
    User,
    add_comment,
    archive_work_item,
    update_work_item,
)
from .rolemap import RoleMap
from .system import system_user
from .views import WorkspaceEndpoint
from .work_tasks import OPEN_GROUPS, spawn

CLOSED_GROUPS = ("completed", "cancelled")
# An assignment younger than this is left to the owner reaction: the movers' job does not mark it.
SETTLING = timedelta(minutes=2)
# The most closed tasks one run archives.
ARCHIVE_BATCH = 200
ONE_OWNER = "<p>A task has one owner: the latest assignee was kept as the owner.</p>"
RUN_NOT_ALLOWED = (
    "You may not run the task rules: only an admin of the workspace, or a role that may manage the company set-up, "
    "runs them."
)
RUNNING = (
    'The task rules are running already (the five-minute pass, or someone else\'s "Run the rules now"). '
    "Try again in a minute."
)


# Job name: how "Run the rules now" counts what it did (one, more than one).
RULE_JOBS = {}


def rule_job(name, one, many):
    """Register a job of the task rules (jobs.job), which "Run the rules now" runs too and counts in these words."""

    def register(fn):
        RULE_JOBS[name] = (one, many)
        return jobs.job(name)(fn)

    return register


def plural(n, word, words=None):
    return f"{n} {word if n == 1 else (words or word + 's')}"


def working_days_between(start, end):
    """The working days (Monday to Friday) after start, up to and including end: a task due on a Friday is
    1 working day overdue on the Monday. 0 when end is not after start."""
    n, day = 0, start
    while day < end:
        day += timedelta(days=1)
        if day.weekday() < 5:
            n += 1
    return n


def falls_on(schedule, day):
    """True when the schedule makes its task on this day. A monthly day the month does not have (the 31st in
    April) is its last day; a yearly date of 29 February is the 28th in other years."""
    start = schedule.starts_on
    if day < start or (schedule.ends_on and day > schedule.ends_on):
        return False
    every = schedule.interval
    if schedule.frequency == Frequency.DAILY:
        return (day - start).days % every == 0
    if schedule.frequency == Frequency.WEEKLY:
        weeks = ((day - timedelta(days=day.weekday())) - (start - timedelta(days=start.weekday()))).days // 7
        return day.weekday() in (schedule.weekdays or []) and weeks % every == 0
    months = (day.year - start.year) * 12 + day.month - start.month
    if schedule.frequency == Frequency.MONTHLY:
        last = calendar.monthrange(day.year, day.month)[1]
        wanted = last if schedule.month_day == -1 else min(schedule.month_day, last)
        return months % every == 0 and day.day == wanted
    last = calendar.monthrange(day.year, start.month)[1]
    return months % (12 * every) == 0 and day.day == min(start.day, last)


class Rules:
    """The task rules in one workspace: its Tasks project and states, today, the system user and the role map."""

    def __init__(self, workspace, project, states, today):
        self.workspace, self.project, self.states, self.today = workspace, project, states, today
        self.system = system_user(workspace)
        self._rolemap = None

    @classmethod
    def of(cls, workspace, today=None):
        """None when the workspace has no Tasks project, or one without a state in each of Plane's groups."""
        project = tasks_project.project_of(workspace)
        if project is None:
            return None
        states = tasks_project.states_of(project)
        if tasks_project.missing_groups(states):
            return None
        return cls(workspace, project, states, today or workspace_today(workspace))

    @property
    def rolemap(self):
        if self._rolemap is None:
            self._rolemap = RoleMap.load(self.workspace.id, self.today)
        return self._rolemap

    @property
    def access(self):
        """The system user's access, which spawn() makes its tasks with."""
        return Access(self.system, self.workspace, ROLE.MEMBER.value, self.rolemap)

    def issue(self, issue_id):
        return (
            Issue.objects.filter(id=issue_id, project=self.project, is_draft=False)
            .select_related("state", "project")
            .first()
        )

    def department_of(self, user_id):
        """The department of the person a login belongs to, while they are in the chart."""
        person = self.rolemap.person_of_user(user_id) if user_id else None
        role = self.rolemap.roles.get(person["role_id"]) if person else None
        return role["department_id"] if role else None

    def key(self, issue):
        return f"{self.project.identifier}-{issue.sequence_id}"

    def name_of(self, user_id):
        """A login's name: the person's in the chart, else Plane's."""
        person = self.rolemap.person_of_user(user_id) if user_id else None
        if person:
            return person["full_name"]
        user = User.objects.filter(id=user_id).first() if user_id else None
        return person_name(user) if user else "someone"

    def owner_of(self, issue):
        """The latest assignee, the task's owner."""
        return (
            IssueAssignee.objects.filter(issue=issue)
            .order_by("-created_at")
            .values_list("assignee_id", flat=True)
            .first()
        )

    def tell(self, user_id, kind, title, body=None, issue=None, link=None, dedupe=None):
        return notify.tell(self.workspace, user_id, kind, title, body, issue, link, dedupe)

    def tell_made(self, issue, body):
        """Tell the owner of a task the rules made."""
        owner = self.owner_of(issue)
        return self.tell(
            owner,
            "assigned",
            f"{self.key(issue)}: {issue.name} is assigned to you",
            body,
            issue,
            dedupe=f"assigned:{issue.id}:{owner}",
        )

    def comment(self, issue, text):
        add_comment(self.system, issue, f"<p>{html.escape(text, quote=False)}</p>")

    # ---- what follows a task ----------------------------------------------------------------
    def owed(self, issue, task):
        """The transitions a closed task has not made yet: its type's, for how it closed and its answer."""
        if task is None or task.is_parent or task.type_id is None or issue.state.group not in CLOSED_GROUPS:
            return []
        out = []
        for t in TaskTypeTransition.objects.filter(
            from_type_id=task.type_id, trigger=issue.state.group, to_type__retired_at__isnull=True
        ).select_related("to_type", "when_option"):
            if (
                t.when_option_id
                and not FieldValue.objects.filter(
                    issue=issue, field_id=t.when_option.field_id, value_option_id=t.when_option_id
                ).exists()
            ):
                continue
            if not Task.objects.filter(previous_issue=issue, transition=t).exists():
                out.append(t)
        return out

    def follow_up(self, issue, task):
        """Make what follows a closed task; the keys of the tasks made."""
        made = []
        parent = Issue.objects.filter(id=issue.parent_id).first() if issue.parent_id else None
        for t in self.owed(issue, task):
            name = f"{t.to_type.name}: {parent.name}" if parent else t.to_type.name
            new = spawn(
                self.access,
                self.project,
                self.states,
                t.to_type,
                parent,
                name,
                None,
                kind=TaskOrigin.CHAIN,
                previous_issue=issue,
                transition=t,
            )
            self.tell_made(new, f"It follows {self.key(issue)}: {issue.name}.")
            made.append(self.key(new))
        return made

    def record_follows(self, parent_id):
        """A record's state from its tasks. The new state's group, or None when it stays."""
        record = self.issue(parent_id)
        if record is None or not Task.objects.filter(issue=record, is_parent=True).exists():
            return None
        kids = list(
            Issue.objects.filter(parent_id=record.id, project=self.project, is_draft=False).select_related("state")
        )
        if not kids:
            return None
        groups = [k.state.group for k in kids]
        tasks = {t.issue_id: t for t in Task.objects.filter(issue_id__in=[k.id for k in kids])}
        target = None
        if all(g in CLOSED_GROUPS for g in groups):
            if not any(self.owed(k, tasks.get(k.id)) for k in kids):
                target = "completed" if "completed" in groups else "cancelled"
        elif any(g in ("started", "completed") for g in groups):
            target = "started"
        if target is None or record.state.group == target:
            return None
        update_work_item(self.system, record, {"state_id": str(self.states[target].id)})
        return target


# ---- reactions to a change ------------------------------------------------------------------------
def task_type_of(workspace, issue):
    label_ids = list(issue.label_issue.filter(deleted_at__isnull=True).values_list("label_id", flat=True))
    if not label_ids:
        return None
    return TaskType.objects.filter(workspace=workspace, retired_at__isnull=True, label_id__in=label_ids).first()


def adopt_issue(rules, issue):
    """The task row of a work item that has none. True when one was made."""
    if Task.objects.filter(issue=issue).exists():
        return False
    task_type = task_type_of(rules.workspace, issue)
    owner = IssueAssignee.objects.filter(issue=issue).order_by("-created_at").values_list("assignee_id", flat=True)
    department = (
        rules.department_of(owner.first())
        or rules.department_of(issue.created_by_id)
        or (task_type.default_department_id if task_type else None)
    )
    _, made = Task.objects.get_or_create(
        issue=issue,
        defaults={
            "workspace": rules.workspace,
            "project": rules.project,
            "type": task_type,
            "department_id": department,
            "origin": TaskOrigin.PLANE,
        },
    )
    return made


@on_activity("adopt")
def adopt(workspace, rows):
    if not any(row.verb == "created" and row.field is None for row in rows):
        return None
    rules = Rules.of(workspace)
    issue = rules.issue(rows[-1].issue_id) if rules else None
    if issue is None:
        return None
    return adopt_issue(rules, issue)


@on_activity("status")
def status_changed(workspace, rows):
    if not any(row.field == "state" for row in rows):
        return None
    rules = Rules.of(workspace)
    issue = rules.issue(rows[-1].issue_id) if rules else None
    if issue is None:
        return None
    done = {}
    group = issue.state.group
    if (
        group == "started"
        and issue.start_date is None
        and (issue.target_date is None or rules.today <= issue.target_date)
    ):
        update_work_item(rules.system, issue, {"start_date": rules.today.isoformat()})
        done["start_date"] = rules.today.isoformat()
    if group in CLOSED_GROUPS:
        made = rules.follow_up(issue, Task.objects.filter(issue=issue).first())
        if made:
            done["made"] = made
    if issue.parent_id:
        record = rules.record_follows(issue.parent_id)
        if record:
            done["record"] = record
    return done


@on_activity("owner")
def owner_changed(workspace, rows):
    if not any(row.field == "assignees" for row in rows):
        return None
    rules = Rules.of(workspace)
    issue = rules.issue(rows[-1].issue_id) if rules else None
    if issue is None:
        return None
    done = {}
    owners = list(
        IssueAssignee.objects.filter(issue=issue).order_by("created_at").values_list("assignee_id", flat=True)
    )
    if len(owners) > 1:
        dropped, owners = owners[:-1], owners[-1:]
        update_work_item(rules.system, issue, {"assignee_ids": [str(owners[0])]})
        add_comment(rules.system, issue, ONE_OWNER)
        done["kept"] = str(owners[0])
        actor, kept = rows[-1].actor_id, rules.name_of(owners[0])
        for user_id in dropped:
            if user_id != actor:
                rules.tell(
                    user_id,
                    "reassigned",
                    f"{rules.key(issue)}: {issue.name} is no longer yours",
                    f"A task has one owner: it stays with {kept}, assigned after you.",
                    issue,
                    dedupe=f"one-owner:{rows[-1].id}:{user_id}",
                )
    task = Task.objects.filter(issue=issue).first()
    if not owners or task is None or task.moved_at is not None:
        return done
    department = rules.department_of(owners[0])
    if department and department != task.department_id:
        task.department_id = department
        task.save(update_fields=["department", "updated_at"])
        done["department_id"] = str(department)
    return done


# ---- jobs ----------------------------------------------------------------------------------------
def open_tasks(rules):
    return Task.objects.filter(
        project=rules.project,
        is_parent=False,
        issue__is_draft=False,
        issue__archived_at__isnull=True,
        issue__deleted_at__isnull=True,
        issue__state__group__in=OPEN_GROUPS,
    )


@rule_job(
    "adopt work items made in Plane", "work item made in Plane became a task", "work items made in Plane became tasks"
)
def adopt_missed(workspace, today):
    """Work items of the Tasks project with no task row (the adopt reaction missed them), 50 a run."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    issues = Issue.objects.filter(project=rules.project, is_draft=False).exclude(
        id__in=Task.objects.filter(project=rules.project).values("issue_id")
    )
    return sum(adopt_issue(rules, issue) for issue in issues.order_by("created_at")[:50])


@rule_job(
    "return leavers' tasks",
    "task of someone who left went back to the queue",
    "tasks of people who left went back to the queue",
)
def return_leavers_tasks(workspace, today):
    """Open tasks of someone whose end date has come go back to their department's queue (from To do back to
    Backlog), with a comment, and lose the moved marker. Returns how many."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    rolemap = rules.rolemap
    gone = {}
    for person in rolemap.people.values():
        if person["user_id"] and person["end_date"] and person["end_date"] <= today:
            if rolemap.person_of_user(person["user_id"]) is None:
                gone[person["user_id"]] = person["full_name"]
    if not gone:
        return 0
    n = 0
    issues = (
        Issue.objects.filter(
            project=rules.project,
            is_draft=False,
            archived_at__isnull=True,
            state__group__in=OPEN_GROUPS,
            issue_assignee__assignee_id__in=list(gone),
            issue_assignee__deleted_at__isnull=True,
        )
        .distinct()
        .select_related("state", "project")
    )
    for issue in issues:
        owners = list(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
        stay = [str(u) for u in owners if u not in gone]
        names = " and ".join(sorted(gone[u] for u in owners if u in gone))
        data = {"assignee_ids": stay}
        if not stay and issue.state.group == "unstarted":
            data["state_id"] = str(rules.states["backlog"].id)
        update_work_item(rules.system, issue, data)
        rules.comment(
            issue,
            f"Back in the department's queue: {names} has left."
            if not stay
            else f"{names} has left, and no longer owns this task.",
        )
        Task.objects.filter(issue=issue).update(
            moved_at=None, moved_from_user=None, moved_to_department=None, updated_at=timezone.now()
        )
        n += 1
    return n


@rule_job(
    "mark movers' tasks",
    "task of someone who moved waits to be released",
    "tasks of people who moved wait to be released",
)
def mark_movers_tasks(workspace, today):
    """An open task whose owner now sits in another department (a planned move that took effect, a role
    change) waits for its old department's lead to release it (task_board.release). Returns how many."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    tasks = {t.issue_id: t for t in open_tasks(rules).filter(moved_at__isnull=True, department__isnull=False)}
    owners = {}
    for row in IssueAssignee.objects.filter(issue_id__in=list(tasks)).order_by("created_at"):
        owners[row.issue_id] = row
    settled = timezone.now() - SETTLING
    n = 0
    for issue_id, row in owners.items():
        if row.created_at > settled:
            continue
        department = rules.department_of(row.assignee_id)
        if department and department != tasks[issue_id].department_id:
            Task.objects.filter(issue_id=issue_id).update(
                moved_at=timezone.now(),
                moved_from_user_id=row.assignee_id,
                moved_to_department_id=department,
                updated_at=timezone.now(),
            )
            n += 1
    return n


@rule_job("add Tasks project members", "person joined the Tasks project", "people joined the Tasks project")
def add_project_members(workspace, today):
    """People in the chart today, with a login, who are members of the workspace and not of the Tasks project
    join it (Plane assigns a work item only to its project's members). A guest of the workspace is left out."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    users = {p["user_id"] for p in rules.rolemap.active.values() if p["user_id"]}
    have = set(
        ProjectMember.objects.filter(project=rules.project, member_id__in=users, is_active=True).values_list(
            "member_id", flat=True
        )
    )
    return sum(tasks_project.make_member(rules.project, user) for user in User.objects.filter(id__in=users - have))


def escalation_steps(rules):
    """{task type id, or None for the workspace's own: [steps in order]}. A workspace with no steps at all has
    the escalation_days setting's two, as test-plane had: the team lead after N working days, the role above
    after 2N (0: none)."""
    steps = {}
    for step in EscalationStep.objects.filter(workspace=rules.workspace).order_by("position"):
        steps.setdefault(step.task_type_id, []).append(step)
    if not steps:
        days = workspace_settings.get(rules.workspace, "escalation_days")
        if days:
            steps[None] = [
                EscalationStep(position=1, after_working_days=days, escalate_to=EscalateTo.TEAM_LEAD),
                EscalationStep(position=2, after_working_days=2 * days, escalate_to=EscalateTo.ROLE_ABOVE),
            ]
    return steps


def escalation_target(rules, task, owner, steps, index):
    """(the person a step escalates to, in words), or (None, None) when there is nobody. The team lead of a
    task the lead owns is their manager; the role above is the manager of whoever the step before went to
    (at the first step, of the owner, or of the department's lead when nobody owns it)."""
    rolemap = rules.rolemap
    step = steps[index]
    lead = rolemap.department_lead(task.department_id) if task.department_id else None
    if step.escalate_to == EscalateTo.ROLE:
        return rolemap.resolve_holder(step.role_id), None
    if step.escalate_to == EscalateTo.TEAM_LEAD:
        if lead and owner and lead["id"] == owner["id"]:
            return rolemap.manager_of(lead), "the role above"
        return lead, "the team lead"
    before = escalation_target(rules, task, owner, steps, index - 1)[0] if index else (owner or lead)
    return (rolemap.manager_of(before) if before else None), "the role above"


@rule_job("escalate overdue tasks", "escalation step taken", "escalation steps taken")
def escalate(workspace, today):
    """An open task past its deadline takes its next escalation step once it is that many working days overdue:
    one step per task and run, a comment and an audit row (and, with the step's set_priority, a new priority).
    The owner does not change. A task that is closed, or no longer overdue, starts again from no step.
    Returns how many steps were taken."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    Task.objects.filter(project=rules.project, escalation_level__gt=0).filter(
        Q(issue__state__group__in=CLOSED_GROUPS) | Q(issue__target_date__isnull=True) | Q(issue__target_date__gte=today)
    ).update(escalation_level=0, escalated_at=None, updated_at=timezone.now())
    steps_of = escalation_steps(rules)
    if not steps_of:
        return 0
    n = 0
    overdue = open_tasks(rules).filter(issue__target_date__lt=today).select_related("issue", "issue__project")
    for task in overdue:
        steps = steps_of.get(task.type_id) or steps_of.get(None) or []
        index = next((i for i, s in enumerate(steps) if s.position > task.escalation_level), None)
        if index is None:
            continue
        step, issue = steps[index], task.issue
        days = working_days_between(issue.target_date, today)
        if days < step.after_working_days:
            continue
        owner_id = rules.owner_of(issue)
        owner = rules.rolemap.person_of_user(owner_id) if owner_id else None
        target, words = escalation_target(rules, task, owner, steps, index)
        if target is None:
            continue  # nobody to go to: it stays where it is
        role = rules.rolemap.roles[target["role_id"]]["name"]
        to = f"{words}, {target['full_name']} ({role})" if words else f"{target['full_name']} ({role})"
        text = f"Escalated to {to}: {plural(days, 'working day')} past the deadline of {issue.target_date.isoformat()}."
        if step.set_priority and issue.priority != step.set_priority:
            update_work_item(rules.system, issue, {"priority": step.set_priority})
            text += f" Priority set to {step.set_priority}."
        add_comment(
            rules.system, issue, f"<p><strong>Escalation {step.position}:</strong> {html.escape(text, quote=False)}</p>"
        )
        before = task.escalation_level
        Task.objects.filter(issue_id=issue.id).update(
            escalation_level=step.position, escalated_at=timezone.now(), updated_at=timezone.now()
        )
        audit.record(
            workspace,
            None,
            "tickets",
            "escalated",
            "task",
            issue.id,
            f'{rules.key(issue)} "{issue.name}": {text}',
            before={"escalation_level": before},
            after={"escalation_level": step.position, "to": target["full_name"]},
        )
        rules.tell(
            target["user_id"],
            "escalated",
            f"{rules.key(issue)}: {issue.name} is escalated to you",
            f"{plural(days, 'working day')} past the deadline of {issue.target_date.isoformat()}. "
            f"Owner: {rules.name_of(owner_id) if owner_id else 'nobody (the department queue)'}.",
            issue,
            dedupe=f"escalated:{issue.id}:{step.position}:{issue.target_date.isoformat()}",
        )
        n += 1
    return n


@rule_job("archive closed tasks", "closed task archived", "closed tasks archived")
def archive_closed_tasks(workspace, today):
    """Completed and cancelled work items of the Tasks project, closed and not changed for archive_days, are
    archived as Plane's own Archive does it (plane.archive_work_item), as the system user. A record waits until
    it and all its tasks are; it then takes them along. A task of a record goes with its record. Returns how many."""
    days = workspace_settings.get(workspace, "archive_days")
    rules = Rules.of(workspace, today) if days else None
    if rules is None:
        return 0
    cutoff = timezone.now() - timedelta(days=days)
    old = (
        Issue.objects.filter(project=rules.project, is_draft=False, archived_at__isnull=True)
        .filter(state__group__in=CLOSED_GROUPS, updated_at__lt=cutoff)
        .filter(Q(completed_at__isnull=True) | Q(completed_at__lt=cutoff))
    )
    old_ids = set(old.values_list("id", flat=True))
    records = set(Task.objects.filter(project=rules.project, is_parent=True).values_list("issue_id", flat=True))
    waiting = set(
        Issue.objects.filter(project=rules.project, is_draft=False, archived_at__isnull=True, parent_id__isnull=False)
        .exclude(id__in=old_ids)
        .values_list("parent_id", flat=True)
    )
    alone = [
        issue
        for issue in old.select_related("state", "project").order_by("updated_at")
        if issue.parent_id not in records and issue.id not in waiting
    ][:ARCHIVE_BATCH]
    along = list(
        Issue.objects.filter(
            parent_id__in=[i.id for i in alone if i.id in records], is_draft=False, archived_at__isnull=True
        ).select_related("state", "project")
    )
    for issue in alone + along:
        archive_work_item(rules.system, issue, automation=True)
    n = len(alone) + len(along)
    if n:
        audit.record(
            workspace,
            None,
            "tickets",
            "archived",
            "project",
            rules.project.id,
            f"Archived {plural(n, 'closed task')} closed more than {plural(days, 'day')} ago",
        )
    return n


@rule_job("make scheduled tasks", "scheduled task made", "scheduled tasks made")
def make_scheduled_tasks(workspace, today):
    """Each schedule's task for today, once (a date the jobs did not run on is not made later). Named by the
    schedule's title with {date} as today, else "<type>: <date>". Returns how many were made."""
    rules = Rules.of(workspace, today)
    if rules is None:
        return 0
    schedules = (
        TaskSchedule.objects.filter(workspace=workspace, paused_at__isnull=True, task_type__retired_at__isnull=True)
        .filter(starts_on__lte=today)
        .filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today))
        .select_related("task_type")
        .order_by("created_at")
    )
    n = 0
    for schedule in schedules:
        if not falls_on(schedule, today) or Task.objects.filter(schedule=schedule, scheduled_for=today).exists():
            continue
        date = today.isoformat()
        name = schedule.title.replace("{date}", date) if schedule.title else f"{schedule.task_type.name}: {date}"
        made = spawn(
            rules.access,
            rules.project,
            rules.states,
            schedule.task_type,
            None,
            name,
            None,
            kind=TaskOrigin.RECURRING,
            department_id=schedule.department_id,
            schedule=schedule,
            scheduled_for=today,
        )
        rules.tell_made(made, f"Made by its schedule for {date}.")
        n += 1
    return n


# ---- "Run the rules now" -------------------------------------------------------------------------


def run_now(access):
    """The task rules' jobs, now, for one workspace: an admin of the workspace or a role that may edit the chart."""
    if not access.can("can_edit_chart"):
        raise TeamosError(RUN_NOT_ALLOWED, code="not_allowed", status=403)
    tasks_project.require(access.workspace)
    results = jobs.run_for(access.workspace, names=set(RULE_JOBS))
    if results is None:
        raise TeamosError(RUNNING, code="running", status=409)
    done, failed = [], []
    for name, (one, many) in RULE_JOBS.items():
        result = results.get(name)
        if isinstance(result, str):
            failed.append(f"{name[0].upper()}{name[1:]}: {result.removeprefix('failed: ')}")
        elif result:
            done.append(f"{result} {one if result == 1 else many}")
    summary = "; ".join(done) + "." if done else "Nothing to do: every task was already as the rules want it."
    return {"ran": results, "summary": summary[0].upper() + summary[1:], "failed": failed}


class RunRules(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/rules/run/."""

    def post(self, request, slug):
        return Response(run_now(self.access), status=status.HTTP_200_OK)
