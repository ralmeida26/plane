# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What the Tasks page reads and changes (task_board.py)."""

import datetime

import pytest
from django.utils import timezone

from plane.db.models import Issue, IssueAssignee, IssueComment, State
from plane.teamos.models import Setting, Task
from plane.teamos.permissions import workspace_today
from plane.teamos.task_board import comment_text, html_text

from .harbour import client_for

BASE = "/api/teamos/workspaces/harbour/"
TASKS, META = f"{BASE}tasks/", f"{BASE}tasks/meta/"


def made(answer):
    assert answer.status_code == 201, answer.json()
    return answer.json()["task"]


def ok(answer):
    assert answer.status_code == 200, answer.json()
    return answer.json()


def owner_of(task_id):
    row = IssueAssignee.objects.filter(issue_id=task_id, deleted_at__isnull=True).first()
    return row.assignee if row else None


@pytest.fixture
def board(tasks):
    """Lena gives Hugo an inspection; a Claims task waits in the queue; Harper makes a People task for herself."""
    lena, harper = client_for(tasks["head"]), client_for(tasks["hr"])
    inspection = made(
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
    return {**tasks, "van": inspection, "queued": queued, "own": own}


def names(answer):
    return [t["name"] for t in answer["tasks"]]


@pytest.mark.django_db
class TestMeta:
    def test_what_the_page_needs(self, board):
        meta = ok(client_for(board["handler"]).get(META))
        assert meta["ready"] is True and meta["project"]["name"] == "Work"
        assert [s["name"] for s in meta["states"]] == ["Backlog", "To do", "Doing", "Done", "Dropped"]
        assert [t["name"] for t in meta["types"]] == ["Inspection", "Report"]
        assert [f["label"] for f in meta["types"][0]["fields"]] == ["Outcome", "Notes"]
        people = {p["name"]: p for p in meta["people"]}
        assert set(people) == {"Lena", "Hugo", "Harper"}
        assert people["Hugo"]["open_tasks"] == 1 and people["Hugo"]["in_project"] is True
        assert people["Hugo"]["role_name"] == "Handler"
        claims = next(d for d in meta["departments"] if d["name"] == "Claims")
        assert claims["lead_user_id"] == str(board["head"].id)
        me = meta["me"]
        assert me["department_id"] == str(board["claims"].id)
        assert me["can_create"] is True and me["can_assign"] is False and me["is_admin"] is False

    def test_before_a_tasks_project_it_says_so(self, company):
        meta = ok(client_for(company["handler"]).get(META))
        assert meta["ready"] is False and meta["project"] is None and meta["states"] == []
        answer = client_for(company["handler"]).get(TASKS)
        assert answer.status_code == 409 and answer.json()["code"] == "not_set_up"


@pytest.mark.django_db
class TestTheLists:
    def test_each_view_as_far_as_the_role_sees(self, board):
        hugo, lena, harper = (client_for(board[n]) for n in ("handler", "head", "hr"))
        assert names(ok(hugo.get(TASKS))) == ["Inspect the van"]  # mine, the default
        assert names(ok(hugo.get(TASKS, {"view": "all"}))) == ["Inspect the van", "Call the garage"]
        assert names(ok(lena.get(TASKS, {"view": "created"}))) == ["Inspect the van", "Call the garage"]
        assert names(ok(lena.get(TASKS, {"view": "waiting"}))) == ["Inspect the van", "Call the garage"]
        assert names(ok(lena.get(TASKS, {"view": "all"}))) == ["Inspect the van", "Call the garage", "Welcome pack"]
        assert names(ok(harper.get(TASKS, {"view": "all"}))) == ["Welcome pack"]

    def test_the_team_view_is_a_department_queue_with_its_people(self, board):
        team = ok(client_for(board["handler"]).get(TASKS, {"view": "team"}))
        assert team["department"]["name"] == "Claims" and team["can_run_queue"] is False
        assert [(m["name"], m["open_tasks"]) for m in team["members"]] == [("Hugo", 1), ("Lena", 0)]
        queued = next(t for t in team["tasks"] if t["name"] == "Call the garage")
        assert queued["owner_user_id"] is None and queued["can_take"] is True and queued["can_edit"] is False
        lead = ok(client_for(board["head"]).get(TASKS, {"view": "team", "department": str(board["people_dept"].id)}))
        assert lead["can_run_queue"] is True and names(lead) == ["Welcome pack"]
        outside = client_for(board["newcomer"]).get(TASKS, {"view": "team"})
        assert outside.status_code == 400
        assert outside.json()["error"] == (
            "You are not in the org chart, so you have no department queue: choose a department."
        )

    def test_the_filters(self, board):
        lena = client_for(board["head"])
        everything = {"view": "all"}
        assert names(ok(lena.get(TASKS, {**everything, "owner": "none"}))) == ["Call the garage"]
        assert names(ok(lena.get(TASKS, {**everything, "owner": str(board["hr"].id)}))) == ["Welcome pack"]
        assert names(ok(lena.get(TASKS, {**everything, "type": board["inspection"]["id"]}))) == ["Inspect the van"]
        assert names(ok(lena.get(TASKS, {**everything, "q": board["queued"]["key"].lower()}))) == ["Call the garage"]
        assert names(ok(lena.get(TASKS, {**everything, "q": "van"}))) == ["Inspect the van"]
        assert names(ok(lena.get(TASKS, {**everything, "status": "backlog"}))) == ["Call the garage"]
        assert ok(lena.get(TASKS, {**everything, "status": "completed"}))["tasks"] == []
        Issue.objects.filter(id=board["van"]["id"]).update(target_date=datetime.date(2020, 1, 1))
        overdue = ok(lena.get(TASKS, {**everything, "overdue": "1"}))
        assert names(overdue) == ["Inspect the van"] and overdue["tasks"][0]["overdue"] is True
        dated = ok(lena.get(TASKS, {**everything, "due_from": "2019-12-01", "due_to": "2020-01-31"}))
        assert names(dated) == ["Inspect the van"]
        for query, error in (
            ({"view": "everything"}, "The view is one of: mine, team, created, waiting, all."),
            (
                {"status": "blocked"},
                "The status is open, or some of: backlog, unstarted, started, completed, cancelled.",
            ),
            ({"due_from": "soon"}, "That date: give a date as YYYY-MM-DD."),
        ):
            answer = lena.get(TASKS, query)
            assert answer.status_code == 400 and answer.json()["error"] == error

    def test_records_and_the_archive_are_shown_on_request(self, board):
        Task.objects.filter(issue_id=board["queued"]["id"]).update(is_parent=True)
        Issue.objects.filter(id=board["own"]["id"]).update(archived_at=timezone.now())
        lena = client_for(board["head"])
        assert names(ok(lena.get(TASKS, {"view": "all"}))) == ["Inspect the van"]
        assert names(ok(lena.get(TASKS, {"view": "all", "parents": "only"}))) == ["Call the garage"]
        assert names(ok(lena.get(TASKS, {"view": "all", "parents": "1"}))) == ["Inspect the van", "Call the garage"]
        archive = ok(lena.get(TASKS, {"view": "all", "archived": "1"}))
        assert names(archive) == ["Welcome pack"] and archive["tasks"][0]["archived"] is True


@pytest.mark.django_db
class TestOneTask:
    def test_its_values_comments_and_page_in_plane(self, board):
        task_id = board["van"]["id"]
        IssueComment.objects.create(
            issue_id=task_id,
            project=board["project"],
            workspace=board["ws"],
            actor=board["head"],
            comment_html=(
                f'<p>Ask <mention-component entity_identifier="{board["handler"].id}" entity_name="user_mention">'
                "</mention-component> &amp; call</p>"
            ),
        )
        answer = ok(client_for(board["handler"]).get(f"{TASKS}{task_id}/"))
        task = answer["task"]
        assert task["key"] == board["van"]["key"] and task["type"]["name"] == "Inspection"
        assert [v["label"] for v in task["values"]] == []  # none given
        assert answer["comments"][0]["text"] == "Ask @Handler & call"
        assert answer["comments"][0]["actor_name"] == "Head"
        assert answer["plane_url"] == f"/harbour/browse/{task['key']}/"
        assert answer["can_edit"] is True and answer["can_take"] is False and answer["can_run_queue"] is False

    def test_a_record_lists_its_tasks(self, board):
        template = (
            client_for(board["hr"])
            .post(
                f"{BASE}intake-templates/",
                {
                    "name": "New claim",
                    "title_pattern": "Claim {reference}",
                    "fields": [{"label": "Reference"}],
                    "first_type_ids": [board["inspection"]["id"]],
                },
                format="json",
            )
            .json()
        )
        intake = (
            client_for(board["head"])
            .post(f"{BASE}intake-templates/{template['id']}/submit/", {"values": {"reference": "R-9"}}, format="json")
            .json()
        )
        record = ok(client_for(board["head"]).get(f"{TASKS}{intake['parent']['id']}/"))
        assert [t["name"] for t in record["tasks"]] == ["Inspection: Claim R-9"]
        child = ok(client_for(board["head"]).get(f"{TASKS}{intake['tasks'][0]['id']}/"))
        assert child["parent"]["key"] == intake["parent"]["key"] and child["parent"]["can_open"] is True

    def test_what_the_role_does_not_see_is_refused(self, board):
        answer = client_for(board["hr"]).get(f"{TASKS}{board['van']['id']}/")
        assert (
            answer.status_code == 403 and answer.json()["error"] == "This task is outside what your role lets you see."
        )
        other = client_for(board["hr"]).get(f"{TASKS}{board['ws'].id}/")
        assert other.status_code == 404
        assert (
            other.json()["error"]
            == "There is no such task in the Tasks project: it may have been deleted. Reload the page."
        )


@pytest.mark.django_db
class TestChanges:
    def url(self, board, name):
        return f"{TASKS}{board[name]['id']}/"

    def test_the_owner_changes_name_priority_and_state(self, board):
        hugo = client_for(board["handler"])
        doing = State.objects.get(project=board["project"], group="started")
        answer = ok(
            hugo.patch(
                self.url(board, "van"),
                {
                    "name": "Inspect the blue van",
                    "priority": "low",
                    "description": "Gate 2\nAfter 10",
                    "state_id": str(doing.id),
                },
                format="json",
            )
        )
        task = answer["task"]
        assert task["name"] == "Inspect the blue van" and task["priority"] == "low"
        assert task["state"]["name"] == "Doing"
        assert task["start_date"] == workspace_today(board["ws"]).isoformat()  # work started today
        assert answer["description"] == "Gate 2\nAfter 10"
        assert Issue.objects.get(id=task["id"]).description_html == "<p>Gate 2</p><p>After 10</p>"

    def test_moving_a_deadline_needs_a_reason_which_is_a_comment(self, board):
        hugo, url = client_for(board["handler"]), self.url(board, "van")
        old = board["van"]["deadline"]
        asked = hugo.patch(url, {"deadline": "2030-01-31"}, format="json")
        assert asked.status_code == 400 and asked.json()["needs_reason"] is True
        assert asked.json()["error"] == "Give a reason for moving the deadline."
        answer = ok(hugo.patch(url, {"deadline": "2030-01-31", "deadline_reason": "Parts late"}, format="json"))
        assert answer["task"]["deadline"] == "2030-01-31"
        assert answer["comments"][-1]["text"] == f"Deadline moved from {old} to 2030-01-31. Reason: Parts late"
        late = hugo.patch(url, {"start_date": "2030-02-01"}, format="json")
        assert late.status_code == 400 and late.json()["error"] == "The start date is after the deadline."

    def test_a_lead_hands_a_task_over_and_the_limit_asks_first(self, board):
        Setting.objects.create(workspace=board["ws"], key="open_task_limit", value=1)
        lena, url = client_for(board["head"]), self.url(board, "queued")
        body = {"owner_user_id": str(board["handler"].id), "handover_note": "Ask for Sam"}
        asked = lena.patch(url, body, format="json")
        assert asked.status_code == 409 and asked.json()["needs_confirm"] is True
        assert asked.json()["error"] == "Hugo already has 1 open task (the limit is 1). Assign anyway?"
        answer = ok(lena.patch(url, {**body, "confirm": True}, format="json"))
        assert answer["task"]["owner"]["user_id"] == str(board["handler"].id)
        assert answer["task"]["state"]["group"] == "unstarted"  # out of the backlog
        assert answer["comments"][-1]["text"] == "Handover note: Ask for Sam"

    def test_back_to_the_queue_and_to_another_department(self, board):
        hugo, url = client_for(board["handler"]), self.url(board, "van")
        answer = ok(hugo.patch(url, {"owner_user_id": None}, format="json"))
        assert answer["task"]["owner"] is None and answer["task"]["state"]["group"] == "backlog"
        lena = client_for(board["head"])
        moved = ok(lena.patch(url, {"department_id": str(board["people_dept"].id)}, format="json"))
        assert moved["task"]["department"]["name"] == "People"
        owned = lena.patch(self.url(board, "own"), {"department_id": str(board["claims"].id)}, format="json")
        assert owned.status_code == 400
        assert owned.json()["error"].startswith("A task follows its owner's department")

    def test_who_may_change_what(self, board):
        hugo = client_for(board["handler"])
        handing = hugo.patch(self.url(board, "van"), {"owner_user_id": str(board["head"].id)}, format="json")
        assert handing.status_code == 403
        assert handing.json()["error"] == (
            "Your role may not reassign tasks: leave the owner empty, and the task waits in the department's queue."
        )
        harper = client_for(board["hr"])
        refused = harper.patch(self.url(board, "van"), {"name": "X"}, format="json")
        assert refused.status_code == 403
        harper_owned = harper.patch(self.url(board, "own"), {"owner_user_id": str(board["handler"].id)}, format="json")
        assert harper_owned.status_code == 403
        assert harper_owned.json()["error"].startswith("Your role may not assign to Claims")
        Task.objects.filter(issue_id=board["queued"]["id"]).update(is_parent=True)
        record = client_for(board["head"]).patch(
            self.url(board, "queued"), {"owner_user_id": str(board["handler"].id)}, format="json"
        )
        assert record.status_code == 400 and record.json()["error"] == "A record has no owner: its tasks have."
        wrong = hugo.patch(self.url(board, "van"), {"state_id": str(board["ws"].id)}, format="json")
        assert wrong.status_code == 400
        assert (
            wrong.json()["error"]
            == "The state chosen is not one of the Tasks project's: reload the page and choose again."
        )
        Issue.objects.filter(id=board["van"]["id"]).update(archived_at=timezone.now())
        archived = hugo.patch(self.url(board, "van"), {"name": "X"}, format="json")
        assert archived.status_code == 409 and archived.json()["error"] == "This task is archived: restore it first."


@pytest.mark.django_db
class TestTakeReleaseCommentRestore:
    def test_take_from_the_own_queue(self, board):
        url = f"{TASKS}{board['queued']['id']}/take/"
        unseen = client_for(board["hr"]).post(url)
        assert (
            unseen.status_code == 403 and unseen.json()["error"] == "This task is outside what your role lets you see."
        )
        board["officer"].visibility_scope = "all"
        board["officer"].save()
        refused = client_for(board["hr"]).post(url)
        assert (
            refused.status_code == 403 and refused.json()["error"] == "You take tasks from your own department's queue."
        )
        answer = ok(client_for(board["handler"]).post(url))
        assert answer["task"]["owner"]["user_id"] == str(board["handler"].id)
        assert answer["task"]["state"]["group"] == "unstarted"
        again = client_for(board["head"]).post(url)
        assert again.status_code == 409 and again.json()["error"] == "Handler already owns this task: reload the page."

    def test_taking_stops_at_the_limit(self, board):
        Setting.objects.create(workspace=board["ws"], key="open_task_limit", value=1)
        answer = client_for(board["handler"]).post(f"{TASKS}{board['queued']['id']}/take/")
        assert answer.status_code == 409 and answer.json()["over_limit"] is True
        assert answer.json()["error"] == "You already have 1 open task: the limit for taking more is 1."

    def test_a_moved_task_is_released_to_the_new_department(self, board):
        task_id = board["van"]["id"]
        url = f"{TASKS}{task_id}/release/"
        assert client_for(board["head"]).post(url).json()["error"] == "This task is not waiting to be released."
        hugo_role = board["handler_role"]
        hugo_role.department = board["people_dept"]
        hugo_role.save()
        Task.objects.filter(issue_id=task_id).update(moved_at=timezone.now(), moved_to_department=board["people_dept"])
        refused = client_for(board["handler"]).post(url)
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only whoever runs the old department's queue releases this task."
        answer = ok(client_for(board["head"]).post(url))
        assert answer["task"]["department"]["name"] == "People" and answer["task"]["moved"] is False
        assert (
            answer["comments"][-1]["text"] == "Released to People: the task follows its owner to their new department."
        )

    def test_a_comment_as_plain_text(self, board):
        url = f"{TASKS}{board['van']['id']}/comments/"
        answer = client_for(board["head"]).post(url, {"text": "Done <b>soon</b>\nThanks"}, format="json")
        assert answer.status_code == 201, answer.json()
        assert answer.json()["comments"][-1]["text"] == "Done <b>soon</b>\nThanks"
        stored = IssueComment.objects.get(issue_id=board["van"]["id"])
        assert (
            stored.comment_html == "<p>Done &lt;b&gt;soon&lt;/b&gt;</p><p>Thanks</p>" and stored.actor == board["head"]
        )
        empty = client_for(board["head"]).post(url, {"text": " "}, format="json")
        assert empty.status_code == 400 and empty.json()["error"] == "The comment: type it."
        unseen = client_for(board["hr"]).post(url, {"text": "Hi"}, format="json")
        assert unseen.status_code == 403

    def test_restore_from_the_archive(self, board):
        url = f"{TASKS}{board['van']['id']}/restore/"
        assert client_for(board["handler"]).post(url).json()["error"] == "This task is not archived."
        Issue.objects.filter(id=board["van"]["id"]).update(archived_at=timezone.now())
        answer = ok(client_for(board["handler"]).post(url))
        assert answer["task"]["archived"] is False
        assert Issue.objects.get(id=board["van"]["id"]).archived_at is None
        assert owner_of(board["van"]["id"]) == board["handler"]


def test_html_and_comments_as_text():
    assert html_text("<p>One &amp; two</p><p>Three<br>four</p>") == "One & two\nThree\nfour"
    assert html_text(None) == ""
    gone = "0b7f3c1e-2a4d-4e5f-8a9b-1c2d3e4f5a6b"
    assert comment_text(f'<p><mention-component entity_identifier="{gone}"></mention-component> hi</p>', {}) == (
        "@someone hi"
    )
