# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The task rules (task_rules.py): the reactions to a change and the jobs, and "Run the rules now"."""

import datetime

import pytest
from django.utils import timezone

from plane.db.models import Issue, IssueActivity, IssueAssignee, IssueComment, IssueLabel, ProjectMember, State
from plane.teamos import hooks, jobs, task_rules
from plane.teamos.models import (
    Audit,
    EscalationStep,
    FieldOption,
    FieldValue,
    Person,
    Setting,
    Task,
    TaskSchedule,
    TaskType,
    TaskTypeTransition,
)
from plane.teamos.permissions import workspace_today
from plane.teamos.task_rules import falls_on, working_days_between

from .harbour import LONG_AGO, client_for

BASE = "/api/teamos/workspaces/harbour/"
TASKS, RUN = f"{BASE}tasks/", f"{BASE}rules/run/"


def made(answer):
    assert answer.status_code == 201, answer.json()
    return Issue.objects.get(id=answer.json()["task"]["id"])


def state(project, group):
    return State.objects.get(project=project, group=group)


def react(issue, actor, field, only, verb="updated"):
    """What the hook would hand the reactions after a change of this field."""
    row = IssueActivity.objects.create(
        issue=issue, project=issue.project, workspace=issue.workspace, actor=actor, verb=verb, field=field
    )
    return hooks.react([str(row.id)], only=[only])[only]


def move(issue, project, group):
    Issue.objects.filter(id=issue.id).update(state=state(project, group))
    return Issue.objects.get(id=issue.id)


def owners(issue):
    return list(IssueAssignee.objects.filter(issue=issue).values_list("assignee__username", flat=True))


def comments(issue):
    return [c.comment_html for c in IssueComment.objects.filter(issue=issue).order_by("created_at")]


@pytest.fixture
def rules(tasks):
    """Lena gives Hugo an inspection; a Claims task waits in the queue; Harper owns a People task."""
    lena, harper = client_for(tasks["head"]), client_for(tasks["hr"])
    van = made(
        lena.post(
            TASKS,
            {
                "name": "Inspect the van",
                "owner_user_id": str(tasks["handler"].id),
                "type_id": tasks["inspection"]["id"],
            },
            format="json",
        )
    )
    queued = made(
        lena.post(TASKS, {"name": "Call the garage", "department_id": str(tasks["claims"].id)}, format="json")
    )
    own = made(harper.post(TASKS, {"name": "Welcome pack", "owner_user_id": str(tasks["hr"].id)}, format="json"))
    return {
        **tasks,
        "van": van,
        "queued": queued,
        "own": own,
        "today": workspace_today(tasks["ws"]),
        "inspection_type": TaskType.objects.get(id=tasks["inspection"]["id"]),
        "report_type": TaskType.objects.get(id=tasks["report"]["id"]),
    }


class TestDays:
    def test_working_days_between(self):
        friday = datetime.date(2026, 12, 11)
        assert working_days_between(friday, friday) == 0
        assert working_days_between(friday, friday + datetime.timedelta(days=1)) == 0
        assert working_days_between(friday, friday + datetime.timedelta(days=3)) == 1
        assert working_days_between(friday, friday + datetime.timedelta(days=7)) == 5

    def test_when_a_schedule_falls(self):
        start = datetime.date(2026, 1, 1)  # a Thursday

        def on(day, **kw):
            return falls_on(TaskSchedule(starts_on=start, interval=kw.pop("interval", 1), **kw), day)

        assert on(datetime.date(2026, 1, 3), frequency="daily", interval=2)
        assert not on(datetime.date(2026, 1, 4), frequency="daily", interval=2)
        assert not on(datetime.date(2025, 12, 31), frequency="daily")
        # Every other week, on Mondays and Wednesdays: the week of 1 January, then two weeks on.
        assert not on(datetime.date(2026, 1, 5), frequency="weekly", interval=2, weekdays=[0, 2])
        assert on(datetime.date(2026, 1, 12), frequency="weekly", interval=2, weekdays=[0, 2])
        assert not on(datetime.date(2026, 1, 13), frequency="weekly", interval=2, weekdays=[0, 2])
        # The 31st is the last day of a shorter month; -1 is always the last day.
        assert on(datetime.date(2026, 4, 30), frequency="monthly", month_day=31)
        assert on(datetime.date(2026, 2, 28), frequency="monthly", month_day=-1)
        assert not on(datetime.date(2026, 2, 27), frequency="monthly", month_day=-1)
        assert not on(datetime.date(2026, 3, 31), frequency="monthly", month_day=31, interval=3)
        assert on(datetime.date(2026, 4, 30), frequency="monthly", month_day=31, interval=3)
        leap = datetime.date(2024, 2, 29)
        assert falls_on(TaskSchedule(starts_on=leap, interval=1, frequency="yearly"), datetime.date(2025, 2, 28))
        assert falls_on(TaskSchedule(starts_on=leap, interval=1, frequency="yearly"), datetime.date(2028, 2, 29))
        assert not falls_on(TaskSchedule(starts_on=leap, interval=2, frequency="yearly"), datetime.date(2025, 2, 28))
        ended = TaskSchedule(starts_on=start, interval=1, frequency="daily", ends_on=datetime.date(2026, 1, 2))
        assert not falls_on(ended, datetime.date(2026, 1, 3))


@pytest.mark.django_db
class TestStatus:
    def test_started_sets_the_start_date_unless_overdue(self, rules):
        van = move(rules["van"], rules["project"], "started")
        assert react(van, rules["handler"], "state", "status") == {"start_date": rules["today"].isoformat()}
        assert Issue.objects.get(id=van.id).start_date == rules["today"]
        late = rules["queued"]
        Issue.objects.filter(id=late.id).update(target_date=rules["today"] - datetime.timedelta(days=1))
        late = move(late, rules["project"], "started")
        assert react(late, rules["head"], "state", "status") == {}
        assert Issue.objects.get(id=late.id).start_date is None

    def test_completed_makes_what_follows_once(self, rules):
        TaskTypeTransition.objects.create(
            workspace=rules["ws"], from_type=rules["inspection_type"], to_type=rules["report_type"]
        )
        van = move(rules["van"], rules["project"], "completed")
        result = react(van, rules["handler"], "state", "status")
        assert result == {"made": ["WRK-4"]}
        report = Issue.objects.get(project=rules["project"], sequence_id=4)
        task = Task.objects.get(issue=report)
        assert report.name == "Report"
        assert task.type == rules["report_type"] and task.origin == "chain" and task.previous_issue_id == van.id
        assert task.department == rules["people_dept"]
        assert owners(report) == ["hr"] and report.state.group == "unstarted"
        assert report.created_by.username == "teamos_system"
        assert react(van, rules["handler"], "state", "status") == {}
        assert Task.objects.filter(previous_issue=van).count() == 1

    def test_only_for_its_answer_and_its_trigger(self, rules):
        fail = FieldOption.objects.get(label="Fail")
        TaskTypeTransition.objects.create(
            workspace=rules["ws"], from_type=rules["inspection_type"], to_type=rules["report_type"], when_option=fail
        )
        TaskTypeTransition.objects.create(
            workspace=rules["ws"],
            from_type=rules["inspection_type"],
            to_type=rules["inspection_type"],
            trigger="cancelled",
            when_option=fail,
        )
        van = move(rules["van"], rules["project"], "completed")
        assert react(van, rules["handler"], "state", "status") == {}
        FieldValue.objects.create(workspace=rules["ws"], issue=van, field=fail.field, value_option=fail)
        assert react(van, rules["handler"], "state", "status") == {"made": ["WRK-4"]}
        assert Issue.objects.get(project=rules["project"], sequence_id=4).name == "Report"

    def test_a_record_follows_its_tasks(self, rules):
        record = rules["queued"]
        Task.objects.filter(issue=record).update(is_parent=True)
        Issue.objects.filter(id__in=[rules["van"].id, rules["own"].id]).update(parent=record)
        van = move(rules["van"], rules["project"], "started")
        assert react(van, rules["handler"], "state", "status")["record"] == "started"
        assert Issue.objects.get(id=record.id).state.group == "started"
        move(rules["own"], rules["project"], "cancelled")
        van = move(van, rules["project"], "completed")
        assert react(van, rules["handler"], "state", "status") == {"record": "completed"}
        assert Issue.objects.get(id=record.id).state.group == "completed"
        # A finished task that still owes what follows keeps the record open: here it is made at once.
        TaskTypeTransition.objects.create(
            workspace=rules["ws"], from_type=rules["inspection_type"], to_type=rules["report_type"]
        )
        Issue.objects.filter(id=record.id).update(state=state(rules["project"], "started"))
        result = react(van, rules["handler"], "state", "status")
        assert result["made"] == ["WRK-4"] and "record" not in result
        report = Issue.objects.get(project=rules["project"], sequence_id=4)
        assert report.parent_id == record.id and report.name == "Report: Call the garage"

    def test_all_cancelled_cancels_the_record(self, rules):
        record = rules["queued"]
        Task.objects.filter(issue=record).update(is_parent=True)
        Issue.objects.filter(id=rules["own"].id).update(parent=record)
        own = move(rules["own"], rules["project"], "cancelled")
        assert react(own, rules["hr"], "state", "status") == {"record": "cancelled"}


@pytest.mark.django_db
class TestOwner:
    def test_one_owner_the_latest(self, rules):
        van = rules["van"]
        IssueAssignee.objects.create(issue=van, project=rules["project"], workspace=rules["ws"], assignee=rules["head"])
        result = react(van, rules["head"], "assignees", "owner")
        assert result == {"kept": str(rules["head"].id)}
        assert owners(van) == ["head"]
        assert comments(van) == [task_rules.ONE_OWNER]

    def test_the_department_follows_the_owner(self, rules):
        van = rules["van"]
        IssueAssignee.objects.filter(issue=van).delete()
        IssueAssignee.objects.create(issue=van, project=rules["project"], workspace=rules["ws"], assignee=rules["hr"])
        assert react(van, rules["head"], "assignees", "owner") == {"department_id": str(rules["people_dept"].id)}
        assert Task.objects.get(issue=van).department == rules["people_dept"]

    def test_not_while_it_waits_to_be_released(self, rules):
        van = rules["van"]
        Task.objects.filter(issue=van).update(moved_at=timezone.now())
        IssueAssignee.objects.filter(issue=van).delete()
        IssueAssignee.objects.create(issue=van, project=rules["project"], workspace=rules["ws"], assignee=rules["hr"])
        assert react(van, rules["head"], "assignees", "owner") == {}
        assert Task.objects.get(issue=van).department == rules["claims"]


@pytest.mark.django_db
class TestAdopt:
    def plane_item(self, rules, name):
        """A work item made in Plane's own screens: Hugo assigned, the Inspection label, no task row."""
        issue = Issue.objects.create(
            name=name,
            project=rules["project"],
            workspace=rules["ws"],
            state=state(rules["project"], "unstarted"),
        )
        # Plane's save takes the maker from the request; there is none here.
        Issue.objects.filter(id=issue.id).update(created_by=rules["hr"])
        label = rules["inspection_type"].label
        IssueLabel.objects.create(issue=issue, label=label, project=rules["project"], workspace=rules["ws"])
        IssueAssignee.objects.create(
            issue=issue, project=rules["project"], workspace=rules["ws"], assignee=rules["handler"]
        )
        return issue

    def test_a_work_item_made_in_plane_becomes_a_task(self, rules):
        issue = self.plane_item(rules, "Made in Plane")
        assert react(issue, rules["hr"], None, "adopt", verb="created") is True
        task = Task.objects.get(issue=issue)
        assert task.type == rules["inspection_type"] and task.department == rules["claims"]
        assert task.origin == "plane"
        assert react(issue, rules["hr"], None, "adopt", verb="created") is False

    def test_the_job_adopts_what_the_reaction_missed(self, rules):
        issue = self.plane_item(rules, "Missed")
        IssueAssignee.objects.filter(issue=issue).delete()
        assert task_rules.adopt_missed(rules["ws"], rules["today"]) == 1
        assert Task.objects.get(issue=issue).department == rules["people_dept"]  # Harper made it
        assert task_rules.adopt_missed(rules["ws"], rules["today"]) == 0


@pytest.mark.django_db
class TestPeople:
    def test_a_leavers_open_tasks_go_back_to_the_queue(self, rules):
        done = made(
            client_for(rules["head"]).post(
                TASKS, {"name": "Old one", "owner_user_id": str(rules["handler"].id)}, format="json"
            )
        )
        move(done, rules["project"], "completed")
        Task.objects.filter(issue=rules["van"]).update(moved_at=timezone.now())
        Person.objects.filter(user=rules["handler"]).update(end_date=rules["today"])
        assert task_rules.return_leavers_tasks(rules["ws"], rules["today"]) == 1
        van = Issue.objects.get(id=rules["van"].id)
        assert owners(van) == [] and van.state.group == "backlog"
        assert comments(van) == ["<p>Back in the department's queue: Hugo has left.</p>"]
        assert Task.objects.get(issue=van).moved_at is None
        assert owners(done) == ["handler"]
        assert task_rules.return_leavers_tasks(rules["ws"], rules["today"]) == 0

    def test_someone_leaving_later_keeps_their_tasks(self, rules):
        Person.objects.filter(user=rules["handler"]).update(end_date=rules["today"] + datetime.timedelta(days=1))
        assert task_rules.return_leavers_tasks(rules["ws"], rules["today"]) == 0
        assert owners(rules["van"]) == ["handler"]

    def test_a_movers_tasks_wait_to_be_released(self, rules):
        Person.objects.filter(user=rules["handler"]).update(role=rules["officer"])
        # A fresh assignment is left to the owner reaction.
        assert task_rules.mark_movers_tasks(rules["ws"], rules["today"]) == 0
        IssueAssignee.objects.filter(issue=rules["van"]).update(
            created_at=timezone.now() - datetime.timedelta(minutes=5)
        )
        assert task_rules.mark_movers_tasks(rules["ws"], rules["today"]) == 1
        task = Task.objects.get(issue=rules["van"])
        assert task.moved_at is not None and task.moved_from_user == rules["handler"]
        assert task.moved_to_department == rules["people_dept"] and task.department == rules["claims"]
        assert task_rules.mark_movers_tasks(rules["ws"], rules["today"]) == 0

    def test_people_in_the_chart_join_the_tasks_project(self, rules):
        Person.objects.create(
            workspace=rules["ws"],
            full_name="Nina",
            email="newcomer@example.com",
            role=rules["handler_role"],
            user=rules["newcomer"],
            start_date=LONG_AGO,
        )
        # Picking the Tasks project made every member of the workspace a member; Nina has left it since.
        ProjectMember.objects.filter(project=rules["project"], member=rules["newcomer"]).update(is_active=False)
        assert task_rules.add_project_members(rules["ws"], rules["today"]) == 1
        member = ProjectMember.objects.get(project=rules["project"], member=rules["newcomer"], is_active=True)
        assert member.role == 15
        assert task_rules.add_project_members(rules["ws"], rules["today"]) == 0


@pytest.mark.django_db
class TestEscalation:
    def overdue(self, rules, issue, days=7):
        Issue.objects.filter(id=issue.id).update(target_date=rules["today"] - datetime.timedelta(days=days))

    def test_the_setting_team_lead_then_the_role_above(self, rules):
        self.overdue(rules, rules["van"])
        assert task_rules.escalate(rules["ws"], rules["today"]) == 1
        deadline = (rules["today"] - datetime.timedelta(days=7)).isoformat()
        text = f"Escalated to the team lead, Lena (Head of Claims): 5 working days past the deadline of {deadline}."
        assert comments(rules["van"]) == [f"<p><strong>Escalation 1:</strong> {text}</p>"]
        assert Task.objects.get(issue=rules["van"]).escalation_level == 1
        row = Audit.objects.get(workspace=rules["ws"], action="escalated")
        assert row.area == "tickets" and row.actor_user is None and row.summary == f'WRK-1 "Inspect the van": {text}'
        assert owners(rules["van"]) == ["handler"]
        # The role above Lena: nobody, so it stays at the first step.
        assert task_rules.escalate(rules["ws"], rules["today"]) == 0
        assert Task.objects.get(issue=rules["van"]).escalation_level == 1

    def test_the_leads_own_task_starts_one_higher(self, rules):
        self.overdue(rules, rules["own"])
        assert task_rules.escalate(rules["ws"], rules["today"]) == 1
        assert "Escalated to the role above, Lena (Head of Claims)" in comments(rules["own"])[0]

    def test_not_overdue_long_enough(self, rules):
        self.overdue(rules, rules["van"], days=1)
        assert task_rules.escalate(rules["ws"], rules["today"]) == 0

    def test_steps_of_the_workspace_and_a_new_priority(self, rules):
        EscalationStep.objects.create(
            workspace=rules["ws"],
            position=1,
            after_working_days=1,
            escalate_to="role",
            role=rules["officer"],
            set_priority="urgent",
        )
        self.overdue(rules, rules["van"])
        assert task_rules.escalate(rules["ws"], rules["today"]) == 1
        van = Issue.objects.get(id=rules["van"].id)
        assert van.priority == "urgent"
        assert "Escalated to Harper (HR Officer): 5 working days past" in comments(van)[-1]
        assert comments(van)[-1].endswith("Priority set to urgent.</p>")
        assert task_rules.escalate(rules["ws"], rules["today"]) == 0

    def test_a_types_own_steps_come_first(self, rules):
        EscalationStep.objects.create(
            workspace=rules["ws"],
            task_type=rules["inspection_type"],
            position=1,
            after_working_days=10,
            escalate_to="team_lead",
        )
        EscalationStep.objects.create(workspace=rules["ws"], position=1, after_working_days=1, escalate_to="team_lead")
        self.overdue(rules, rules["van"])
        self.overdue(rules, rules["queued"])
        assert task_rules.escalate(rules["ws"], rules["today"]) == 1
        assert Task.objects.get(issue=rules["van"]).escalation_level == 0
        assert Task.objects.get(issue=rules["queued"]).escalation_level == 1

    def test_closed_or_no_longer_overdue_starts_again(self, rules):
        self.overdue(rules, rules["van"])
        task_rules.escalate(rules["ws"], rules["today"])
        Issue.objects.filter(id=rules["van"].id).update(target_date=rules["today"])
        task_rules.escalate(rules["ws"], rules["today"])
        assert Task.objects.get(issue=rules["van"]).escalation_level == 0

    def test_off(self, rules):
        Setting.objects.create(workspace=rules["ws"], key="escalation_days", value=0)
        self.overdue(rules, rules["van"])
        assert task_rules.escalate(rules["ws"], rules["today"]) == 0


@pytest.mark.django_db
class TestArchive:
    def closed(self, rules, issue, days, group="completed"):
        moment = timezone.now() - datetime.timedelta(days=days)
        Issue.objects.filter(id=issue.id).update(
            state=state(rules["project"], group), updated_at=moment, completed_at=moment
        )

    def test_closed_long_enough_is_archived_as_plane_does(self, rules):
        self.closed(rules, rules["van"], 40)
        self.closed(rules, rules["own"], 10, "cancelled")
        assert task_rules.archive_closed_tasks(rules["ws"], rules["today"]) == 1
        assert Issue.objects.get(id=rules["van"].id).archived_at == timezone.now().date()
        assert Issue.objects.get(id=rules["own"].id).archived_at is None
        row = Audit.objects.get(workspace=rules["ws"], action="archived")
        assert row.summary == "Archived 1 closed task closed more than 30 days ago" and row.actor_user is None
        assert task_rules.archive_closed_tasks(rules["ws"], rules["today"]) == 0

    def test_a_record_goes_with_its_tasks(self, rules):
        record = rules["queued"]
        Task.objects.filter(issue=record).update(is_parent=True)
        Issue.objects.filter(id__in=[rules["van"].id, rules["own"].id]).update(parent=record)
        self.closed(rules, rules["van"], 40)
        self.closed(rules, record, 40)
        # One of its tasks is still open: neither the record nor its closed task goes.
        assert task_rules.archive_closed_tasks(rules["ws"], rules["today"]) == 0
        self.closed(rules, rules["own"], 35, "cancelled")
        assert task_rules.archive_closed_tasks(rules["ws"], rules["today"]) == 3
        assert (
            Issue.objects.filter(
                id__in=[record.id, rules["van"].id, rules["own"].id], archived_at__isnull=False
            ).count()
            == 3
        )

    def test_off(self, rules):
        Setting.objects.create(workspace=rules["ws"], key="archive_days", value=0)
        self.closed(rules, rules["van"], 400)
        assert task_rules.archive_closed_tasks(rules["ws"], rules["today"]) == 0


@pytest.mark.django_db
class TestSchedules:
    def test_each_schedule_makes_its_task_once_a_date(self, rules):
        daily = TaskSchedule.objects.create(
            workspace=rules["ws"], task_type=rules["report_type"], frequency="daily", starts_on=rules["today"]
        )
        TaskSchedule.objects.create(
            workspace=rules["ws"],
            task_type=rules["inspection_type"],
            frequency="daily",
            starts_on=rules["today"],
            title="Yard check {date}",
            department=rules["people_dept"],
        )
        TaskSchedule.objects.create(
            workspace=rules["ws"],
            task_type=rules["report_type"],
            frequency="daily",
            starts_on=rules["today"],
            paused_at=timezone.now(),
        )
        assert task_rules.make_scheduled_tasks(rules["ws"], rules["today"]) == 2
        date = rules["today"].isoformat()
        report = Task.objects.get(schedule=daily)
        assert report.issue.name == f"Report: {date}" and report.origin == "recurring"
        assert report.scheduled_for == rules["today"] and report.department == rules["people_dept"]
        yard = Task.objects.get(issue__name=f"Yard check {date}")
        assert yard.department == rules["people_dept"] and yard.type == rules["inspection_type"]
        assert owners(yard.issue) == ["hr"]
        assert task_rules.make_scheduled_tasks(rules["ws"], rules["today"]) == 0


@pytest.mark.django_db
class TestRunNow:
    def test_whoever_may_edit_the_chart_runs_them(self, rules):
        Issue.objects.filter(id=rules["van"].id).update(target_date=rules["today"] - datetime.timedelta(days=7))
        answer = client_for(rules["hr"]).post(RUN)
        assert answer.status_code == 200, answer.json()
        body = answer.json()
        assert body["ran"]["escalate overdue tasks"] == 1 and body["failed"] == []
        assert set(body["ran"]) == set(task_rules.RULE_JOBS)
        assert body["summary"] == "1 escalation step taken."
        again = client_for(rules["admin"]).post(RUN).json()
        assert again["summary"] == "Nothing to do: every task was already as the rules want it."

    def test_others_may_not(self, rules):
        answer = client_for(rules["handler"]).post(RUN)
        assert answer.status_code == 403 and answer.json()["error"] == task_rules.RUN_NOT_ALLOWED

    def test_not_set_up(self, company):
        answer = client_for(company["hr"]).post(RUN)
        assert answer.status_code == 409 and answer.json()["code"] == "not_set_up"

    def test_running_already(self, rules, monkeypatch):
        monkeypatch.setattr(jobs, "run_for", lambda workspace, names=None: None)
        answer = client_for(rules["hr"]).post(RUN)
        assert answer.status_code == 409 and answer.json()["error"] == task_rules.RUNNING

    def test_a_failure_says_why(self, rules, monkeypatch):
        monkeypatch.setattr(
            jobs, "run_for", lambda workspace, names=None: {"archive closed tasks": "failed: The disk is full."}
        )
        body = client_for(rules["hr"]).post(RUN).json()
        assert body["failed"] == ["Archive closed tasks: The disk is full."]

    def test_the_tasks_page_knows_who_may(self, rules):
        meta = f"{BASE}tasks/meta/"
        assert client_for(rules["hr"]).get(meta).json()["me"]["can_run_rules"] is True
        assert client_for(rules["handler"]).get(meta).json()["me"]["can_run_rules"] is False
