# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What the org chart and a template say about creating (create_rules.py), checked in Plane's own create views:
the web app's, a draft's move to a project, and the public API's."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import APIToken, Issue, Project
from plane.teamos.models import FieldValue

from .harbour import client_for
from .test_work_item_templates import add

REQUIRED = [{"label": "Workshop name", "type": "text", "required": True}]


def create(claims, who="handler", **body):
    return client_for(claims[who]).post(
        f"/api/workspaces/harbour/projects/{claims['project'].id}/issues/",
        {"name": "A work item", **body},
        format="json",
    )


def template(claims, **changes):
    answer = add(claims, title=None, **{"fields": REQUIRED, **changes})
    assert answer.status_code == 201, answer.json()
    return answer.json()


def api_client(claims, who):
    token = APIToken.objects.create(user=claims[who], label="test", user_type=0)
    client = APIClient()
    client.credentials(HTTP_X_API_KEY=token.token)
    return client


@pytest.mark.django_db
class TestRequiredFields:
    def test_a_required_field_left_empty_is_refused(self, claims):
        survey = template(claims)
        answer = create(claims, teamos={"template_id": survey["id"], "values": {"workshop_name": "  "}})
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'Work item not created: the Claims template "Workshop survey" requires "Workshop name". Fill it in the '
            "create form."
        )
        assert answer.json()["error_code"] == "TEMPLATE_RULES"
        assert answer.json()["missing"] == ["Workshop name"]
        assert not Issue.objects.exists()

    def test_a_quick_add_meets_the_default_templates_rules(self, claims):
        template(claims, is_default=True)
        assert create(claims).status_code == 400
        answer = create(claims, teamos={"values": {"workshop_name": "Harbour"}})
        assert answer.status_code == 201, answer.json()

    def test_with_its_value_it_is_created(self, claims):
        survey = template(claims)
        answer = create(claims, teamos={"template_id": survey["id"], "values": {"workshop_name": "Harbour"}})
        assert answer.status_code == 201


@pytest.mark.django_db
class TestAssigneeRule:
    def rule(self, claims, required=True):
        return template(
            claims, fields=[], assignee_role_ids=[str(claims["handler_role"].id)], assignee_required=required
        )

    def test_the_holder_of_the_role_must_be_assigned(self, claims):
        survey = self.rule(claims)
        answer = create(claims, teamos={"template_id": survey["id"]})
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'Work item not created: the Claims template "Workshop survey" says a new work item must be assigned to '
            "the Handler (Hugo)."
        )
        made = create(claims, teamos={"template_id": survey["id"]}, assignee_ids=[str(claims["handler"].id)])
        assert made.status_code == 201, made.json()

    def test_only_the_holder_may_be_assigned(self, claims):
        survey = self.rule(claims, required=False)
        answer = create(claims, teamos={"template_id": survey["id"]}, assignee_ids=[str(claims["head"].id)])
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'Work item not created: the Claims template "Workshop survey" says a new work item must be assigned to '
            "the Handler (Hugo) only, and Head does not hold that role."
        )
        assert create(claims, teamos={"template_id": survey["id"]}).status_code == 201

    def test_a_required_field_and_the_rule_are_said_together(self, claims):
        survey = template(claims, assignee_role_ids=[str(claims["handler_role"].id)], assignee_required=True)
        answer = create(claims, teamos={"template_id": survey["id"]})
        assert answer.json()["error"] == (
            'Work item not created: the Claims template "Workshop survey" requires "Workshop name". Fill it in the '
            "create form. It must also be assigned to the Handler (Hugo)."
        )

    def test_without_a_role_an_assignee_may_be_required(self, claims):
        survey = template(claims, fields=[], assignee_required=True)
        answer = create(claims, teamos={"template_id": survey["id"]})
        assert answer.json()["error"] == (
            'Work item not created: the Claims template "Workshop survey" says a new work item must be assigned to '
            "somebody."
        )
        made = create(claims, teamos={"template_id": survey["id"]}, assignee_ids=[str(claims["head"].id)])
        assert made.status_code == 201


@pytest.mark.django_db
class TestTheOrgChart:
    def test_a_role_that_may_not_create_tickets_is_refused(self, claims):
        claims["handler_role"].can_create_tickets = False
        claims["handler_role"].save()
        answer = create(claims)
        assert answer.status_code == 403
        assert answer.json() == {
            "error": "Work item not created: you may not create tickets: your role, Handler, does not allow it.",
            "error_code": "MAY_NOT_CREATE",
        }
        assert create(claims, who="head").status_code == 201

    def test_a_role_that_may_not_create_projects_is_refused(self, claims):
        claims["handler_role"].can_create_projects = False
        claims["handler_role"].save()
        answer = client_for(claims["handler"]).post(
            "/api/workspaces/harbour/projects/", {"name": "Motor", "identifier": "MOT"}, format="json"
        )
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Project not created: you may not create projects: your role, Handler, does not allow it."
        )
        assert not Project.objects.filter(identifier="MOT").exists()

    def test_a_workspace_admin_always_may(self, claims):
        claims["officer"].can_create_projects = False
        claims["officer"].save()
        answer = client_for(claims["admin"]).post(
            "/api/workspaces/harbour/projects/", {"name": "Motor", "identifier": "MOT"}, format="json"
        )
        assert answer.status_code == 201, answer.json()


@pytest.mark.django_db
class TestOtherCreateViews:
    def test_moving_a_draft_keeps_its_values_and_meets_the_rules(self, claims):
        survey = template(claims, is_default=True)
        draft = client_for(claims["handler"]).post(
            "/api/workspaces/harbour/draft-issues/",
            {"name": "A draft", "project_id": str(claims["project"].id)},
            format="json",
        )
        assert draft.status_code == 201, draft.json()
        url = f"/api/workspaces/harbour/draft-to-issue/{draft.json()['id']}/"
        refused = client_for(claims["handler"]).post(url, {"name": "A draft"}, format="json")
        assert refused.status_code == 400
        assert 'requires "Workshop name"' in refused.json()["error"]
        moved = client_for(claims["handler"]).post(
            url,
            {"name": "A draft", "teamos": {"template_id": survey["id"], "values": {"workshop_name": "Quay"}}},
            format="json",
        )
        assert moved.status_code == 201, moved.json()
        assert FieldValue.objects.get(issue_id=moved.json()["id"]).value_text == "Quay"

    def test_the_public_api_meets_the_rules_and_keeps_the_values(self, claims):
        survey = template(claims, assignee_role_ids=[str(claims["handler_role"].id)], assignee_required=True)
        client = api_client(claims, "handler")
        url = f"/api/v1/workspaces/harbour/projects/{claims['project'].id}/work-items/"
        refused = client.post(
            url,
            {
                "name": "From the API",
                "assignees": [str(claims["head"].id)],
                "teamos": {"template_id": survey["id"], "values": {"workshop_name": "Pier"}},
            },
            format="json",
        )
        assert refused.status_code == 400
        assert refused.json()["error"].endswith("and Head does not hold that role.")
        made = client.post(
            url,
            {
                "name": "From the API",
                "assignees": [str(claims["handler"].id)],
                "teamos": {"template_id": survey["id"], "values": {"workshop_name": "Pier"}},
            },
            format="json",
        )
        assert made.status_code == 201, made.json()
        assert FieldValue.objects.get(issue_id=made.json()["id"]).value_text == "Pier"

    def test_the_public_api_refuses_a_project_when_the_chart_says_no(self, claims):
        claims["handler_role"].can_create_projects = False
        claims["handler_role"].save()
        answer = api_client(claims, "handler").post(
            "/api/v1/workspaces/harbour/projects/", {"name": "Motor", "identifier": "MOT"}, format="json"
        )
        assert answer.status_code == 403
        assert answer.json()["error_code"] == "MAY_NOT_CREATE"
