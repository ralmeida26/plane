# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Structure: the checks of a change to the chart (rolemap.py) and the endpoints under
/api/teamos/workspaces/<slug>/structure/ (structure.py)."""

import datetime

import pytest
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember
from plane.teamos.models import Audit, Department, Level, Person, Role
from plane.teamos.rolemap import RoleMap, RuleError, parse_ladder

LONG_AGO = datetime.date(2020, 1, 1)
TODAY = datetime.date(2026, 6, 1)


# ---- the checks, on plain data -----------------------------------------------------------------
def rolemap(roles, people=()):
    """Three levels (1 top, 3 bottom), two departments, and the roles given as (id, level, reports to)."""
    levels = [{"id": f"L{n}", "name": f"Level {n}", "rank": n} for n in (1, 2, 3)]
    departments = [
        {"id": "D1", "name": "Claims", "lead_role_id": None},
        {"id": "D2", "name": "People", "lead_role_id": None},
    ]
    rows = [
        {"id": rid, "name": rid.title(), "department_id": "D1", "level_id": level, "reports_to_role_id": above}
        for rid, level, above in roles
    ]
    return RoleMap(levels, departments, rows, list(people), TODAY)


CHART = [("head", "L1", None), ("manager", "L2", "head"), ("handler", "L3", "manager")]


class TestChecks:
    def test_a_role_reports_to_a_higher_level(self):
        rm = rolemap(CHART)
        rm.check_reports_to(None, "L3", "manager")
        with pytest.raises(RuleError, match='"Manager" is on "Level 2", which is not above "Level 2"'):
            rm.check_reports_to(None, "L2", "manager")

    def test_a_role_cannot_report_to_itself_or_below_it(self):
        rm = rolemap(CHART)
        with pytest.raises(RuleError, match="cannot report to itself"):
            rm.check_reports_to("head", "L1", "head")
        with pytest.raises(RuleError, match='cannot report to a role below it: "Handler"'):
            rm.check_reports_to("head", "L1", "handler")

    def test_a_retired_level_or_role_is_named(self):
        rm = rolemap(CHART)
        with pytest.raises(RuleError, match="The level does not exist"):
            rm.check_reports_to(None, "L9", None)
        with pytest.raises(RuleError, match="The role it reports to does not exist"):
            rm.check_reports_to(None, "L3", "gone")

    def test_a_role_stays_above_its_reports(self):
        rm = rolemap(CHART)
        rm.check_level_of_role("manager", "L1")
        with pytest.raises(RuleError, match='"Handler" reports to this role and is on "Level 3"'):
            rm.check_level_of_role("manager", "L3")

    def test_a_new_order_keeps_every_role_below_the_one_it_reports_to(self):
        rm = rolemap(CHART)
        rm.check_level_order(["L1", "L2", "L3"])
        with pytest.raises(RuleError, match="every level exactly once"):
            rm.check_level_order(["L1", "L2"])
        with pytest.raises(RuleError, match='"Manager" reports to "Head": in this order "Level 1" would no longer'):
            rm.check_level_order(["L2", "L1", "L3"])

    def test_a_role_is_retired_only_when_empty(self):
        person = {"id": "P1", "full_name": "Hugo", "role_id": "handler", "start_date": LONG_AGO, "end_date": None}
        rm = rolemap(CHART, [person])
        with pytest.raises(RuleError, match="Hugo still hold this role"):
            rm.check_retire_role("handler")
        with pytest.raises(RuleError, match='Other roles still report to this role \\("Handler"\\)'):
            rm.check_retire_role("manager")
        upcoming = {**person, "start_date": TODAY + datetime.timedelta(days=3)}
        with pytest.raises(RuleError, match="due to start in this role"):
            rolemap(CHART, [upcoming]).check_retire_role("handler")

    def test_a_level_or_department_is_retired_only_without_roles(self):
        rm = rolemap(CHART)
        with pytest.raises(RuleError, match='1 role is still on this level \\("Manager"\\)'):
            rm.check_retire_level("L2")
        with pytest.raises(RuleError, match="3 roles still belong to this department"):
            rm.check_retire_department("D1")
        rm.check_retire_department("D2")

    def test_the_ladder_line(self):
        assert parse_ladder("CEO > VP → AVP -> Senior manager, Staff\nIntern > vp") == [
            "CEO",
            "VP",
            "AVP",
            "Senior manager",
            "Staff",
            "Intern",
        ]
        assert parse_ladder(" > , ") == []


# ---- the endpoints -----------------------------------------------------------------------------
def user(name):
    return User.objects.create(email=f"{name}@example.com", username=name, first_name=name.title())


def client_for(someone):
    client = APIClient()
    client.force_authenticate(user=someone)
    return client


@pytest.fixture
def company(db, create_user):
    """Harbour: a head of claims over a handler, an HR officer who may edit the chart, and a member who
    is not in the chart."""
    ws = Workspace.objects.create(name="Harbour", owner=create_user, slug="harbour")
    people = {name: user(name) for name in ("head", "handler", "hr", "newcomer")}
    WorkspaceMember.objects.create(workspace=ws, member=create_user, role=20)
    for name in people:
        WorkspaceMember.objects.create(workspace=ws, member=people[name], role=15)
    top = Level.objects.create(workspace=ws, name="Manager", rank=1)
    staff = Level.objects.create(workspace=ws, name="Staff", rank=2)
    claims = Department.objects.create(workspace=ws, name="Claims")
    hr_dept = Department.objects.create(workspace=ws, name="People")
    head = Role.objects.create(workspace=ws, department=claims, level=top, name="Head of Claims")
    handler = Role.objects.create(workspace=ws, department=claims, level=staff, name="Handler", reports_to_role=head)
    officer = Role.objects.create(
        workspace=ws, department=hr_dept, level=staff, name="HR Officer", reports_to_role=head, can_edit_chart=True
    )
    claims.lead_role = head
    claims.save()
    hr_dept.lead_role = officer
    hr_dept.save()
    Person.objects.create(workspace=ws, full_name="Lena", role=head, user=people["head"], start_date=LONG_AGO)
    Person.objects.create(workspace=ws, full_name="Hugo", role=handler, user=people["handler"], start_date=LONG_AGO)
    Person.objects.create(workspace=ws, full_name="Harper", role=officer, user=people["hr"], start_date=LONG_AGO)
    return {
        "ws": ws,
        "admin": create_user,
        "top": top,
        "staff": staff,
        "claims": claims,
        "people_dept": hr_dept,
        "head_role": head,
        "handler_role": handler,
        "officer": officer,
        **people,
    }


URL = "/api/teamos/workspaces/harbour/structure/"


@pytest.mark.django_db
class TestReading:
    def test_every_member_reads_the_structure(self, company):
        answer = client_for(company["handler"]).get(URL)
        assert answer.status_code == 200
        body = answer.json()
        assert [level["name"] for level in body["levels"]] == ["Manager", "Staff"]
        assert [d["name"] for d in body["departments"]] == ["Claims", "People"]
        assert body["can_edit"] is False
        assert body["edit_refusal"] == "You may not edit the org chart: your role, Handler, does not allow it."
        claims = body["departments"][0]
        assert claims["lead_person"]["full_name"] == "Lena" and claims["member_count"] == 2
        assert body["departments"][1]["path"] == ["Claims", "People"]
        officer = next(r for r in body["roles"] if r["name"] == "HR Officer")
        assert officer["settings"]["can_edit_chart"] is True and officer["sources"]["can_edit_chart"] == "role"
        assert officer["holders"] == [{"id": str(Person.objects.get(full_name="Harper").id), "full_name": "Harper"}]
        head = next(r for r in body["roles"] if r["name"] == "Head of Claims")
        assert head["is_lead"] and head["leads_others"] and head["permissions"]["visibility_scope"] == "all"

    def test_an_editor_is_told_they_may_edit(self, company):
        body = client_for(company["hr"]).get(URL).json()
        assert body["can_edit"] is True and body["edit_refusal"] is None

    def test_a_change_is_refused_with_the_reason(self, company):
        answer = client_for(company["handler"]).post(URL + "levels/", {"name": "Director"}, format="json")
        assert answer.status_code == 403
        assert answer.json() == {
            "error": "You may not edit the org chart: your role, Handler, does not allow it.",
            "code": "not_allowed",
        }
        outside = client_for(company["newcomer"]).post(URL + "departments/", {"name": "IT"}, format="json")
        assert outside.json()["error"] == "You may not edit the org chart: you are not in this workspace's org chart."
        assert not Level.objects.filter(name="Director").exists()


@pytest.mark.django_db
class TestLevels:
    def test_add_a_level_at_a_position(self, company):
        answer = client_for(company["hr"]).post(URL + "levels/", {"name": " Director ", "position": 1}, format="json")
        assert answer.status_code == 201
        assert [level["name"] for level in answer.json()["structure"]["levels"]] == ["Director", "Manager", "Staff"]
        audit = Audit.objects.get(action="level_added")
        assert audit.summary == 'Added the level "Director" at position 1' and audit.actor_name == "hr"

    def test_a_name_is_used_once(self, company):
        answer = client_for(company["admin"]).post(URL + "levels/", {"name": "staff"}, format="json")
        assert answer.status_code == 409
        assert answer.json() == {
            "error": 'There is already a level called "staff".',
            "code": "conflict",
            "fields": {"name": 'There is already a level called "staff".'},
        }

    def test_an_empty_name_is_refused(self, company):
        answer = client_for(company["hr"]).post(URL + "levels/", {"name": "  "}, format="json")
        assert answer.status_code == 400 and answer.json()["fields"] == {"name": "Type a name for the level."}

    def test_change_its_settings(self, company):
        staff = company["staff"]
        client = client_for(company["hr"])
        answer = client.patch(
            URL + f"levels/{staff.id}/",
            {
                "can_create_projects": False,
                "assign_scope": "named",
                "assign_departments": [str(company["people_dept"].id)],
            },
            format="json",
        )
        assert answer.status_code == 200
        level = next(level for level in answer.json()["structure"]["levels"] if level["name"] == "Staff")
        assert level["settings"]["can_create_projects"] is False
        assert level["settings"]["assign_departments"] == [str(company["people_dept"].id)]
        handler = next(r for r in answer.json()["structure"]["roles"] if r["name"] == "Handler")
        assert (
            handler["permissions"]["can_create_projects"] is False
            and handler["sources"]["can_create_projects"] == "level"
        )
        assert Audit.objects.get(action="level_changed").summary == (
            'Changed the level "Staff": Create projects, Assigns to, Named departments'
        )
        bad = client.patch(URL + f"levels/{staff.id}/", {"visibility_scope": "everyone"}, format="json")
        assert bad.status_code == 400 and bad.json()["error"].startswith("Sees must be one of self, own, below, all")

    def test_retire_one_only_without_roles(self, company):
        client = client_for(company["hr"])
        refused = client.delete(URL + f"levels/{company['top'].id}/")
        assert refused.status_code == 409
        assert refused.json() == {
            "error": '1 role is still on this level ("Head of Claims"): move them to another level first.',
            "code": "breaks_the_chart",
        }
        spare = client.post(URL + "levels/", {"name": "Intern"}, format="json").json()["id"]
        assert client.delete(URL + f"levels/{spare}/").status_code == 200
        assert Level.objects.get(id=spare).retired_at is not None
        # The name is free again.
        assert client.post(URL + "levels/", {"name": "Intern"}, format="json").status_code == 201

    def test_put_them_in_a_new_order(self, company):
        client = client_for(company["hr"])
        intern = client.post(URL + "levels/", {"name": "Intern", "position": 1}, format="json").json()["id"]
        order = [str(company["top"].id), str(company["staff"].id), intern]
        answer = client.post(URL + "levels/order/", {"order": order}, format="json")
        assert [level["name"] for level in answer.json()["structure"]["levels"]] == ["Manager", "Staff", "Intern"]
        refused = client.post(URL + "levels/order/", {"order": [order[1], order[0], order[2]]}, format="json")
        assert refused.status_code == 409
        assert refused.json()["error"].startswith('"Handler" reports to "Head of Claims": in this order')

    def test_type_the_ladder(self, company):
        client = client_for(company["hr"])
        answer = client.post(URL + "levels/ladder/", {"line": "Director > Manager > Staff > Intern"}, format="json")
        assert answer.json()["added"] == ["Director", "Intern"]
        # The line named every level, so it is the order too.
        assert [level["name"] for level in answer.json()["structure"]["levels"]] == [
            "Director",
            "Manager",
            "Staff",
            "Intern",
        ]
        assert client.post(URL + "levels/ladder/", {"line": " > "}, format="json").status_code == 400


@pytest.mark.django_db
class TestDepartmentsAndRoles:
    def test_the_first_role_of_a_department_leads_it(self, company):
        client = client_for(company["hr"])
        it = client.post(URL + "departments/", {"name": "IT"}, format="json").json()["id"]
        answer = client.post(
            URL + "roles/",
            {"name": "IT Lead", "department_id": it, "level_id": str(company["top"].id)},
            format="json",
        )
        assert answer.status_code == 201
        department = next(d for d in answer.json()["structure"]["departments"] if d["name"] == "IT")
        assert department["lead_role_id"] == answer.json()["id"]
        assert Audit.objects.get(action="role_added").summary == (
            'Added the role "IT Lead" in "IT" on the level "Manager", reporting to no one (its lead role)'
        )

    def test_a_role_reports_to_a_higher_level(self, company):
        answer = client_for(company["hr"]).post(
            URL + "roles/",
            {
                "name": "Senior Handler",
                "department_id": str(company["claims"].id),
                "level_id": str(company["staff"].id),
                "reports_to_role_id": str(company["handler_role"].id),
            },
            format="json",
        )
        assert answer.status_code == 409
        assert answer.json()["error"] == (
            'A role may only report to a role on a higher level: "Handler" is on "Staff", which is not above "Staff".'
        )
        assert not Role.objects.filter(name="Senior Handler").exists()

    def test_change_a_role(self, company):
        client = client_for(company["admin"])
        answer = client.patch(
            URL + f"roles/{company['handler_role'].id}/",
            {"name": "Claims Handler", "can_assign": True, "make_lead": True},
            format="json",
        )
        assert answer.status_code == 200
        role = next(r for r in answer.json()["structure"]["roles"] if r["id"] == str(company["handler_role"].id))
        assert role["name"] == "Claims Handler" and role["is_lead"] and role["sources"]["can_assign"] == "role"
        assert Audit.objects.get(action="role_changed").summary == (
            'Changed the role "Handler": name, Assign work; made it the lead role'
        )
        clash = client.patch(URL + f"roles/{company['handler_role'].id}/", {"name": "head of claims"}, format="json")
        assert (
            clash.status_code == 409 and clash.json()["error"] == '"Claims" already has a role called "head of claims".'
        )

    def test_a_role_moved_out_of_its_department_leads_it_no_more(self, company):
        client = client_for(company["admin"])
        it = client.post(URL + "departments/", {"name": "IT"}, format="json").json()["id"]
        client.patch(URL + f"roles/{company['head_role'].id}/", {"department_id": it}, format="json")
        company["claims"].refresh_from_db()
        assert company["claims"].lead_role_id is None

    def test_retire_a_role_only_when_empty(self, company):
        client = client_for(company["hr"])
        refused = client.delete(URL + f"roles/{company['handler_role'].id}/")
        assert refused.status_code == 409
        assert (
            refused.json()["error"] == "Hugo still hold this role: move them to another role, or give them an end date."
        )
        Person.objects.filter(full_name="Hugo").update(end_date=datetime.date(2021, 1, 1))
        assert client.delete(URL + f"roles/{company['handler_role'].id}/").status_code == 200
        assert Role.objects.get(id=company["handler_role"].id).retired_at is not None

    def test_lead_role_and_rename(self, company):
        client = client_for(company["hr"])
        claims = company["claims"].id
        refused = client.patch(
            URL + f"departments/{claims}/", {"lead_role_id": str(company["officer"].id)}, format="json"
        )
        assert refused.status_code == 400
        assert refused.json()["fields"] == {"lead_role_id": "A department's lead role must be one of its own roles."}
        answer = client.patch(
            URL + f"departments/{claims}/", {"name": "Claims Handling", "lead_role_id": None}, format="json"
        )
        claims_row = next(d for d in answer.json()["structure"]["departments"] if d["id"] == str(claims))
        assert claims_row["name"] == "Claims Handling" and claims_row["lead_role_id"] is None
        assert Audit.objects.get(action="department_changed").summary == (
            'Changed the department "Claims": renamed it "Claims Handling"; took its lead role away'
        )

    def test_retire_a_department_only_without_roles(self, company):
        client = client_for(company["hr"])
        refused = client.delete(URL + f"departments/{company['claims'].id}/")
        assert refused.status_code == 409 and "2 roles still belong to this department" in refused.json()["error"]
        empty = client.post(URL + "departments/", {"name": "Legal"}, format="json").json()["id"]
        assert client.delete(URL + f"departments/{empty}/").status_code == 200

    def test_merge_a_department_into_another(self, company):
        client = client_for(company["admin"])
        answer = client.post(
            URL + f"departments/{company['people_dept'].id}/merge/",
            {"into_department_id": str(company["claims"].id)},
            format="json",
        )
        assert answer.status_code == 200 and answer.json()["moved"] == 1
        company["people_dept"].refresh_from_db()
        assert company["people_dept"].merged_into_id == company["claims"].id
        assert Role.objects.get(id=company["officer"].id).department_id == company["claims"].id

    def test_a_merge_with_a_name_clash_changes_nothing(self, company):
        client = client_for(company["admin"])
        Role.objects.create(
            workspace=company["ws"], department=company["people_dept"], level=company["staff"], name="Handler"
        )
        answer = client.post(
            URL + f"departments/{company['people_dept'].id}/merge/",
            {"into_department_id": str(company["claims"].id)},
            format="json",
        )
        assert answer.status_code == 409
        assert answer.json()["error"] == '"Claims" already has a role called "Handler": rename one of them first.'
        company["people_dept"].refresh_from_db()
        assert company["people_dept"].retired_at is None

    def test_split_roles_into_a_new_department(self, company):
        client = client_for(company["hr"])
        handler = str(company["handler_role"].id)
        answer = client.post(
            URL + f"departments/{company['claims'].id}/split/",
            {"name": "Claims Desk", "role_ids": [handler], "lead_role_id": handler},
            format="json",
        )
        assert answer.status_code == 201 and answer.json()["moved"] == 1
        desk = next(d for d in answer.json()["structure"]["departments"] if d["name"] == "Claims Desk")
        assert desk["lead_role_id"] == handler and desk["path"] == ["Claims", "Claims Desk"]
        refused = client.post(
            URL + f"departments/{company['claims'].id}/split/",
            {"name": "Elsewhere", "role_ids": [str(company["officer"].id)]},
            format="json",
        )
        assert refused.json()["fields"] == {"role_ids": 'Every role to move must belong to "Claims".'}

    def test_an_unknown_id_is_not_found(self, company):
        answer = client_for(company["hr"]).delete(URL + "roles/00000000-0000-0000-0000-000000000000/")
        assert answer.status_code == 404
        assert answer.json()["error"] == "This role does not exist, or it has been retired."
