# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Work item templates (work_item_templates.py): who reads and changes them, what is checked, the shared
fields, the default, and the audit trail."""

import pytest

from plane.db.models import Label, Project, ProjectMember, State
from plane.teamos.models import Audit, Field, FieldOption, WorkItemTemplate

from .harbour import client_for


@pytest.fixture
def claims(company):
    """The Claims project of Harbour: Lena (head) is its admin, Hugo (handler) a member, Harper (hr) a guest."""
    project = Project.objects.create(
        name="Claims", identifier="CLM", workspace=company["ws"], created_by=company["admin"]
    )
    for name, role in (("head", 20), ("handler", 15), ("hr", 5)):
        ProjectMember.objects.create(project=project, workspace=company["ws"], member=company[name], role=role)
    todo = State.objects.create(project=project, workspace=company["ws"], name="Todo", group="unstarted", sequence=1)
    State.objects.create(project=project, workspace=company["ws"], name="Triage", group="triage", is_triage=True)
    urgent = Label.objects.create(project=project, workspace=company["ws"], name="Urgent")
    return {"project": project, "todo": todo, "urgent": urgent, **company}


def url(claims, template=None):
    base = f"/api/teamos/workspaces/harbour/projects/{claims['project'].id}/templates/"
    return f"{base}{template}/" if template else base


SURVEY = {
    "name": "Workshop survey",
    "about": "A survey at a repair workshop",
    "title": "Survey at {workshop_name}",
    "description_html": "<p>Check the car.</p><script>alert(1)</script>",
    "priority": "high",
    "fields": [
        {"label": "Workshop name", "type": "text", "required": True},
        {"label": "Cover", "type": "choice", "options": ["Motor", "Property", "motor"]},
    ],
}


def add(claims, who="head", **changes):
    return client_for(claims[who]).post(url(claims), {**SURVEY, **changes}, format="json")


@pytest.mark.django_db
class TestReading:
    def test_a_member_of_the_project_reads_them_and_what_they_may_choose(self, claims):
        add(claims)
        body = client_for(claims["handler"]).get(url(claims)).json()
        assert body["project"]["identifier"] == "CLM"
        assert body["can_edit"] is False
        assert [t["name"] for t in body["templates"]] == ["Workshop survey"]
        options = body["options"]
        assert [s["name"] for s in options["states"]] == ["Todo"]
        assert [label["name"] for label in options["labels"]] == ["Urgent"]
        # Members and admins of the project can be assigned; its guest cannot.
        assert sorted(p["display_name"] for p in options["people"]) == ["handler", "head"]
        assert {r["name"] for r in options["roles"]} == {"Head of Claims", "Handler", "HR Officer"}
        assert [f["label"] for f in options["fields"]] == ["Cover", "Workshop name"]
        assert body["field_types"] == {"text": "Text", "number": "Number", "date": "Date", "choice": "Choice"}

    def test_someone_outside_the_project_is_refused(self, claims):
        answer = client_for(claims["newcomer"]).get(url(claims))
        assert answer.status_code == 403
        assert answer.json()["error"] == "You are not a member of the Claims project, so you cannot see its templates."

    def test_a_workspace_admin_reads_and_edits_without_being_in_the_project(self, claims):
        body = client_for(claims["admin"]).get(url(claims)).json()
        assert body["can_edit"] is True


@pytest.mark.django_db
class TestAdding:
    def test_a_project_admin_adds_one_with_new_fields(self, claims):
        answer = add(claims)
        assert answer.status_code == 201, answer.json()
        template = answer.json()
        assert template["title"] == "Survey at {workshop_name}"
        assert template["description_html"] == "<p>Check the car.</p>"
        fields = template["fields"]
        assert [(f["key"], f["label"], f["type"], f["required"]) for f in fields] == [
            ("workshop_name", "Workshop name", "text", True),
            ("cover", "Cover", "choice", False),
        ]
        assert [o["label"] for o in fields[1]["options"]] == ["Motor", "Property"]
        row = Audit.objects.get(area="project", action="template_created")
        assert row.summary == 'Added the work item template "Workshop survey" to the Claims project'
        assert row.after["fields"] == [
            {"label": "Workshop name", "type": "text", "required": True},
            {"label": "Cover", "type": "choice", "required": False},
        ]

    def test_another_template_naming_the_same_field_uses_it_and_adds_options(self, claims):
        add(claims)
        answer = add(
            claims,
            name="Home survey",
            title=None,
            fields=[{"label": "cover", "type": "choice", "options": ["Travel"]}, {"label": "Visit", "type": "date"}],
        )
        assert answer.status_code == 201
        assert Field.objects.filter(workspace=claims["ws"], label="Cover").count() == 1
        cover = Field.objects.get(label="Cover")
        assert list(FieldOption.objects.filter(field=cover).values_list("label", flat=True)) == [
            "Motor",
            "Property",
            "Travel",
        ]

    def test_a_member_may_not_add_one(self, claims):
        answer = add(claims, who="handler")
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Only an admin of the Claims project, or of the workspace, adds, changes and removes its templates."
        )

    @pytest.mark.parametrize(
        ("change", "reason"),
        [
            ({"name": "  "}, "The template's name: type it."),
            ({"title": "Survey at {Garage}"}, "The title uses {Garage}, which is not one of this template's fields."),
            ({"priority": "soon"}, "The priority must be one of: urgent, high, medium, low, none."),
            ({"fields": [{"label": "Cover", "type": "choice"}]}, 'The choice field "Cover" needs at least one option.'),
            (
                {"fields": [{"label": "A", "type": "text"}, {"label": "a", "type": "number"}]},
                'Two fields are called "a": each field of a template needs its own name.',
            ),
            (
                {"fields": [{"label": "Size", "type": "colour"}]},
                'The field "Size" has an unknown type: use text, number, date, choice.',
            ),
            ({"is_default": "yes"}, "Default for this project must be true or false."),
        ],
    )
    def test_a_refused_template_says_why(self, claims, change, reason):
        answer = add(claims, **change)
        assert answer.status_code == 400
        assert answer.json()["error"] == reason
        assert not WorkItemTemplate.objects.exists()

    def test_a_field_whose_label_is_taken_by_another_type_is_refused(self, claims):
        add(claims)
        answer = add(claims, name="Other", title=None, fields=[{"label": "Cover", "type": "number"}])
        assert answer.json()["error"] == (
            'This workspace already has a field called "Cover", of the type Choice. Choose that one as it is, '
            "or give the new field another name."
        )

    def test_the_name_is_one_per_project(self, claims):
        add(claims)
        answer = add(claims, name="workshop SURVEY")
        assert answer.status_code == 409
        assert answer.json()["error"] == 'The Claims project already has a template called "workshop SURVEY".'

    def test_assignees_or_a_role_not_both(self, claims):
        answer = add(
            claims,
            assignee_ids=[str(claims["handler"].id)],
            assignee_role_ids=[str(claims["handler_role"].id)],
        )
        assert answer.json()["error"] == "Choose either the assignees or a role whose holder is assigned, not both."

    def test_a_guest_cannot_be_an_assignee(self, claims):
        answer = add(claims, assignee_ids=[str(claims["hr"].id)])
        assert answer.json()["error"] == (
            "Someone chosen can no longer be assigned in this project: reload the page and choose again."
        )

    def test_a_role_rule_names_who_holds_the_role(self, claims):
        template = add(claims, assignee_role_ids=[str(claims["handler_role"].id)], assignee_required=True).json()
        assert template["assignee_roles"] == [
            {
                "id": str(claims["handler_role"].id),
                "name": "Handler",
                "department": "Claims",
                "holders": [{"user_id": str(claims["handler"].id), "name": "Hugo", "in_project": True}],
            }
        ]
        assert template["assignee_allowed"] == [str(claims["handler"].id)]


@pytest.mark.django_db
class TestChangingAndRemoving:
    def test_one_default_per_project(self, claims):
        first = add(claims, is_default=True).json()
        second = add(claims, name="Home survey", title=None, is_default=True).json()
        assert second["is_default"] is True
        assert WorkItemTemplate.objects.get(id=first["id"]).is_default is False

    def test_a_change_keeps_what_it_does_not_name_and_is_audited(self, claims):
        template = add(claims).json()
        answer = client_for(claims["head"]).patch(
            url(claims, template["id"]),
            {"state_id": str(claims["todo"].id), "label_ids": [str(claims["urgent"].id)]},
            format="json",
        )
        assert answer.status_code == 200
        changed = answer.json()
        assert changed["state_id"] == str(claims["todo"].id)
        assert changed["label_ids"] == [str(claims["urgent"].id)]
        assert [f["label"] for f in changed["fields"]] == ["Workshop name", "Cover"]
        assert changed["title"] == "Survey at {workshop_name}"
        row = Audit.objects.get(action="template_changed")
        assert row.summary == 'Changed the work item template "Workshop survey" of the Claims project'
        assert row.before["state_id"] is None
        assert row.after["state_id"] == str(claims["todo"].id)

    def test_a_triage_state_is_not_offered(self, claims):
        template = add(claims).json()
        triage = State.all_state_objects.get(project=claims["project"], name="Triage")
        answer = client_for(claims["head"]).patch(
            url(claims, template["id"]), {"state_id": str(triage.id)}, format="json"
        )
        assert (
            answer.json()["error"]
            == "The state chosen no longer belongs to this project: reload the page and choose again."
        )

    def test_removing_frees_the_name_and_is_audited(self, claims):
        template = add(claims, is_default=True).json()
        answer = client_for(claims["admin"]).delete(url(claims, template["id"]))
        assert answer.json() == {
            "removed": True,
            "message": 'Removed "Workshop survey". New work items no longer offer it.',
        }
        assert Audit.objects.get(action="template_removed").actor_user == claims["admin"]
        assert add(claims).status_code == 201
        again = client_for(claims["admin"]).delete(url(claims, template["id"]))
        assert again.status_code == 404
        assert again.json()["error"] == "This template no longer exists: it may have been removed. Reload the page."

    def test_a_template_of_another_project_is_not_found(self, claims):
        template = add(claims).json()
        other = Project.objects.create(
            name="Other", identifier="OTH", workspace=claims["ws"], created_by=claims["admin"]
        )
        answer = client_for(claims["admin"]).patch(
            f"/api/teamos/workspaces/harbour/projects/{other.id}/templates/{template['id']}/",
            {"name": "X"},
            format="json",
        )
        assert answer.status_code == 404

    def test_a_project_of_another_workspace_is_not_found(self, claims, workspace):
        stranger_project = Project.objects.create(
            name="Elsewhere", identifier="ELS", workspace=workspace, created_by=workspace.owner
        )
        answer = client_for(claims["admin"]).get(
            f"/api/teamos/workspaces/harbour/projects/{stranger_project.id}/templates/"
        )
        assert answer.status_code == 404
        assert answer.json()["error"] == "There is no such project in the Harbour workspace."
