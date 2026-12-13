# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Structure: the checks of a change to the chart (rolemap.py) and the endpoints under
/api/teamos/workspaces/<slug>/structure/ (structure.py)."""

import datetime

import pytest

from plane.db.models import Workspace, WorkspaceMember
from plane.license.models import InstanceAdmin
from plane.teamos.models import Audit, Department, Level, Person, Role
from plane.teamos.permissions import CHART_EDITOR_ONLY
from plane.teamos.rolemap import RoleMap, RuleError, parse_ladder

from .harbour import LONG_AGO, client_for, make_instance_admin, user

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
        assert body["edit_refusal"] == CHART_EDITOR_ONLY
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
            "error": CHART_EDITOR_ONLY,
            "code": "not_allowed",
        }
        outside = client_for(company["newcomer"]).post(URL + "departments/", {"name": "IT"}, format="json")
        assert outside.json()["error"] == CHART_EDITOR_ONLY
        assert not Level.objects.filter(name="Director").exists()

    def test_only_the_instance_admin_changes_it(self, company):
        # A workspace admin, and a role that may manage the company set-up, are refused.
        InstanceAdmin.objects.filter(user=company["hr"]).delete()
        for who in ("admin", "hr"):
            client = client_for(company[who])
            body = client.get(URL).json()
            assert body["can_edit"] is False and body["edit_refusal"] == CHART_EDITOR_ONLY
            role = str(company["handler_role"].id)
            answer = client.patch(f"{URL}roles/{role}/", {"reports_to_role_id": None}, format="json")
            assert answer.status_code == 403 and answer.json() == {"error": CHART_EDITOR_ONLY, "code": "not_allowed"}
        assert Role.objects.get(id=company["handler_role"].id).reports_to_role_id == company["head_role"].id
        # The instance admin edits it whatever their role in the workspace or the chart: Hugo is a member.
        make_instance_admin(company["handler"])
        assert client_for(company["handler"]).get(URL).json()["can_edit"] is True
        # And reads the log of changes (the audit trail), which the Structure page shows them.
        assert client_for(company["handler"]).get("/api/teamos/workspaces/harbour/audit/").status_code == 200


@pytest.mark.django_db
class TestTree:
    def names(self, nodes):
        return [n["name"] for n in nodes]

    def test_every_member_reads_the_tree(self, company):
        answer = client_for(company["handler"]).get(URL + "tree/")
        assert answer.status_code == 200
        tree = answer.json()["tree"]
        assert self.names(tree) == ["Head of Claims"]
        head = tree[0]
        assert head["level"] == {"id": str(company["top"].id), "name": "Manager", "rank": 1}
        assert head["department"] == {"id": str(company["claims"].id), "name": "Claims"}
        assert head["holders"] == [{"id": str(Person.objects.get(full_name="Lena").id), "full_name": "Lena"}]
        assert head["acting_person"] is None
        assert self.names(head["children"]) == ["Handler", "HR Officer"]
        handler = head["children"][0]
        assert [p["full_name"] for p in handler["holders"]] == ["Hugo"] and handler["children"] == []

    def test_the_tree_follows_each_change(self, company):
        hr = client_for(company["hr"])
        handler = f"{URL}roles/{company['handler_role'].id}/"
        assert hr.patch(handler, {"reports_to_role_id": None}, format="json").status_code == 200
        tree = hr.get(URL + "tree/").json()["tree"]
        assert self.names(tree) == ["Head of Claims", "Handler"]
        assert self.names(tree[0]["children"]) == ["HR Officer"]
        head = str(company["head_role"].id)
        assert hr.patch(handler, {"reports_to_role_id": head}, format="json").status_code == 200
        assert self.names(hr.get(URL + "tree/").json()["tree"][0]["children"]) == ["Handler", "HR Officer"]

    def test_only_the_reader_s_own_company(self, company):
        """Someone from another workspace gets nothing of Harbour's, and their own tree has none of its roles."""
        outsider = user("outsider")
        dock = Workspace.objects.create(name="Dock", owner=outsider, slug="dock")
        WorkspaceMember.objects.create(workspace=dock, member=outsider, role=20)
        Role.objects.create(
            workspace=dock,
            department=Department.objects.create(workspace=dock, name="Yard"),
            level=Level.objects.create(workspace=dock, name="Boss", rank=1),
            name="Yard Boss",
        )
        client = client_for(outsider)
        assert client.get(URL + "tree/").status_code == 403
        own = client.get("/api/teamos/workspaces/dock/structure/tree/").json()["tree"]
        assert self.names(own) == ["Yard Boss"] and own[0]["children"] == [] and own[0]["holders"] == []


@pytest.mark.django_db
class TestLevels:
    def test_add_a_level_at_a_position(self, company):
        answer = client_for(company["hr"]).post(URL + "levels/", {"name": " Director ", "position": 1}, format="json")
        assert answer.status_code == 201
        assert [level["name"] for level in answer.json()["structure"]["levels"]] == ["Director", "Manager", "Staff"]
        audit = Audit.objects.get(action="level_added")
        assert audit.summary == 'Added the level "Director" at position 1' and audit.actor_name == "hr"

    def test_a_name_is_used_once(self, company):
        answer = client_for(company["hr"]).post(URL + "levels/", {"name": "staff"}, format="json")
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
        client = client_for(company["hr"])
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
        assert clash.status_code == 409
        assert clash.json()["error"] == 'The company already has a role called "Head of Claims", in "Claims".'

    def test_a_role_moved_out_of_its_department_leads_it_no_more(self, company):
        client = client_for(company["hr"])
        it = client.post(URL + "departments/", {"name": "IT"}, format="json").json()["id"]
        client.patch(URL + f"roles/{company['head_role'].id}/", {"department_id": it}, format="json")
        company["claims"].refresh_from_db()
        assert company["claims"].lead_role_id is None

    def test_retire_a_role_only_when_empty(self, company):
        client = client_for(company["hr"])
        refused = client.delete(URL + f"roles/{company['handler_role'].id}/")
        assert refused.status_code == 409
        assert refused.json()["error"] == (
            "Hugo still hold this role, so it cannot be deleted: deactivate it instead (they keep it, and nobody new "
            "is given it), or move them to another role first."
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
        client = client_for(company["hr"])
        answer = client.post(
            URL + f"departments/{company['people_dept'].id}/merge/",
            {"into_department_id": str(company["claims"].id)},
            format="json",
        )
        assert answer.status_code == 200 and answer.json()["moved"] == 1
        company["people_dept"].refresh_from_db()
        assert company["people_dept"].merged_into_id == company["claims"].id
        assert Role.objects.get(id=company["officer"].id).department_id == company["claims"].id

    def test_a_role_name_is_used_once_in_the_company(self, company):
        # So a merge of departments never brings two roles of one name together.
        answer = client_for(company["hr"]).post(
            URL + "roles/",
            {"name": "handler", "department_id": str(company["people_dept"].id), "level_id": str(company["staff"].id)},
            format="json",
        )
        assert answer.status_code == 409
        assert answer.json()["error"] == 'The company already has a role called "Handler", in "Claims".'
        assert not Role.objects.filter(department=company["people_dept"], name__iexact="handler").exists()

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
