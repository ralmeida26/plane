# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Who may do what in a workspace: Plane's role, the role map read from the database, and the
/api/teamos/workspaces/<slug>/me/ endpoint."""

import datetime

import pytest
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember
from plane.teamos.models import Department, Level, Person, Role
from plane.teamos.errors import TeamosError
from plane.teamos.permissions import NOT_A_MEMBER, Access

LONG_AGO = datetime.date(2020, 1, 1)


def user(name):
    return User.objects.create(email=f"{name}@example.com", username=name, first_name=name.title())


def client_for(someone):
    client = APIClient()
    client.force_authenticate(user=someone)
    return client


@pytest.fixture
def company(db, create_user):
    """A workspace with an admin, a lead and a handler in the chart, a member who is not, a guest, and
    someone from outside."""
    ws = Workspace.objects.create(name="Harbour", owner=create_user, slug="harbour")
    people = {name: user(name) for name in ("lead", "handler", "newcomer", "guest", "outsider")}
    WorkspaceMember.objects.create(workspace=ws, member=create_user, role=20)
    for name in ("lead", "handler", "newcomer"):
        WorkspaceMember.objects.create(workspace=ws, member=people[name], role=15)
    WorkspaceMember.objects.create(workspace=ws, member=people["guest"], role=5)
    top = Level.objects.create(workspace=ws, name="Manager", rank=1)
    staff = Level.objects.create(workspace=ws, name="Staff", rank=2)
    claims = Department.objects.create(workspace=ws, name="Claims")
    surveys = Department.objects.create(workspace=ws, name="Surveys")
    head = Role.objects.create(workspace=ws, department=claims, level=top, name="Head of Claims")
    handler = Role.objects.create(workspace=ws, department=claims, level=staff, name="Handler", reports_to_role=head)
    claims.lead_role = head
    claims.save()
    Person.objects.create(workspace=ws, full_name="Lena", role=head, user=people["lead"], start_date=LONG_AGO)
    Person.objects.create(workspace=ws, full_name="Hugo", role=handler, user=people["handler"], start_date=LONG_AGO)
    return {"ws": ws, "admin": create_user, "claims": claims, "surveys": surveys, "head": head, **people}


@pytest.mark.django_db
class TestAccess:
    def test_an_admin_may_do_everything(self, company):
        access = Access.of(company["admin"], "harbour")
        assert access.is_admin and access.can("can_edit_chart")
        assert access.refusal("can_edit_chart") is None

    def test_a_lead_gets_what_the_role_map_gives(self, company):
        access = Access.of(company["lead"], "harbour")
        assert access.person["full_name"] == "Lena"
        assert access.can("can_assign") and not access.can("can_edit_chart")

    def test_a_refusal_names_the_role(self, company):
        access = Access.of(company["handler"], "harbour")
        assert access.refusal("can_assign") == "You may not assign work: your role, Handler, does not allow it."

    def test_a_member_outside_the_chart_is_told_so(self, company):
        access = Access.of(company["newcomer"], "harbour")
        assert access.person is None
        assert access.refusal("can_reassign") == "You may not reassign work: you are not in this workspace's org chart."

    def test_a_person_who_has_left_is_out_of_the_chart(self, company):
        Person.objects.filter(full_name="Hugo").update(end_date=datetime.date(2021, 1, 1))
        assert Access.of(company["handler"], "harbour").person is None

    def test_no_access_outside_the_workspace(self, company):
        assert Access.of(company["outsider"], "harbour") is None
        assert Access.of(company["lead"], "no-such-workspace") is None
        WorkspaceMember.objects.filter(member=company["handler"]).update(is_active=False)
        assert Access.of(company["handler"], "harbour") is None

    def test_named_departments_come_from_the_join_table(self, company):
        head = company["head"]
        head.assign_scope = "named"
        head.save()
        head.assign_departments.add(company["surveys"])
        access = Access.of(company["lead"], "harbour")
        assert access.as_dict()["assignable_departments"] == [company["claims"].id, company["surveys"].id]


@pytest.mark.django_db
class TestMyAccessEndpoint:
    url = "/api/teamos/workspaces/harbour/me/"

    @pytest.mark.contract
    def test_a_member_reads_what_they_may_do(self, company):
        response = client_for(company["handler"]).get(self.url)
        assert response.status_code == 200
        body = response.json()
        assert body["plane_role"] == "member"
        assert body["person"]["role"]["name"] == "Handler"
        assert body["person"]["department"]["name"] == "Claims"
        assert body["permissions"]["can_assign"] is False
        assert body["sources"]["can_assign"] == "auto"
        assert body["visible_departments"] == []

    @pytest.mark.contract
    def test_an_admin_and_a_guest(self, company):
        admin = client_for(company["admin"]).get(self.url).json()
        assert admin["plane_role"] == "admin" and admin["visible_departments"] is None
        guest = client_for(company["guest"]).get(self.url).json()
        assert guest["plane_role"] == "guest" and guest["person"] is None

    @pytest.mark.contract
    def test_someone_from_outside_is_refused_with_the_reason(self, company):
        for url in (self.url, "/api/teamos/workspaces/no-such-workspace/me/"):
            response = client_for(company["outsider"]).get(url)
            assert response.status_code == 403
            assert response.json() == {"error": NOT_A_MEMBER, "code": "not_a_member"}

    @pytest.mark.contract
    def test_signed_out_is_refused(self, company):
        response = APIClient().get(self.url)
        assert response.status_code == 401
        assert response.json() == {"error": "Sign in to Plane first.", "code": "not_authenticated"}

    def test_require_refuses_with_the_reason(self, company):
        with pytest.raises(TeamosError) as refused:
            Access.of(company["handler"], "harbour").require("can_assign")
        assert refused.value.status_code == 403 and refused.value.get_codes() == "not_allowed"
        assert str(refused.value.detail) == "You may not assign work: your role, Handler, does not allow it."
        Access.of(company["lead"], "harbour").require("can_assign")
