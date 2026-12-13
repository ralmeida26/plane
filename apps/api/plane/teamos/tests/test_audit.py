# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The audit trail: writing a row, and reading the trail through /api/teamos/workspaces/<slug>/audit/."""

import datetime
import decimal
import uuid

import pytest
from django.db import transaction
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember
from plane.teamos import audit
from plane.teamos.models import Audit, Level
from plane.teamos.permissions import Access

URL = "/api/teamos/workspaces/harbour/audit/"


def client_for(someone):
    client = APIClient()
    client.force_authenticate(user=someone)
    return client


@pytest.fixture
def harbour(db, create_user):
    """A workspace with its admin (Test User) and a member who is not in the chart."""
    ws = Workspace.objects.create(name="Harbour", owner=create_user, slug="harbour", timezone="Asia/Dubai")
    member = User.objects.create(email="member@example.com", username="member", display_name="Mo")
    WorkspaceMember.objects.create(workspace=ws, member=create_user, role=20)
    WorkspaceMember.objects.create(workspace=ws, member=member, role=15)
    return {"ws": ws, "admin": create_user, "member": member}


def write(ws, actor, summary, area="chart", at=None, **kwargs):
    row = audit.record(ws, actor, area, "update", "role", kwargs.pop("entity_id", None), summary, **kwargs)
    if at:
        Audit.objects.filter(id=row.id).update(created_at=at)
    return row


@pytest.mark.django_db
class TestRecord:
    def test_a_row_names_the_actor_and_keeps_json(self, harbour):
        row = audit.record(
            harbour["ws"],
            harbour["member"],
            "chart",
            "update",
            "role",
            uuid.uuid4(),
            "Renamed the role Handler to Claims handler",
            before={"name": "Handler", "since": datetime.date(2027, 1, 4)},
            after={"name": "Claims handler", "budget": decimal.Decimal("12.50")},
        )
        row.refresh_from_db()
        assert row.actor_name == "Mo" and row.actor_user == harbour["member"]
        assert row.before == {"name": "Handler", "since": "2027-01-04"}
        assert row.after == {"name": "Claims handler", "budget": "12.50"}

    def test_teamos_itself_is_named_system(self, harbour):
        assert (
            audit.record(harbour["ws"], None, "tickets", "escalate", "issue", None, "Escalated").actor_name == "System"
        )

    def test_a_name_from_first_and_last_name(self, harbour):
        harbour["admin"].display_name = ""
        assert audit.actor_name(harbour["admin"]) == "Test User"

    def test_a_long_summary_is_cut(self, harbour):
        assert len(write(harbour["ws"], None, "x" * 5000).summary) == audit.SUMMARY_LIMIT

    def test_an_unknown_area_is_a_bug(self, harbour):
        with pytest.raises(ValueError):
            write(harbour["ws"], None, "Nothing", area="payroll")

    def test_the_row_is_saved_only_with_the_change(self, harbour):
        with pytest.raises(RuntimeError), transaction.atomic():
            Level.objects.create(workspace=harbour["ws"], name="Staff", rank=1)
            write(harbour["ws"], harbour["admin"], "Added the level Staff")
            raise RuntimeError("the change failed")
        assert not Audit.objects.exists() and not Level.objects.exists()

    def test_access_records_as_its_user(self, harbour):
        level = Level.objects.create(workspace=harbour["ws"], name="Staff", rank=1)
        row = Access.of(harbour["admin"], "harbour").record(
            "chart", "create", "level", level.id, "Added the level Staff", after=audit.snapshot(level, "name", "rank")
        )
        assert (row.actor_user, row.workspace, row.after) == (
            harbour["admin"],
            harbour["ws"],
            {"name": "Staff", "rank": 1},
        )


@pytest.mark.django_db
class TestReadingTheTrail:
    def test_newest_first_in_pages(self, harbour):
        now = timezone.now()
        for minutes in range(5):
            write(harbour["ws"], None, f"Change {minutes}", at=now - datetime.timedelta(minutes=minutes))
        client = client_for(harbour["admin"])
        first = client.get(URL, {"limit": 2}).json()
        assert [e["summary"] for e in first["entries"]] == ["Change 0", "Change 1"]
        assert first["next_before"].endswith("Z")
        second = client.get(URL, {"limit": 2, "before": first["next_before"]}).json()
        assert [e["summary"] for e in second["entries"]] == ["Change 2", "Change 3"]
        last = client.get(URL, {"limit": 2, "before": second["next_before"]}).json()
        assert [e["summary"] for e in last["entries"]] == ["Change 4"] and last["next_before"] is None

    def test_an_entry_in_full(self, harbour):
        entity = uuid.uuid4()
        write(
            harbour["ws"],
            harbour["member"],
            "Renamed a role",
            entity_id=entity,
            before={"name": "A"},
            after={"name": "B"},
        )
        entry = client_for(harbour["admin"]).get(URL).json()["entries"][0]
        assert entry["actor"] == {"id": str(harbour["member"].id), "name": "Mo"}
        assert (entry["area"], entry["action"], entry["entity_type"]) == ("chart", "update", "role")
        assert entry["entity_id"] == str(entity)
        assert (entry["before"], entry["after"]) == ({"name": "A"}, {"name": "B"})

    def test_filters(self, harbour):
        ws, entity = harbour["ws"], uuid.uuid4()
        write(ws, harbour["member"], "Renamed the role Handler", entity_id=entity)
        write(ws, None, "Escalated a ticket", area="tickets")
        old = write(
            ws, None, "Added the level Staff", at=datetime.datetime(2027, 1, 4, 23, 30, tzinfo=datetime.timezone.utc)
        )
        client = client_for(harbour["admin"])

        def summaries(**query):
            return [e["summary"] for e in client.get(URL, query).json()["entries"]]

        assert summaries(area="tickets") == ["Escalated a ticket"]
        assert summaries(entity=str(entity)) == ["Renamed the role Handler"]
        assert summaries(q="handler") == summaries(q="MO") == ["Renamed the role Handler"]
        assert summaries(q="added level") == ["Added the level Staff"]
        # 23:30 UTC on 4 January is 5 January in Dubai, the workspace's time zone.
        assert summaries(**{"from": "2027-01-05", "to": "2027-01-05"}) == [old.summary]
        assert summaries(**{"from": "2027-01-04", "to": "2027-01-04"}) == []

    def test_another_workspace_is_not_shown(self, harbour):
        other = Workspace.objects.create(name="Other", owner=harbour["admin"], slug="other")
        write(other, None, "Somewhere else")
        assert client_for(harbour["admin"]).get(URL).json()["entries"] == []

    @pytest.mark.contract
    def test_only_who_may_edit_the_chart_reads_it(self, harbour):
        response = client_for(harbour["member"]).get(URL)
        assert response.status_code == 403
        assert response.json() == {
            "error": "You may not manage the company set-up: you are not in this workspace's org chart.",
            "code": "not_allowed",
        }

    @pytest.mark.contract
    @pytest.mark.parametrize(
        "query, field, error",
        [
            ({"area": "payroll"}, "area", "area must be one of: chart, tickets, settings, workspace, project."),
            ({"entity": "role-7"}, "entity", "entity must be an id (a UUID)."),
            ({"from": "4 Jan"}, "from", "from must be a date (YYYY-MM-DD)."),
            ({"from": "2027-01-05", "to": "2027-01-04"}, "to", "to cannot be before from."),
            ({"before": "yesterday"}, "before", "before must be a time, as next_before gives it."),
            ({"before": "2027-01-04T10:00:00"}, "before", "before must name its time zone, as next_before does."),
            ({"limit": "lots"}, "limit", "limit must be a whole number."),
            ({"limit": "0"}, "limit", "limit must be between 1 and 300."),
        ],
    )
    def test_bad_input_says_which_and_why(self, harbour, query, field, error):
        response = client_for(harbour["admin"]).get(URL, query)
        assert response.status_code == 400
        assert response.json() == {"error": error, "code": "invalid", "fields": {field: error}}
