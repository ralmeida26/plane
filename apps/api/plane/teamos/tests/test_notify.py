# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The inbox (notify.py) and what tells it (task_notices.py, task_rules.py, work_tasks.py)."""

import datetime

import pytest

from plane.db.models import Issue, IssueActivity, IssueAssignee, Project, WorkspaceMember
from plane.teamos import hooks, notify, task_notices, task_rules
from plane.teamos.models import ManagerSnapshot, Notification, NotificationPref, Role, TaskSchedule, TaskTypeTransition
from plane.teamos.system import system_user

from .harbour import client_for, user
from .test_task_rules import move

BASE = "/api/teamos/workspaces/harbour/"
INBOX, READ, PREFS = f"{BASE}notifications/", f"{BASE}notifications/read/", f"{BASE}notifications/prefs/"


def inbox_of(someone):
    return [(n.kind, n.title, n.body) for n in Notification.objects.filter(user=someone).order_by("created_at")]


def activity(issue, actor, field, verb="updated", **values):
    return IssueActivity.objects.create(
        issue=issue, project=issue.project, workspace=issue.workspace, actor=actor, verb=verb, field=field, **values
    )


def inbox_reaction(*rows):
    return hooks.react([str(row.id) for row in rows], only=["inbox"])["inbox"]


def mention(user_id):
    return f'<mention-component entity_identifier="{user_id}" entity_name="user_mention"></mention-component>'


@pytest.mark.django_db
class TestInbox:
    def test_told_once_and_read(self, rules):
        ws, hugo, van = rules["ws"], rules["handler"], rules["van"]
        assert notify.tell(
            ws, hugo.id, "assigned", "WRK-1: Inspect the van is assigned to you", "By Lena.", van, dedupe="a"
        )
        assert not notify.tell(ws, hugo.id, "assigned", "again", None, van, dedupe="a")
        body = client_for(hugo).get(INBOX).json()
        assert body["unread"] == 1
        [row] = body["notifications"]
        assert row["kind_label"] == "Assigned to me" and row["task_key"] == "WRK-1"
        assert row["link"] == "/harbour/browse/WRK-1/" and row["channel"] == "in_app" and row["read_at"] is None
        assert client_for(rules["head"]).get(INBOX).json() == {"unread": 0, "notifications": []}

    def test_who_is_not_told(self, rules):
        ws, hugo = rules["ws"], rules["handler"]
        assert not notify.tell(ws, hugo.id, "no_such_kind", "x")
        assert not notify.tell(ws, None, "assigned", "x")
        assert not notify.tell(ws, system_user(ws).id, "assigned", "x")
        assert not notify.tell(ws, user("stranger").id, "assigned", "x")
        WorkspaceMember.objects.filter(workspace=ws, member=rules["newcomer"]).update(is_active=False)
        assert not notify.tell(ws, rules["newcomer"].id, "assigned", "x")
        NotificationPref.objects.create(workspace=ws, user=hugo, muted=["assigned"])
        assert not notify.tell(ws, hugo.id, "assigned", "x")
        assert notify.tell(ws, hugo.id, "overdue", "x")

    def test_mark_read(self, rules):
        ws, hugo = rules["ws"], rules["handler"]
        notify.tell(ws, hugo.id, "assigned", "one")
        notify.tell(ws, hugo.id, "overdue", "two")
        first = Notification.objects.get(title="one")
        client = client_for(hugo)
        assert client_for(rules["head"]).post(READ, {"ids": [str(first.id)]}, format="json").json()["marked"] == 0
        assert client.post(READ, {"ids": [str(first.id)]}, format="json").json() == {"marked": 1, "unread": 1}
        assert client.get(f"{INBOX}?unread=1").json()["notifications"][0]["title"] == "two"
        assert client.post(READ, {"all": True}, format="json").json() == {"marked": 1, "unread": 0}
        bad = client.post(READ, {}, format="json")
        assert bad.status_code == 400 and bad.json()["error"] == 'Send {"ids": [...]} or {"all": true}.'
        assert client.post(READ, {"ids": ["nope"]}, format="json").status_code == 400

    def test_newest_first_with_a_limit(self, rules):
        ws, hugo = rules["ws"], rules["handler"]
        notify.tell(ws, hugo.id, "assigned", "older")
        notify.tell(ws, hugo.id, "manager_changed", "newer", link="teamos/chart/")
        client = client_for(hugo)
        [row] = client.get(f"{INBOX}?limit=1").json()["notifications"]
        assert row["title"] == "newer" and row["link"] == "/harbour/teamos/chart/" and row["task_key"] is None
        bad = client.get(f"{INBOX}?limit=many")
        assert bad.status_code == 400 and bad.json()["error"] == "limit must be a whole number from 1 to 200."

    def test_preferences(self, rules):
        client = client_for(rules["handler"])
        body = client.get(PREFS).json()
        assert body["channel"] == "in_app" and body["muted"] == [] and body["email_note"] == notify.EMAIL_NOTE
        assert [k["key"] for k in body["kinds"]] == list(notify.KINDS) and all(k["on"] for k in body["kinds"])
        body = client.patch(PREFS, {"channel": "email", "muted": ["due_tomorrow"]}, format="json").json()
        assert body["channel"] == "email" and body["muted"] == ["due_tomorrow"]
        assert [k["key"] for k in body["kinds"] if not k["on"]] == ["due_tomorrow"]
        ws = rules["ws"]
        assert not notify.tell(ws, rules["handler"].id, "due_tomorrow", "x")
        assert notify.tell(ws, rules["handler"].id, "assigned", "y")
        assert Notification.objects.get(title="y").channel == "email"
        bad = client.patch(PREFS, {"channel": "pigeon"}, format="json")
        assert bad.status_code == 400 and bad.json()["error"] == "channel must be in_app, email or both."
        assert client.patch(PREFS, {"muted": ["nope"]}, format="json").status_code == 400


@pytest.mark.django_db
class TestPeoplesChanges:
    def test_assigned_by_someone_else(self, rules):
        van, lena, hugo = rules["van"], rules["head"], rules["handler"]
        assert inbox_reaction(activity(van, lena, "assignees", new_identifier=hugo.id)) == 1
        assert inbox_of(hugo) == [("assigned", "WRK-1: Inspect the van is assigned to you", "By Lena.")]
        assert inbox_reaction(activity(van, hugo, "assignees", new_identifier=hugo.id)) == 0

    def test_reassigned_both_halves(self, rules):
        van, lena, hugo, harper = rules["van"], rules["head"], rules["handler"], rules["hr"]
        rows = (
            activity(van, lena, "assignees", old_identifier=hugo.id),
            activity(van, lena, "assignees", new_identifier=harper.id),
        )
        assert inbox_reaction(*rows) == 2
        assert inbox_of(harper) == [
            ("reassigned", "WRK-1: Inspect the van was reassigned to you", "By Lena, from Hugo.")
        ]
        assert inbox_of(hugo) == [
            ("reassigned", "WRK-1: Inspect the van is no longer yours", "Lena gave it to Harper.")
        ]
        alone = activity(rules["own"], lena, "assignees", old_identifier=harper.id)
        assert inbox_reaction(alone) == 1
        assert inbox_of(harper)[-1][2] == "Lena put it back in the department queue."

    def test_done_tells_whoever_made_it(self, rules):
        van = move(rules["van"], rules["project"], "completed")
        assert van.created_by == rules["head"]
        assert inbox_reaction(activity(van, rules["handler"], "state")) == 1
        assert inbox_of(rules["head"]) == [("done", "WRK-1 is done: Inspect the van", "Closed by Hugo.")]
        own = move(rules["own"], rules["project"], "completed")
        assert inbox_reaction(activity(own, rules["hr"], "state")) == 0

    def test_mentioned_in_a_comment(self, rules):
        van, lena, hugo, harper = rules["van"], rules["head"], rules["handler"], rules["hr"]
        new = activity(van, lena, "comment", verb="created", new_value=f"<p>Look {mention(hugo.id)}</p>")
        assert inbox_reaction(new) == 1
        assert inbox_of(hugo) == [("mentioned", "Lena mentioned you on WRK-1: Inspect the van", None)]
        edited = activity(
            van,
            lena,
            "comment",
            old_value=f"<p>{mention(hugo.id)}</p>",
            new_value=f"<p>{mention(hugo.id)} {mention(harper.id)} {mention(lena.id)}</p>",
        )
        assert inbox_reaction(edited) == 1
        assert [kind for kind, _, _ in inbox_of(harper)] == ["mentioned"] and inbox_of(lena) == []

    def test_only_the_tasks_project(self, rules):
        other = Project.objects.create(name="Other", identifier="OTH", workspace=rules["ws"], created_by=rules["admin"])
        issue = Issue.objects.create(name="Elsewhere", project=other, workspace=rules["ws"], priority="none")
        row = activity(issue, rules["head"], "assignees", new_identifier=rules["handler"].id)
        assert inbox_reaction(row) is None
        assert inbox_of(rules["handler"]) == []


@pytest.mark.django_db
class TestWhatTheRulesDo:
    def test_the_owner_of_a_task_that_follows(self, rules):
        TaskTypeTransition.objects.create(
            workspace=rules["ws"], from_type=rules["inspection_type"], to_type=rules["report_type"]
        )
        van = move(rules["van"], rules["project"], "completed")
        hooks.react([str(activity(van, rules["handler"], "state").id)], only=["status"])
        assert inbox_of(rules["hr"]) == [
            ("assigned", "WRK-4: Report is assigned to you", "It follows WRK-1: Inspect the van.")
        ]

    def test_who_one_owner_dropped(self, rules):
        van = rules["van"]
        IssueAssignee.objects.create(issue=van, project=rules["project"], workspace=rules["ws"], assignee=rules["head"])
        hooks.react([str(activity(van, rules["hr"], "assignees").id)], only=["owner"])
        assert inbox_of(rules["handler"]) == [
            (
                "reassigned",
                "WRK-1: Inspect the van is no longer yours",
                "A task has one owner: it stays with Lena, assigned after you.",
            )
        ]

    def test_whoever_a_task_is_escalated_to(self, rules):
        deadline = rules["today"] - datetime.timedelta(days=7)
        Issue.objects.filter(id=rules["van"].id).update(target_date=deadline)
        assert task_rules.escalate(rules["ws"], rules["today"]) == 1
        assert inbox_of(rules["head"]) == [
            (
                "escalated",
                "WRK-1: Inspect the van is escalated to you",
                f"5 working days past the deadline of {deadline.isoformat()}. Owner: Hugo.",
            )
        ]

    def test_the_owner_of_a_scheduled_task(self, rules):
        TaskSchedule.objects.create(
            workspace=rules["ws"], task_type=rules["report_type"], frequency="daily", starts_on=rules["today"]
        )
        assert task_rules.make_scheduled_tasks(rules["ws"], rules["today"]) == 1
        date = rules["today"].isoformat()
        assert inbox_of(rules["hr"]) == [
            ("assigned", f"WRK-4: Report: {date} is assigned to you", f"Made by its schedule for {date}.")
        ]

    def test_the_lead_of_a_queue(self, rules):
        answer = client_for(rules["hr"]).post(
            f"{BASE}tasks/", {"name": "Check the invoice", "department_id": str(rules["claims"].id)}, format="json"
        )
        assert answer.status_code == 201, answer.json()
        assert inbox_of(rules["head"]) == [
            ("queue", "WRK-4 is waiting in the Claims queue: Check the invoice", "Made by Hr, no owner yet.")
        ]
        # Lena's own "Call the garage" (the fixture) told nobody.
        assert Notification.objects.filter(kind="queue").count() == 1


@pytest.mark.django_db
class TestJobs:
    def test_due_tomorrow_and_overdue_once(self, rules):
        today = rules["today"]
        Issue.objects.filter(id=rules["van"].id).update(target_date=today + datetime.timedelta(days=1))
        Issue.objects.filter(id__in=[rules["queued"].id, rules["own"].id]).update(
            target_date=today - datetime.timedelta(days=1)
        )
        assert task_notices.due_notices(rules["ws"], today) == 3
        assert inbox_of(rules["handler"]) == [("due_tomorrow", "WRK-1 is due tomorrow: Inspect the van", None)]
        was = (today - datetime.timedelta(days=1)).isoformat()
        assert inbox_of(rules["head"]) == [
            (
                "overdue",
                "WRK-2 is overdue: Call the garage",
                f"The deadline was {was}. Owner: nobody (the department queue).",
            )
        ]
        assert inbox_of(rules["hr"]) == [("overdue", "WRK-3 is overdue: Welcome pack", f"The deadline was {was}.")]
        assert task_notices.due_notices(rules["ws"], today) == 0

    def test_a_new_manager(self, rules):
        ws, today = rules["ws"], rules["today"]
        assert task_notices.manager_changes(ws, today) == 0
        assert ManagerSnapshot.objects.filter(workspace=ws).count() == 3
        Role.objects.filter(id=rules["handler_role"].id).update(reports_to_role=rules["officer"])
        assert task_notices.manager_changes(ws, today) == 1
        [row] = Notification.objects.filter(user=rules["handler"])
        assert (row.kind, row.title, row.body) == (
            "manager_changed",
            "Your manager is now Harper",
            "HR Officer, by the org chart.",
        )
        assert notify.as_dict(ws, row)["link"] == "/harbour/teamos/chart/"
        assert task_notices.manager_changes(ws, today) == 0

    def test_run_the_rules_now_counts_them(self, rules):
        Issue.objects.filter(id=rules["van"].id).update(target_date=rules["today"] + datetime.timedelta(days=1))
        body = client_for(rules["hr"]).post(f"{BASE}rules/run/").json()
        assert body["ran"]["send due and overdue notices"] == 1
        assert body["summary"] == "1 due or overdue notice sent."


def test_mention_ids():
    one, two = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    html = (
        f'<p><mention-component entity_name="user_mention" entity_identifier="{one}"></mention-component>'
        f'<mention-component entity_identifier="{two}" entity_name="issue_mention"></mention-component>'
        f'<mention-component entity_identifier="{one}" entity_name="user_mention"></mention-component></p>'
    )
    assert [str(u) for u in task_notices.mention_ids(html)] == [one]
    assert task_notices.mention_ids(None) == []
