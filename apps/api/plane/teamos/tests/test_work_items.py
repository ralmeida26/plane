# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A work item's template fields (work_items.py, field_values.py): given with Plane's own create request,
checked before Plane saves, stored as data; then read and changed on the work item."""

import datetime
from decimal import Decimal

import pytest

from plane.db.models import Issue
from plane.teamos.models import Audit, FieldValue

from .harbour import client_for
from .test_work_item_templates import add


def create(claims, who="handler", **body):
    return client_for(claims[who]).post(
        f"/api/workspaces/harbour/projects/{claims['project'].id}/issues/",
        {"name": "A work item", **body},
        format="json",
    )


def fields_url(claims, issue_id):
    return f"/api/teamos/workspaces/harbour/projects/{claims['project'].id}/work-items/{issue_id}/fields/"


def template(claims, **changes):
    answer = add(
        claims,
        fields=[
            {"label": "Workshop name", "type": "text", "required": True},
            {"label": "Cover", "type": "choice", "options": ["Motor", "Property"]},
            {"label": "Estimate", "type": "number"},
            {"label": "Visit", "type": "date"},
        ],
        **changes,
    )
    assert answer.status_code == 201, answer.json()
    return answer.json()


@pytest.mark.django_db
class TestCreating:
    def test_the_values_are_stored_as_data_with_an_empty_row_for_a_blank_field(self, claims):
        survey = template(claims)
        answer = create(
            claims,
            teamos={
                "template_id": survey["id"],
                "values": {"workshop_name": " Harbour Motors ", "cover": "property", "estimate": "1200.50"},
            },
        )
        assert answer.status_code == 201, answer.json()
        rows = list(FieldValue.objects.filter(issue_id=answer.json()["id"]).order_by("created_at"))
        assert [(r.field.key, r.value_text, r.value_option and r.value_option.label, r.value_number) for r in rows] == [
            ("workshop_name", "Harbour Motors", None, None),
            ("cover", None, "Property", None),
            ("estimate", None, None, Decimal("1200.5")),
            ("visit", None, None, None),
        ]

    def test_the_work_item_reads_its_fields_in_the_template_order(self, claims):
        survey = template(claims)
        issue = create(
            claims, teamos={"template_id": survey["id"], "values": {"workshop_name": "Harbour", "visit": "2026-12-14"}}
        ).json()
        fields = client_for(claims["hr"]).get(fields_url(claims, issue["id"])).json()["fields"]
        assert [(f["label"], f["value"], f["text"]) for f in fields] == [
            ("Workshop name", "Harbour", "Harbour"),
            ("Cover", None, ""),
            ("Estimate", None, ""),
            ("Visit", "2026-12-14", "2026-12-14"),
        ]
        assert [o["label"] for o in fields[1]["options"]] == ["Motor", "Property"]

    @pytest.mark.parametrize(
        ("values", "reason"),
        [
            ({"estimate": "a lot"}, "Work item not created: Estimate: type a number."),
            ({"visit": "14/12/2026"}, "Work item not created: Visit: type a date as YYYY-MM-DD."),
            ({"cover": "Travel"}, "Work item not created: Cover: choose one of: Motor, Property."),
            (
                {"estimate": "1e30", "visit": "soon"},
                "Work item not created: Estimate: the number is too large. Visit: type a date as YYYY-MM-DD.",
            ),
            (
                {"garage": "x"},
                'The template "Workshop survey" has no field "garage". Its fields are: workshop_name, cover, '
                "estimate, visit.",
            ),
        ],
    )
    def test_a_value_that_does_not_fit_is_refused_and_nothing_is_created(self, claims, values, reason):
        survey = template(claims)
        answer = create(claims, teamos={"template_id": survey["id"], "values": values})
        assert answer.status_code == 400
        assert answer.json() == {"error": reason, "error_code": "TEMPLATE_FIELD_INVALID"}
        assert not Issue.objects.filter(project=claims["project"]).exists()

    def test_without_a_template_the_projects_default_applies(self, claims):
        template(claims, is_default=True)
        answer = create(claims, teamos={"values": {"workshop_name": "Harbour"}})
        assert answer.status_code == 201
        assert FieldValue.objects.filter(issue_id=answer.json()["id"]).count() == 4

    def test_without_a_template_or_a_default_the_work_item_has_no_fields(self, claims):
        template(claims)
        answer = create(claims)
        assert answer.status_code == 201
        assert not FieldValue.objects.exists()
        refused = create(claims, teamos={"values": {"workshop_name": "Harbour"}})
        assert refused.status_code == 400
        assert refused.json()["error"] == "The Claims project has no template here, so the work item has no fields."

    def test_a_removed_template_is_refused_with_its_name(self, claims):
        survey = template(claims)
        client_for(claims["head"]).delete(
            f"/api/teamos/workspaces/harbour/projects/{claims['project'].id}/templates/{survey['id']}/"
        )
        answer = create(claims, teamos={"template_id": survey["id"], "values": {}})
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'The template "Workshop survey" is no longer in the Claims project: it may have been removed. Choose '
            "another template, or reload the page."
        )


@pytest.mark.django_db
class TestChanging:
    def made(self, claims):
        survey = template(claims)
        return create(claims, teamos={"template_id": survey["id"], "values": {"workshop_name": "Harbour"}}).json()

    def test_a_member_changes_and_clears_values_and_the_change_is_audited(self, claims):
        issue = self.made(claims)
        answer = client_for(claims["handler"]).patch(
            fields_url(claims, issue["id"]),
            {"values": {"workshop_name": "", "cover": "Motor", "visit": "2026-12-20"}},
            format="json",
        )
        assert answer.status_code == 200, answer.json()
        texts = {f["key"]: f["text"] for f in answer.json()["fields"]}
        assert texts == {"workshop_name": "", "cover": "Motor", "estimate": "", "visit": "2026-12-20"}
        assert FieldValue.objects.get(field__key="visit").value_date == datetime.date(2026, 12, 20)
        row = Audit.objects.get(area="tickets", action="fields_changed")
        assert row.summary == (
            f'Changed the fields of CLM-{issue["sequence_id"]}: Workshop name, "Harbour" → ""; Cover, "" → "Motor"; '
            'Visit, "" → "2026-12-20"'
        )

    def test_a_guest_who_did_not_create_it_is_refused(self, claims):
        issue = self.made(claims)
        answer = client_for(claims["hr"]).patch(
            fields_url(claims, issue["id"]), {"values": {"cover": "Motor"}}, format="json"
        )
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            f"Only a member of the Claims project, or whoever created CLM-{issue['sequence_id']}, changes its fields."
        )

    def test_a_wrong_value_or_field_is_refused(self, claims):
        issue = self.made(claims)
        wrong = client_for(claims["handler"]).patch(
            fields_url(claims, issue["id"]), {"values": {"estimate": "many"}}, format="json"
        )
        assert wrong.status_code == 400
        assert wrong.json()["error"] == "Estimate: type a number."
        unknown = client_for(claims["handler"]).patch(
            fields_url(claims, issue["id"]), {"values": {"garage": "x"}}, format="json"
        )
        assert unknown.status_code == 404
        assert unknown.json()["error"].startswith(f'CLM-{issue["sequence_id"]} has no field "garage".')

    def test_someone_outside_the_project_cannot_read_them(self, claims):
        issue = self.made(claims)
        answer = client_for(claims["newcomer"]).get(fields_url(claims, issue["id"]))
        assert answer.status_code == 403
        assert answer.json()["error"] == "You are not a member of the Claims project, so you cannot see its work items."
