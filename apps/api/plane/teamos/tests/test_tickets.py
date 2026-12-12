# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Ticket search, saved filters and bulk reassign (tickets.py, task_scope.py)."""

import pytest

from plane.db.models import Issue, IssueAssignee, IssueComment, State
from plane.teamos.models import Audit, SavedFilter, Setting, Task

from .harbour import client_for

BASE = "/api/teamos/workspaces/harbour/"
TASKS, SEARCH, FILTERS, MOVE = f"{BASE}tasks/", f"{BASE}search/", f"{BASE}filters/", f"{BASE}tasks/bulk-reassign/"


def made(answer):
    assert answer.status_code == 201, answer.json()
    return answer.json()["task"]


def owner_of(task_id):
    row = IssueAssignee.objects.filter(issue_id=task_id, deleted_at__isnull=True).first()
    return row.assignee if row else None


@pytest.fixture
def tickets(tasks):
    """Lena (the head, who runs every queue) gives Hugo two Claims tasks; Harper makes a People one for herself."""
    lena, harper = client_for(tasks["head"]), client_for(tasks["hr"])
    hugo_id = str(tasks["handler"].id)
    first = made(lena.post(TASKS, {"name": "Call the garage", "owner_user_id": hugo_id}, format="json"))
    second = made(
        lena.post(
            TASKS,
            {"name": "Check the invoice", "owner_user_id": hugo_id, "type_id": tasks["inspection"]["id"]},
            format="json",
        )
    )
    own = made(harper.post(TASKS, {"name": "Welcome pack", "owner_user_id": str(tasks["hr"].id)}, format="json"))
    return {"first": first, "second": second, "own": own, **tasks}


@pytest.mark.django_db
class TestSearch:
    def test_by_number_or_words_as_far_as_the_role_sees(self, tickets):
        hugo, harper, lena = (client_for(tickets[name]) for name in ("handler", "hr", "head"))
        key = tickets["first"]["key"]
        assert [t["key"] for t in hugo.get(SEARCH, {"q": key}).json()["tasks"]][0] == key
        assert [t["key"] for t in hugo.get(SEARCH, {"q": key.lower()}).json()["tasks"]][0] == key
        assert [t["name"] for t in hugo.get(SEARCH, {"q": "  garage "}).json()["tasks"]] == ["Call the garage"]
        # Hugo sees only his own; Harper sees People's and not Claims'; Lena sees every one.
        assert hugo.get(SEARCH, {"q": "welcome"}).json()["tasks"] == []
        assert [t["name"] for t in harper.get(SEARCH, {"q": "welcome"}).json()["tasks"]] == ["Welcome pack"]
        assert harper.get(SEARCH, {"q": "garage"}).json()["tasks"] == []
        assert len(lena.get(SEARCH, {"q": "c"}).json()["tasks"]) == 0  # under two characters
        found = lena.get(SEARCH, {"q": "ck"}).json()["tasks"]
        assert {t["name"] for t in found} == {"Check the invoice", "Welcome pack"}
        assert {"owner_name", "department_name", "state", "deadline"} <= set(found[0])

    def test_the_org_chart_is_searched_for_everyone(self, tickets):
        answer = client_for(tickets["newcomer"]).get(SEARCH, {"q": "claims"}).json()
        assert [d["name"] for d in answer["departments"]] == ["Claims"]
        assert [r["name"] for r in answer["roles"]] == ["Head of Claims"]
        assert answer["roles"][0]["holders"] == ["Lena"]
        assert [p["name"] for p in answer["people"]] == ["Lena"]
        assert answer["tasks"] == []  # the newcomer is not in the chart and made none
        assert [
            p["role_name"] for p in client_for(tickets["newcomer"]).get(SEARCH, {"q": "HUGO"}).json()["people"]
        ] == ["Handler"]

    def test_without_a_tasks_project_it_still_finds_people(self, company):
        answer = client_for(company["handler"]).get(SEARCH, {"q": "harper"}).json()
        assert answer["tasks"] == [] and [p["name"] for p in answer["people"]] == ["Harper"]


@pytest.mark.django_db
class TestSavedFilters:
    def test_add_list_change_and_delete_my_own(self, company):
        hugo = client_for(company["handler"])
        late = hugo.post(FILTERS, {"name": "Late", "filter": {"overdue": "1", "q": ""}}, format="json")
        assert late.status_code == 201, late.json()
        assert late.json()["filter"]["filter"] == {"overdue": "1"}
        pinned = hugo.post(
            FILTERS, {"name": "mine", "filter": {"view": "mine", "due_from": 3}, "pinned": True}, format="json"
        )
        assert pinned.json()["filter"]["filter"] == {"view": "mine", "due_from": "3"}
        assert [f["name"] for f in hugo.get(FILTERS).json()["filters"]] == ["mine", "Late"]  # pinned first
        changed = hugo.patch(
            f"{FILTERS}{late.json()['filter']['id']}/", {"name": "Overdue", "pinned": True}, format="json"
        )
        assert changed.status_code == 200 and changed.json()["filter"]["pinned"] is True
        assert [f["name"] for f in hugo.get(FILTERS).json()["filters"]] == ["mine", "Overdue"]
        gone = hugo.delete(f"{FILTERS}{late.json()['filter']['id']}/")
        assert gone.status_code == 200 and [f["name"] for f in hugo.get(FILTERS).json()["filters"]] == ["mine"]

    def test_another_persons_filters_are_not_mine(self, company):
        row = SavedFilter.objects.create(workspace=company["ws"], user=company["head"], name="Lena's", filter={})
        hugo = client_for(company["handler"])
        assert hugo.get(FILTERS).json()["filters"] == []
        for answer in (
            hugo.patch(f"{FILTERS}{row.id}/", {"name": "x"}, format="json"),
            hugo.delete(f"{FILTERS}{row.id}/"),
        ):
            assert answer.status_code == 404
            assert answer.json()["error"] == "You have no such saved filter: it may have been deleted. Reload the page."
        # The same name is free for someone else.
        assert hugo.post(FILTERS, {"name": "LENA'S"}, format="json").status_code == 201

    def test_what_is_refused(self, company):
        hugo = client_for(company["handler"])
        hugo.post(FILTERS, {"name": "Late"}, format="json")
        cases = [
            ({"name": "late"}, 409, 'You already have a saved filter called "late".'),
            ({"name": " "}, 400, "The filter's name: type it."),
            ({"name": "x" * 81}, 400, "The filter's name is longer than 80 characters."),
            ({"name": "A", "filter": "overdue"}, 400, "filter must be an object of the Tasks page's filter settings."),
            ({"name": "A", "filter": {"colour": "red"}}, 400, "There is no filter setting colour."),
            ({"name": "A", "filter": {"overdue": True}}, 400, "The filter setting overdue must be a short text."),
            ({"name": "A", "filter": {"q": "x" * 201}}, 400, "The filter setting q must be a short text."),
            ({"name": "A", "pinned": "yes"}, 400, "pinned must be true or false."),
        ]
        for body, code, error in cases:
            answer = hugo.post(FILTERS, body, format="json")
            assert answer.status_code == code, (body, answer.json())
            assert answer.json()["error"].startswith(error), answer.json()["error"]
        SavedFilter.objects.bulk_create(
            SavedFilter(workspace=company["ws"], user=company["handler"], name=f"F{n}", filter={}) for n in range(49)
        )
        full = hugo.post(FILTERS, {"name": "One more"}, format="json")
        assert full.status_code == 400 and full.json()["error"] == "You have 50 saved filters: delete one first."


@pytest.mark.django_db
class TestBulkReassign:
    def test_a_lead_moves_every_open_ticket_to_a_new_owner_with_a_note(self, tickets):
        done = State.objects.get(project=tickets["project"], group="completed")
        closed = made(
            client_for(tickets["head"]).post(
                TASKS, {"name": "Old one", "owner_user_id": str(tickets["handler"].id)}, format="json"
            )
        )
        Issue.objects.filter(id=closed["id"]).update(state=done)
        lena = client_for(tickets["head"])
        body = {"from_user_id": str(tickets["handler"].id), "to_user_id": str(tickets["head"].id)}
        preview = lena.post(MOVE, {**body, "dry_run": True}, format="json").json()
        assert preview["moved"] == 0 and [t["name"] for t in preview["tasks"]] == [
            "Check the invoice",
            "Call the garage",
        ]
        assert owner_of(tickets["first"]["id"]) == tickets["handler"]
        answer = lena.post(MOVE, {**body, "handover_note": "Hugo is on leave <2 weeks>"}, format="json")
        assert answer.status_code == 200, answer.json()
        result = answer.json()
        assert result["moved"] == 2 and result["skipped"] == []
        assert result["from_name"] == "Handler" and result["to_name"] == "Lena"
        for task in (tickets["first"], tickets["second"]):
            assert owner_of(task["id"]) == tickets["head"]
            note = IssueComment.objects.get(issue_id=task["id"])
            assert note.comment_html == "<p><strong>Handover note:</strong> Hugo is on leave &lt;2 weeks&gt;</p>"
            assert note.actor == tickets["head"]
        assert owner_of(closed["id"]) == tickets["handler"]  # done, so not moved
        audit = Audit.objects.get(area="tickets", action="bulk_reassigned")
        assert audit.summary == "Moved 2 open tickets of Handler to Lena. Note: Hugo is on leave <2 weeks>"
        assert audit.after == {"tickets": [tickets["second"]["key"], tickets["first"]["key"]], "to": "Lena"}

    def test_back_to_the_queue_and_the_department_follows_the_new_owner(self, tickets):
        lena = client_for(tickets["head"])
        hugo_id, first = str(tickets["handler"].id), tickets["first"]
        queued = lena.post(
            MOVE, {"from_user_id": hugo_id, "to_user_id": None, "task_ids": [first["id"]]}, format="json"
        )
        assert queued.json()["moved"] == 1 and queued.json()["to_name"] is None
        issue = Issue.objects.get(id=first["id"])
        assert owner_of(first["id"]) is None and issue.state.group == "backlog"
        assert owner_of(tickets["second"]["id"]) == tickets["handler"]  # not chosen
        assert (
            Audit.objects.get(action="bulk_reassigned").summary
            == "Moved 1 open ticket of Handler to their department queues"
        )
        moved = lena.post(MOVE, {"from_user_id": hugo_id, "to_user_id": str(tickets["hr"].id)}, format="json").json()
        assert moved["moved"] == 1
        task = Task.objects.get(issue_id=tickets["second"]["id"])
        assert task.department == tickets["people_dept"]

    def test_only_the_queues_the_caller_runs_move(self, tickets):
        hugo_id = str(tickets["handler"].id)
        harper = client_for(tickets["hr"])
        skipped = harper.post(
            MOVE, {"from_user_id": hugo_id, "to_user_id": str(tickets["hr"].id)}, format="json"
        ).json()
        assert skipped["moved"] == 0
        assert [s["reason"] for s in skipped["skipped"]] == ["You do not run this ticket's department queue."] * 2
        assert owner_of(tickets["first"]["id"]) == tickets["handler"]
        refused = harper.post(MOVE, {"from_user_id": hugo_id, "to_user_id": str(tickets["head"].id)}, format="json")
        assert refused.status_code == 403 and refused.json()["error"] == "Your role may not assign to Claims."
        nothing = client_for(tickets["handler"]).post(MOVE, {"from_user_id": hugo_id}, format="json").json()
        assert nothing["moved"] == 0 and len(nothing["skipped"]) == 2

    def test_the_open_task_limit_asks_first(self, tickets):
        Setting.objects.create(workspace=tickets["ws"], key="open_task_limit", value=2)
        lena = client_for(tickets["head"])
        body = {"from_user_id": str(tickets["handler"].id), "to_user_id": str(tickets["hr"].id)}
        asked = lena.post(MOVE, body, format="json")
        assert asked.status_code == 409
        assert asked.json()["error"] == "Harper would have 3 open tasks (the limit is 2). Reassign anyway?"
        assert asked.json()["needs_confirm"] is True and asked.json()["open_tasks"] == 3
        assert lena.post(MOVE, {**body, "confirm": True}, format="json").json()["moved"] == 2

    def test_what_is_refused(self, tickets):
        lena = client_for(tickets["head"])
        hugo_id = str(tickets["handler"].id)
        cases = [
            ({}, 400, "Choose whose open tickets to move."),
            ({"from_user_id": hugo_id, "to_user_id": hugo_id}, 400, "Choose someone else, or their department queues."),
            ({"from_user_id": hugo_id, "task_ids": "all"}, 400, "task_ids must be a list of ticket ids."),
            (
                {"from_user_id": hugo_id, "to_user_id": str(tickets["newcomer"].id)},
                400,
                "The new owner must be someone who is in the org chart today and has a login.",
            ),
            (
                {"from_user_id": hugo_id, "handover_note": "x" * 2001},
                400,
                "The handover note is longer than 2000 characters.",
            ),
        ]
        for body, code, error in cases:
            answer = lena.post(MOVE, body, format="json")
            assert answer.status_code == code, (body, answer.json())
            assert answer.json()["error"].startswith(error), answer.json()["error"]

    def test_parent_records_and_other_peoples_tasks_stay(self, tickets):
        Task.objects.filter(issue_id=tickets["first"]["id"]).update(is_parent=True)
        lena = client_for(tickets["head"])
        answer = lena.post(MOVE, {"from_user_id": str(tickets["handler"].id), "to_user_id": None}, format="json").json()
        assert [t["key"] for t in answer["tasks"]] == [tickets["second"]["key"]]
        assert owner_of(tickets["own"]["id"]) == tickets["hr"]
