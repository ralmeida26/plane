# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The Admin page: its set-up check (admin.py) and the audit trail with Plane's history of the Tasks project
(audit.trail)."""

import datetime

import pytest

from plane.db.models import Issue, IssueActivity, ProjectMember, State
from plane.teamos import admin, audit
from plane.teamos.models import Person
from plane.teamos.task_rules import RULE_JOBS

from .harbour import LONG_AGO, client_for

SETUP = "/api/teamos/workspaces/harbour/admin/setup/"
TRAIL = "/api/teamos/workspaces/harbour/audit/"
UTC = datetime.timezone.utc


def at(hour):
    return datetime.datetime(2027, 1, 4, hour, 0, tzinfo=UTC)


@pytest.mark.django_db
class TestSetup:
    @pytest.mark.contract
    def test_only_who_may_edit_the_chart_uses_it(self, company):
        answer = client_for(company["handler"]).get(SETUP)
        assert answer.status_code == 403
        assert answer.json() == {"error": admin.NOT_ALLOWED, "code": "not_allowed"}
        assert client_for(company["hr"]).get(SETUP).status_code == 200

    def test_before_tasks_are_set_up(self, company):
        setup = client_for(company["hr"]).get(SETUP).json()
        assert setup["project"] is None and setup["can_pick"] is False
        assert setup["states"] == {
            "ready": False,
            "missing": ["Backlog", "Todo", "In Progress", "Done", "Cancelled"],
        }
        assert setup["people"] == {"in_chart": 3, "members": 0, "not_members": [], "without_login": []}
        assert setup["rules"] == list(RULE_JOBS)
        assert client_for(company["admin"]).get(SETUP).json()["can_pick"] is True

    def test_with_the_tasks_project(self, tasks):
        hr = client_for(tasks["hr"])
        setup = hr.get(SETUP).json()
        assert setup["project"]["identifier"] == "WRK" and setup["project"]["missing"] == []
        assert setup["states"] == {"ready": True, "missing": []}
        # Picking the project made every member of the workspace a member of it.
        assert setup["people"] == {"in_chart": 3, "members": 3, "not_members": [], "without_login": []}

        ProjectMember.objects.filter(project=tasks["project"], member=tasks["handler"]).update(is_active=False)
        Person.objects.create(workspace=tasks["ws"], full_name="Zed", role=tasks["handler_role"], start_date=LONG_AGO)
        State.objects.filter(project=tasks["project"], group="cancelled").delete()
        setup = hr.get(SETUP).json()
        assert setup["people"] == {"in_chart": 4, "members": 2, "not_members": ["Hugo"], "without_login": ["Zed"]}
        assert setup["states"] == {"ready": False, "missing": ["Cancelled"]}


def history(tasks, issue, hour, **values):
    row = IssueActivity.objects.create(
        project=tasks["project"], workspace=tasks["ws"], issue=issue, actor=tasks["head"], **values
    )
    IssueActivity.objects.filter(id=row.id).update(created_at=at(hour))
    return row


@pytest.mark.django_db
class TestTrail:
    @pytest.fixture
    def trail(self, tasks):
        """Plane's history of WRK-1, and our own rows, an hour apart (without the rows the fixture's set-up wrote)."""
        audit.Audit.objects.filter(workspace=tasks["ws"]).delete()
        issue = Issue.objects.create(project=tasks["project"], workspace=tasks["ws"], name="Inspect the van")
        history(tasks, issue, 9, verb="created", field=None)
        history(tasks, issue, 11, verb="updated", field="state", old_value="Todo", new_value="Doing")
        history(tasks, issue, 13, verb="updated", field="comment", new_value="<p>On my way</p>")  # not shown
        history(tasks, issue, 14, verb="updated", field="archived_at", new_value="archive")
        own = audit.record(tasks["ws"], None, "settings", "settings_changed", "setting", None, "Changed settings")
        chart = audit.record(tasks["ws"], tasks["hr"], "chart", "update", "role", None, "Renamed a role")
        audit.Audit.objects.filter(id=own.id).update(created_at=at(10))
        audit.Audit.objects.filter(id=chart.id).update(created_at=at(12))
        lena = audit.actor_name(tasks["head"])
        return {"issue": issue, "lena": lena, "client": client_for(tasks["hr"]), **tasks}

    def summaries(self, trail, **query):
        return [e["summary"] for e in trail["client"].get(TRAIL, query).json()["entries"]]

    def test_plane_history_is_merged_newest_first(self, trail):
        lena = trail["lena"]
        assert self.summaries(trail) == [
            f"WRK-1 (Inspect the van): {lena} archived the task",
            "Renamed a role",
            f"WRK-1 (Inspect the van): {lena} changed the state from Todo to Doing",
            "Changed settings",
            f"WRK-1 (Inspect the van): {lena} created the task",
        ]
        entry = trail["client"].get(TRAIL).json()["entries"][0]
        assert (entry["area"], entry["source"], entry["key"]) == ("tickets", "plane", "WRK-1")
        assert entry["entity_id"] == str(trail["issue"].id) and entry["actor"]["name"] == lena

    def test_filters_apply_to_both(self, trail):
        lena = trail["lena"]
        assert self.summaries(trail, area="chart") == ["Renamed a role"]
        assert self.summaries(trail, area="tickets") == [
            f"WRK-1 (Inspect the van): {lena} archived the task",
            f"WRK-1 (Inspect the van): {lena} changed the state from Todo to Doing",
            f"WRK-1 (Inspect the van): {lena} created the task",
        ]
        assert self.summaries(trail, q="wrk-1 state") == [
            f"WRK-1 (Inspect the van): {lena} changed the state from Todo to Doing"
        ]
        assert len(self.summaries(trail, entity=str(trail["issue"].id))) == 3
        assert len(self.summaries(trail, **{"from": "2027-01-04", "to": "2027-01-04"})) == 5
        assert self.summaries(trail, **{"from": "2027-01-05"}) == []

    def test_pages_run_across_both(self, trail):
        client = trail["client"]
        first = client.get(TRAIL, {"limit": 2}).json()
        assert [e["source"] for e in first["entries"]] == ["plane", "teamos"]
        second = client.get(TRAIL, {"limit": 2, "before": first["next_before"]}).json()
        assert [e["source"] for e in second["entries"]] == ["plane", "teamos"]
        last = client.get(TRAIL, {"limit": 2, "before": second["next_before"]}).json()
        assert [e["summary"].endswith("created the task") for e in last["entries"]] == [True]
        assert last["next_before"] is None

    def test_no_tasks_project_no_plane_history(self, company):
        audit.record(company["ws"], None, "chart", "update", "role", None, "Renamed a role")
        entries = client_for(company["hr"]).get(TRAIL).json()["entries"]
        assert [e["source"] for e in entries] == ["teamos"]


@pytest.mark.parametrize(
    ("field", "values", "phrase"),
    [
        ("assignees", {"new_identifier": "x", "new_value": "Hugo"}, "made Hugo the owner"),
        ("assignees", {"old_value": "Hugo"}, "removed Hugo as owner"),
        ("target_date", {"new_value": "2027-01-05"}, "changed the deadline from none to 2027-01-05"),
        ("priority", {"old_value": "low", "new_value": "high"}, "changed the priority from low to high"),
        ("archived_at", {"new_value": "restore"}, "restored the task from the archive"),
        ("labels", {}, "changed the labels"),
        ("comment", {}, None),
    ],
)
def test_plane_phrase(field, values, phrase):
    row = IssueActivity(verb="updated", field=field, **values)
    assert audit.plane_phrase(row) == phrase
