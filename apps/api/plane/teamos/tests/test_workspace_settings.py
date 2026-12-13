# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The workspace's own settings (workspace_settings.py): read by every member, changed by an admin or a role
that may manage the company set-up, each change written to the audit trail."""

import pytest

from plane.teamos import workspace_settings
from plane.teamos.models import Audit, Setting

from .harbour import client_for

URL = "/api/teamos/workspaces/harbour/settings/"


def values(body):
    return {row["key"]: row["value"] for row in body["settings"]}


@pytest.mark.django_db
class TestReading:
    def test_every_member_reads_the_defaults(self, company):
        answer = client_for(company["handler"]).get(URL)
        assert answer.status_code == 200
        body = answer.json()
        assert values(body) == {
            "level_term": "Level",
            "open_task_limit": 10,
            "escalation_days": 2,
            "archive_days": 30,
            "notification_days": 90,
            "delivery_days": 30,
            "audit_days": 0,
        }
        assert body["can_edit"] is False
        assert body["terms"] == {"level": "Level", "levels": "Levels"}
        first = body["settings"][0]
        assert first == {
            "key": "level_term",
            "value": "Level",
            "default": "Level",
            "kind": "text",
            "label": "What a step of the ladder is called",
            "help": "Level, Band, Grade, or the company's own word. The Org structure page uses it in its labels.",
            "min": 1,
            "max": 30,
            "editable": False,
            "admin_only": None,
        }

    def test_a_stored_value_that_no_longer_passes_has_its_default(self, company):
        Setting.objects.create(workspace=company["ws"], key="open_task_limit", value=5000)
        assert workspace_settings.get(company["ws"], "open_task_limit") == 10

    def test_someone_outside_the_workspace_is_refused(self, company, create_user):
        from .harbour import user

        assert client_for(user("stranger")).get(URL).status_code == 403


@pytest.mark.django_db
class TestChanging:
    def test_hr_changes_them_and_the_trail_says_so(self, company):
        answer = client_for(company["hr"]).patch(
            URL, {"open_task_limit": 12, "level_term": "  Band ", "archive_days": 30}, format="json"
        )
        assert answer.status_code == 200
        body = answer.json()
        assert body["changed"] == ["open_task_limit", "level_term"]
        assert values(body)["level_term"] == "Band"
        assert body["terms"] == {"level": "Band", "levels": "Bands"}
        row = Audit.objects.get(workspace=company["ws"], area="settings")
        assert row.action == "settings_changed"
        assert row.actor_user == company["hr"]
        assert row.summary == (
            "Changed settings: Open tasks before a warning, 10 → 12; "
            'What a step of the ladder is called, "Level" → "Band"'
        )
        assert row.before == {"open_task_limit": 10, "level_term": "Level"}
        assert row.after == {"open_task_limit": 12, "level_term": "Band"}
        assert workspace_settings.get(company["ws"], "level_term") == "Band"

    def test_an_admin_changes_them(self, company):
        answer = client_for(company["admin"]).patch(URL, {"escalation_days": 0}, format="json")
        assert answer.status_code == 200
        assert values(answer.json())["escalation_days"] == 0

    def test_only_an_admin_changes_how_long_the_audit_trail_keeps_a_change(self, company):
        reason = workspace_settings.SETTINGS["audit_days"].admin_only
        hr = client_for(company["hr"])
        editable = {row["key"]: row["editable"] for row in hr.get(URL).json()["settings"]}
        assert editable["audit_days"] is False and editable["notification_days"] is True
        answer = hr.patch(URL, {"audit_days": 30, "notification_days": 60}, format="json")
        assert answer.status_code == 403
        assert answer.json() == {"error": reason, "code": "admin_only"}
        assert not Setting.objects.exists()
        # Sent unchanged, it is not a change, and the rest is saved.
        assert hr.patch(URL, {"audit_days": 0, "notification_days": 60}, format="json").json()["changed"] == [
            "notification_days"
        ]
        admin = client_for(company["admin"])
        assert {row["key"]: row["editable"] for row in admin.get(URL).json()["settings"]}["audit_days"] is True
        assert admin.patch(URL, {"audit_days": 365}, format="json").json()["changed"] == ["audit_days"]

    def test_nothing_changed_writes_nothing(self, company):
        answer = client_for(company["hr"]).patch(URL, {"open_task_limit": 10}, format="json")
        assert answer.json()["changed"] == []
        assert not Audit.objects.filter(area="settings").exists()
        assert not Setting.objects.exists()

    def test_a_member_who_may_not_edit_the_chart_is_refused(self, company):
        answer = client_for(company["handler"]).patch(URL, {"open_task_limit": 12}, format="json")
        assert answer.status_code == 403
        assert answer.json()["error"] == workspace_settings.NOT_ALLOWED
        assert not Setting.objects.exists()

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            ({"open_task_limit": 0}, "Open tasks before a warning: type a number from 1 to 200."),
            ({"open_task_limit": "12"}, "Open tasks before a warning: type a whole number."),
            ({"open_task_limit": True}, "Open tasks before a warning: type a whole number."),
            ({"archive_days": 3651}, "Days after Done before a ticket is archived: type a number from 0 to 3650."),
            ({"level_term": "   "}, "What a step of the ladder is called: from 1 to 30 characters."),
            ({"level_term": 3}, "What a step of the ladder is called: type a word."),
            (
                {"colour": "red"},
                'There is no setting "colour". The settings are: level_term, open_task_limit, escalation_days, '
                "archive_days, notification_days, delivery_days, audit_days.",
            ),
        ],
    )
    def test_a_refused_value_says_why_and_saves_nothing(self, company, change, reason):
        answer = client_for(company["hr"]).patch(URL, {"escalation_days": 5, **change}, format="json")
        assert answer.status_code == 400
        body = answer.json()
        assert body["error"] == reason
        assert body["fields"] == {next(iter(change)): reason}
        assert not Setting.objects.exists()
        assert not Audit.objects.filter(area="settings").exists()

    def test_the_body_must_be_an_object(self, company):
        answer = client_for(company["hr"]).patch(URL, [1], format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == "Send the settings to change as a JSON object: {key: value}."


@pytest.mark.django_db
class TestTheWordForALevel:
    @pytest.mark.parametrize(
        ("word", "plural"),
        [("Level", "Levels"), ("Band", "Bands"), ("Class", "Classes"), ("Category", "Categories"), ("Day", "Days")],
    )
    def test_its_plural(self, word, plural):
        assert workspace_settings.plural(word) == plural

    def test_the_structure_answer_carries_it(self, company):
        client_for(company["hr"]).patch(URL, {"level_term": "Grade"}, format="json")
        body = client_for(company["handler"]).get("/api/teamos/workspaces/harbour/structure/").json()
        assert body["terms"] == {"level": "Grade", "levels": "Grades"}
