# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""God mode's People page (instance.py): it reads a workspace's departments, levels and roles, and adds a
department, a level or a role there when the one a person needs is missing."""

import pytest

from plane.db.models import Workspace, WorkspaceMember
from plane.teamos.models import Audit, Department, Level, Role

from .harbour import client_for, make_instance_admin, user

PEOPLE = "/api/teamos/instances/people/"
DEPARTMENTS = "/api/teamos/instances/structure/departments/"
LEVELS = "/api/teamos/instances/structure/levels/"
ROLES = "/api/teamos/instances/structure/roles/"


@pytest.fixture
def god(company):
    """Harbour's workspace admin, who is also the instance admin, in God mode."""
    make_instance_admin(company["admin"])
    return client_for(company["admin"])


@pytest.mark.django_db
class TestRead:
    def test_the_levels_come_top_first_with_the_departments_and_roles(self, god, company):
        answer = god.get(PEOPLE).json()
        assert answer["refusal"] is None
        assert [level["name"] for level in answer["levels"]] == ["Manager", "Staff"]
        assert {d["name"] for d in answer["departments"]} == {"Claims", "People"}
        assert {r["name"] for r in answer["roles"]} == {"Head of Claims", "Handler", "HR Officer"}

    def test_an_empty_workspace_has_nothing_yet_and_no_refusal(self, god, company):
        empty = Workspace.objects.create(name="Annex", owner=company["admin"], slug="annex")
        WorkspaceMember.objects.create(workspace=empty, member=company["admin"], role=20)
        answer = god.get(PEOPLE, {"workspace": "annex"}).json()
        assert answer["refusal"] is None
        assert answer["departments"] == answer["levels"] == answer["roles"] == []


@pytest.mark.django_db
class TestAdd:
    def test_a_department_a_level_and_a_role_from_nothing(self, god, company):
        empty = Workspace.objects.create(name="Annex", owner=company["admin"], slug="annex")
        WorkspaceMember.objects.create(workspace=empty, member=company["admin"], role=20)

        department = god.post(DEPARTMENTS, {"workspace": "annex", "name": "Sales"}, format="json")
        assert department.status_code == 201, department.json()
        level = god.post(LEVELS, {"workspace": "annex", "name": "Staff"}, format="json")
        assert level.status_code == 201, level.json()
        role = god.post(
            ROLES,
            {
                "workspace": "annex",
                "name": "Seller",
                "department_id": department.json()["id"],
                "level_id": level.json()["id"],
            },
            format="json",
        )
        assert role.status_code == 201, role.json()

        made = Role.objects.get(id=role.json()["id"])
        assert made.workspace_id == empty.id and made.name == "Seller"
        assert Department.objects.get(id=department.json()["id"]).lead_role_id == made.id
        assert Audit.objects.filter(action__in=["department_added", "level_added", "role_added"]).count() == 3
        assert [r["name"] for r in god.get(PEOPLE, {"workspace": "annex"}).json()["roles"]] == ["Seller"]

    def test_a_new_role_reports_to_one_above_it(self, god, company):
        answer = god.post(
            ROLES,
            {
                "workspace": "harbour",
                "name": "Senior Handler",
                "department_id": str(company["claims"].id),
                "level_id": str(company["staff"].id),
                "reports_to_role_id": str(company["head_role"].id),
            },
            format="json",
        )
        assert answer.status_code == 201, answer.json()
        assert Role.objects.get(id=answer.json()["id"]).reports_to_role_id == company["head_role"].id

    def test_a_name_already_taken_is_refused_with_the_reason(self, god, company):
        answer = god.post(DEPARTMENTS, {"workspace": "harbour", "name": "claims"}, format="json")
        assert answer.status_code == 409
        assert answer.json()["error"] == 'There is already a department called "claims".'

    def test_without_a_workspace_it_says_so(self, god, company):
        answer = god.post(LEVELS, {"name": "Lead"}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == "Choose the workspace."
        assert not Level.objects.filter(name="Lead").exists()

    def test_in_a_workspace_they_are_not_a_member_of_it_is_refused(self, god, company):
        Workspace.objects.create(name="Elsewhere", owner=company["admin"], slug="elsewhere")
        answer = god.post(DEPARTMENTS, {"workspace": "elsewhere", "name": "Sales"}, format="json")
        assert answer.status_code == 403
        assert "not a member of Elsewhere" in answer.json()["error"]
        assert not Department.objects.filter(name="Sales").exists()

    def test_someone_who_is_not_the_instance_admin_is_refused(self, company):
        answer = client_for(company["admin"]).post(
            DEPARTMENTS, {"workspace": "harbour", "name": "Sales"}, format="json"
        )
        assert answer.status_code == 403
        assert not Department.objects.filter(name="Sales").exists()

    def test_an_instance_admin_edits_the_chart_whatever_their_role(self, company):
        # A member of the workspace, outside the chart: the instance admin alone edits it, whatever their role.
        stranger = user("stranger")
        WorkspaceMember.objects.create(workspace=company["ws"], member=stranger, role=15)
        make_instance_admin(stranger)
        answer = client_for(stranger).post(DEPARTMENTS, {"workspace": "harbour", "name": "Sales"}, format="json")
        assert answer.status_code == 201
        assert Department.objects.filter(name="Sales").exists()
