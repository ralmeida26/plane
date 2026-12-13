# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Task types and intake templates (task_types.py, intake_templates.py): read by every member, kept by an
admin or a role that may manage the company set-up, each change in the audit trail."""

import pytest

from plane.teamos.models import (
    Audit,
    Field,
    FieldOption,
    IntakeTemplate,
    TaskSchedule,
    TaskType,
    TaskTypeTransition,
)

from .harbour import client_for

TYPES = "/api/teamos/workspaces/harbour/task-types/"
INTAKES = "/api/teamos/workspaces/harbour/intake-templates/"


def add_type(company, someone="hr", **body):
    body = {"name": "Inspection", "default_department_id": str(company["claims"].id), **body}
    answer = client_for(company[someone]).post(TYPES, body, format="json")
    assert answer.status_code == 201, answer.json()
    return answer.json()


@pytest.mark.django_db
class TestTaskTypes:
    def test_hr_adds_one_with_its_fields_and_the_trail_says_so(self, company):
        body = add_type(
            company,
            description="Look at the damage",
            default_priority="high",
            turnaround_days=3,
            fields=[
                {"label": "Outcome", "type": "choice", "options": ["Pass", "Fail"], "required": True},
                {"label": "Notes"},
            ],
        )
        assert body["name"] == "Inspection"
        assert body["default_department"] == "Claims"
        assert body["default_priority"] == "high"
        assert body["turnaround_days"] == 3
        assert [(f["label"], f["type"], f["required"]) for f in body["fields"]] == [
            ("Outcome", "choice", True),
            ("Notes", "text", False),
        ]
        assert [o["label"] for o in body["fields"][0]["options"]] == ["Pass", "Fail"]
        assert body["task_count"] == 0
        row = Audit.objects.get(workspace=company["ws"], action="task_type_added")
        assert row.area == "settings"
        assert row.summary == 'Added the task type "Inspection"'
        assert row.after["fields"][0] == {"label": "Outcome", "type": "choice", "required": True}

    def test_every_member_reads_them_but_only_a_chart_editor_changes_them(self, company):
        add_type(company)
        answer = client_for(company["handler"]).get(TYPES)
        assert answer.status_code == 200
        body = answer.json()
        assert body["can_edit"] is False
        assert [t["name"] for t in body["types"]] == ["Inspection"]
        assert [d["name"] for d in body["options"]["departments"]] == ["Claims", "People"]
        refused = client_for(company["handler"]).post(TYPES, {"name": "Repair"}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "You may not change task types: only an admin of the workspace, or a role that may manage the company "
            "set-up, changes them."
        )
        assert client_for(company["admin"]).get(TYPES).json()["can_edit"] is True

    def test_a_name_is_needed_and_taken_once(self, company):
        add_type(company)
        empty = client_for(company["hr"]).post(TYPES, {"name": "  "}, format="json")
        assert empty.status_code == 400
        assert empty.json()["error"] == "The task type's name: type it."
        twice = client_for(company["hr"]).post(TYPES, {"name": "inspection"}, format="json")
        assert twice.status_code == 409
        assert twice.json()["error"] == 'There is already a task type called "inspection".'

    def test_values_that_do_not_fit_are_refused_with_the_reason(self, company):
        cases = [
            ({"default_priority": "soon"}, "The priority must be one of: urgent, high, medium, low, none."),
            ({"turnaround_days": 400}, "The turnaround, in working days: a whole number from 0 to 365."),
            ({"default_department_id": "1b4e28ba-2fa1-11d2-883f-0016d3cca427"}, "The department chosen is no longer"),
        ]
        for extra, message in cases:
            answer = client_for(company["hr"]).post(TYPES, {"name": "Repair", **extra}, format="json")
            assert answer.status_code == 400
            assert answer.json()["error"].startswith(message)

    def test_what_follows_it_can_branch_on_an_answer(self, company):
        repair = add_type(company, name="Repair")
        report = add_type(company, name="Report")
        inspection = add_type(company, fields=[{"label": "Outcome", "type": "choice", "options": ["Pass", "Fail"]}])
        fail = FieldOption.objects.get(label="Fail")
        answer = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/",
            {
                "transitions": [
                    {"to_type_id": repair["id"], "when_option_id": str(fail.id)},
                    {"to_type_id": report["id"]},
                    {"to_type_id": inspection["id"], "when_option_id": str(fail.id), "trigger": "cancelled"},
                ]
            },
            format="json",
        )
        assert answer.status_code == 200, answer.json()
        follows = answer.json()["transitions"]
        assert [(t["to_type"], t["trigger"], t["when"]) for t in follows] == [
            ("Repair", "completed", "Outcome: Fail"),
            ("Report", "completed", None),
            ("Inspection", "cancelled", "Outcome: Fail"),
        ]
        assert TaskTypeTransition.objects.filter(from_type_id=inspection["id"]).count() == 3
        row = Audit.objects.get(action="task_type_changed")
        assert row.summary == 'Changed the task type "Inspection": what follows'
        assert row.after["followed_by"] == ["Repair (Outcome: Fail)", "Report", "Inspection (Outcome: Fail)"]

    def test_a_type_follows_itself_only_for_an_answer_and_a_type_without_a_department_follows_nothing(self, company):
        inspection = add_type(company)
        loose = add_type(company, name="Loose", default_department_id=None)
        itself = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/", {"transitions": [{"to_type_id": inspection["id"]}]}, format="json"
        )
        assert itself.status_code == 400
        assert itself.json()["error"] == "A task type can lead to itself only for a chosen answer."
        unplaced = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/", {"transitions": [{"to_type_id": loose["id"]}]}, format="json"
        )
        assert unplaced.status_code == 400
        assert unplaced.json()["error"] == (
            '"Loose" has no default department, so it cannot follow another type: give it one first.'
        )
        option = FieldOption.objects.create(
            field=Field.objects.create(workspace=company["ws"], key="other", label="Other", type="choice"), label="X"
        )
        foreign = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/",
            {"transitions": [{"to_type_id": inspection["id"], "when_option_id": str(option.id)}]},
            format="json",
        )
        assert foreign.status_code == 400
        assert foreign.json()["error"] == "The answer chosen is not an option of one of this type's choice fields."

    def test_a_type_that_another_leads_to_keeps_its_department(self, company):
        repair = add_type(company, name="Repair")
        add_type(company, transitions=[{"to_type_id": repair["id"]}])
        answer = client_for(company["hr"]).patch(
            f"{TYPES}{repair['id']}/", {"default_department_id": None}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            '"Inspection" leads to this type, so it needs a default department: its tasks are made for it.'
        )

    def test_schedules_are_checked_and_kept(self, company):
        inspection = add_type(company)
        answer = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/",
            {
                "schedules": [
                    {"frequency": "weekly", "weekdays": [4, 0, 0], "title": "Weekly check {date}"},
                    {"frequency": "monthly", "month_day": -1, "interval": 3, "starts_on": "2027-01-01"},
                ]
            },
            format="json",
        )
        assert answer.status_code == 200, answer.json()
        schedules = answer.json()["schedules"]
        assert [(s["frequency"], s["weekdays"], s["month_day"], s["interval"]) for s in schedules] == [
            ("weekly", [0, 4], None, 1),
            ("monthly", None, -1, 3),
        ]
        kept = schedules[0]["id"]
        again = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/",
            {"schedules": [{"id": kept, "frequency": "weekly", "weekdays": [1], "paused": True}]},
            format="json",
        )
        assert again.status_code == 200
        assert TaskSchedule.objects.filter(task_type_id=inspection["id"]).count() == 1
        schedule = TaskSchedule.objects.get(id=kept)
        assert schedule.weekdays == [1]
        assert schedule.paused_at is not None
        cases = [
            ({"frequency": "hourly"}, "Schedule 1: repeat daily, weekly, monthly or yearly."),
            ({"frequency": "weekly", "weekdays": [7]}, "Schedule 1: choose the weekdays, 0 (Monday) to 6 (Sunday)."),
            ({"frequency": "monthly"}, "Schedule 1: choose the day of the month, 1 to 31, or -1 for the last day."),
            (
                {"frequency": "daily", "starts_on": "2027-02-01", "ends_on": "2027-01-01"},
                "Schedule 1 cannot end before it starts.",
            ),
        ]
        for schedule, message in cases:
            refused = client_for(company["hr"]).patch(
                f"{TYPES}{inspection['id']}/", {"schedules": [schedule]}, format="json"
            )
            assert refused.status_code == 400
            assert refused.json()["error"] == message

    def test_a_schedule_needs_a_department(self, company):
        loose = add_type(company, name="Loose", default_department_id=None)
        answer = client_for(company["hr"]).patch(
            f"{TYPES}{loose['id']}/", {"schedules": [{"frequency": "daily"}]}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            "Schedule 1 needs a department: choose one, or give the task type a default department."
        )
        placed = client_for(company["hr"]).patch(
            f"{TYPES}{loose['id']}/",
            {"schedules": [{"frequency": "daily", "department_id": str(company["people_dept"].id)}]},
            format="json",
        )
        assert placed.status_code == 200
        assert placed.json()["schedules"][0]["department"] == "People"

    def test_retiring_one_takes_it_out_of_what_follows_others(self, company):
        repair = add_type(company, name="Repair")
        inspection = add_type(company, transitions=[{"to_type_id": repair["id"]}])
        answer = client_for(company["hr"]).delete(f"{TYPES}{repair['id']}/")
        assert answer.status_code == 200
        assert answer.json()["message"] == (
            'Retired "Repair". Its tasks keep it; new tasks can no longer be of this type.'
        )
        assert TaskType.objects.get(id=repair["id"]).retired_at is not None
        assert not TaskTypeTransition.objects.filter(from_type_id=inspection["id"]).exists()
        assert [t["name"] for t in client_for(company["hr"]).get(TYPES).json()["types"]] == ["Inspection"]
        again = client_for(company["hr"]).patch(f"{TYPES}{repair['id']}/", {"name": "Fix"}, format="json")
        assert again.status_code == 404
        assert again.json()["error"] == "This task type no longer exists: it may have been retired. Reload the page."
        # Its name is free again.
        add_type(company, name="Repair")


@pytest.mark.django_db
class TestIntakeTemplates:
    def add(self, company, someone="hr", **body):
        return client_for(company[someone]).post(INTAKES, body, format="json")

    def test_hr_adds_one_that_starts_its_first_tasks(self, company):
        inspection = add_type(company)
        report = add_type(company, name="Report")
        answer = self.add(
            company,
            name="New claim",
            title_pattern="Claim {reference}: {Customer}",
            fields=[{"label": "Reference", "required": True}, {"label": "Customer"}],
            first_type_ids=[inspection["id"], report["id"], inspection["id"]],
        )
        assert answer.status_code == 201, answer.json()
        body = answer.json()
        assert body["title_pattern"] == "Claim {reference}: {Customer}"
        assert [f["key"] for f in body["fields"]] == ["reference", "customer"]
        assert [t["name"] for t in body["first_types"]] == ["Inspection", "Report"]
        row = Audit.objects.get(action="intake_template_added")
        assert row.summary == 'Added the intake template "New claim"'
        assert row.after["first_types"] == ["Inspection", "Report"]
        read = client_for(company["handler"]).get(INTAKES).json()
        assert read["can_edit"] is False
        assert [t["name"] for t in read["templates"]] == ["New claim"]
        assert [t["name"] for t in read["options"]["task_types"]] == ["Inspection", "Report"]

    def test_what_it_needs_is_checked_with_the_reason(self, company):
        inspection = add_type(company)
        loose = add_type(company, name="Loose", default_department_id=None)
        base = {"name": "New claim", "title_pattern": "Claim", "first_type_ids": [inspection["id"]]}
        cases = [
            ({"title_pattern": ""}, "The title: type it."),
            (
                {"title_pattern": "Claim {policy}"},
                "The title uses {policy}, which is not one of this template's fields.",
            ),
            ({"first_type_ids": []}, "Choose at least one task type the intake starts."),
            (
                {"first_type_ids": [loose["id"]]},
                '"Loose" has no default department, so an intake cannot start with it: give it one first.',
            ),
        ]
        for extra, message in cases:
            answer = self.add(company, **{**base, **extra})
            assert answer.status_code == 400
            assert answer.json()["error"] == message
        refused = self.add(company, someone="handler", **base)
        assert refused.status_code == 403
        assert refused.json()["error"].startswith("You may not change intake templates: only an admin")

    def test_a_type_an_intake_starts_keeps_its_department_and_is_not_retired(self, company):
        inspection = add_type(company)
        self.add(company, name="New claim", title_pattern="Claim", first_type_ids=[inspection["id"]])
        loosened = client_for(company["hr"]).patch(
            f"{TYPES}{inspection['id']}/", {"default_department_id": None}, format="json"
        )
        assert loosened.status_code == 400
        assert loosened.json()["error"] == (
            'The intake template "New claim" starts with this type, so it needs a default department.'
        )
        retired = client_for(company["hr"]).delete(f"{TYPES}{inspection['id']}/")
        assert retired.status_code == 409
        assert (
            retired.json()["error"]
            == 'The intake template "New claim" starts with this type: change the template first.'
        )

    def test_a_change_and_a_retirement_are_in_the_trail(self, company):
        inspection = add_type(company)
        made = self.add(company, name="New claim", title_pattern="Claim", first_type_ids=[inspection["id"]]).json()
        url = f"{INTAKES}{made['id']}/"
        changed = client_for(company["hr"]).patch(
            url, {"title_pattern": "Claim {ref}", "fields": [{"label": "Ref"}]}, format="json"
        )
        assert changed.status_code == 200, changed.json()
        assert Audit.objects.get(action="intake_template_changed").summary == (
            'Changed the intake template "New claim": title, fields'
        )
        retired = client_for(company["hr"]).delete(url)
        assert retired.status_code == 200
        assert retired.json()["message"] == 'Retired "New claim". What it opened stays; it can no longer be filled in.'
        assert IntakeTemplate.objects.get(id=made["id"]).retired_at is not None
        assert client_for(company["hr"]).get(INTAKES).json()["templates"] == []
        # The type is free to retire now.
        assert client_for(company["hr"]).delete(f"{TYPES}{inspection['id']}/").status_code == 200
