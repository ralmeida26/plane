# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The role map, with no database. The rules that read positions in the chart run on two companies
of different shapes (ADR 0006): what holds for one must hold for the other."""

import datetime
import uuid

import pytest

from plane.teamos.rolemap import ALL_PERMISSIONS, NO_PERMISSIONS, RoleMap

pytestmark = pytest.mark.unit

TODAY = datetime.date(2027, 3, 1)
LONG_AGO = datetime.date(2020, 1, 1)


def build(levels, departments, roles, people, **overrides):
    """A RoleMap from short descriptions.

    levels: names, top first. departments: {name: lead role}. roles: {name: (department, level,
    reports to)}. people: {name: role}. overrides: {role name: {column: value}}.
    """
    ids = {}

    def key(name):
        return ids.setdefault(name, uuid.uuid4())

    level_rows = [{"id": key(n), "name": n, "rank": i + 1, "assign_departments": None} for i, n in enumerate(levels)]
    dept_rows = [{"id": key(n), "name": n, "lead_role_id": key(lead)} for n, lead in departments.items()]
    role_rows = []
    for name, (dept, level, above) in roles.items():
        row = {
            "id": key(name),
            "name": name,
            "department_id": key(dept),
            "level_id": key(level),
            "reports_to_role_id": key(above) if above else None,
            "acting_person_id": None,
            "assign_departments": None,
        }
        row.update(overrides.get(name, {}))
        role_rows.append(row)
    person_rows = [
        {"id": key(n), "user_id": key("user:" + n), "full_name": n, "role_id": key(role), "start_date": LONG_AGO}
        for n, role in people.items()
    ]
    return RoleMap(level_rows, dept_rows, role_rows, person_rows, TODAY), ids


# Two companies. Each names its top role, a lead below it, and someone who leads nobody.
CLAIMS = {
    "levels": ["Executive", "Manager", "Staff"],
    "departments": {"Claims": "Head of Claims", "Surveys": "Survey Lead"},
    "roles": {
        "Head of Claims": ("Claims", "Executive", None),
        "Survey Lead": ("Surveys", "Manager", "Head of Claims"),
        "Claims Handler": ("Claims", "Staff", "Head of Claims"),
        "Surveyor": ("Surveys", "Staff", "Survey Lead"),
    },
    "people": {"Ana": "Head of Claims", "Ben": "Survey Lead", "Cai": "Claims Handler", "Dee": "Surveyor"},
    "top": "Ana",
    "lead": "Ben",
    "individual": "Dee",
}
IT_DESK = {
    "levels": ["Director", "Team lead", "Engineer", "Apprentice"],
    "departments": {"IT": "IT Director", "Service desk": "Desk Lead", "Networks": "Network Lead"},
    "roles": {
        "IT Director": ("IT", "Director", None),
        "Desk Lead": ("Service desk", "Team lead", "IT Director"),
        "Network Lead": ("Networks", "Team lead", "IT Director"),
        "Desk Engineer": ("Service desk", "Engineer", "Desk Lead"),
        "Apprentice": ("Service desk", "Apprentice", "Desk Engineer"),
    },
    "people": {
        "Eli": "IT Director",
        "Fay": "Desk Lead",
        "Gus": "Network Lead",
        "Hal": "Desk Engineer",
        "Ivy": "Apprentice",
    },
    "top": "Eli",
    "lead": "Fay",
    "individual": "Ivy",
}


def company_map(company, **overrides):
    return build(company["levels"], company["departments"], company["roles"], company["people"], **overrides)


@pytest.fixture(params=[CLAIMS, IT_DESK], ids=["claims", "it-desk"])
def company(request):
    return request.param


def person(rolemap, ids, name):
    return rolemap.people[ids[name]]


def test_the_top_of_the_chart_sees_and_assigns_everywhere(company):
    rolemap, ids = company_map(company)
    top = person(rolemap, ids, company["top"])
    values, sources = rolemap.permissions(top)
    assert values["can_assign"] and values["visibility_scope"] == "all"
    assert set(sources.values()) == {"auto"}
    assert rolemap.visible_department_ids(top) is None
    assert rolemap.assignable_department_ids(top) is None


def test_a_lead_sees_their_team_and_the_teams_below(company):
    rolemap, ids = company_map(company)
    lead = person(rolemap, ids, company["lead"])
    own = rolemap.department_of(lead)["id"]
    assert rolemap.visible_department_ids(lead) == [own] + rolemap.departments_below(own)
    assert rolemap.assignable_department_ids(lead) == [own]


def test_someone_who_leads_nobody_sees_only_their_own(company):
    rolemap, ids = company_map(company)
    individual = person(rolemap, ids, company["individual"])
    values, _ = rolemap.permissions(individual)
    assert not values["can_assign"] and not values["can_edit_chart"]
    assert rolemap.visible_department_ids(individual) == []
    assert rolemap.assignable_department_ids(individual) == []


def test_a_vacant_role_passes_its_reports_up(company):
    people = {n: r for n, r in company["people"].items() if n != company["lead"]}
    rolemap, ids = build(company["levels"], company["departments"], company["roles"], people)
    below_lead = [
        p for p in rolemap.active.values() if rolemap.reporting_role_id(p) == ids[company["people"][company["lead"]]]
    ]
    assert below_lead
    for p in below_lead:
        assert rolemap.manager_of(p)["full_name"] == company["top"]


def test_a_workspace_admin_may_do_everything():
    rolemap, ids = company_map(CLAIMS)
    values, sources = rolemap.permissions(person(rolemap, ids, "Dee"), is_admin=True)
    assert values == ALL_PERMISSIONS and set(sources.values()) == {"admin"}


def test_someone_not_in_the_chart_today_gets_what_any_member_may():
    rolemap, ids = company_map(CLAIMS)
    dee = person(rolemap, ids, "Dee")
    dee["end_date"] = TODAY
    later = dict(person(rolemap, ids, "Cai"), id=uuid.uuid4(), start_date=TODAY + datetime.timedelta(days=1))
    rolemap = RoleMap(
        rolemap.levels.values(), rolemap.departments.values(), rolemap.roles.values(), [dee, later], TODAY
    )
    for p in (dee, later):
        values, sources = rolemap.permissions(p)
        assert values == NO_PERMISSIONS and set(sources.values()) == {"not_in_chart"}
    assert rolemap.person_of_user(dee["user_id"]) is None


def test_the_role_wins_over_its_level_and_the_level_over_the_chart():
    rolemap, ids = company_map(CLAIMS, **{"Claims Handler": {"can_assign": True}})
    rolemap.levels[ids["Staff"]]["can_edit_chart"] = True
    values, sources = rolemap.permissions(person(rolemap, ids, "Cai"))
    assert (values["can_assign"], sources["can_assign"]) == (True, "role")
    assert (values["can_edit_chart"], sources["can_edit_chart"]) == (True, "level")
    assert (values["can_reassign"], sources["can_reassign"]) == (False, "auto")


def test_named_departments_add_to_the_own_one():
    rolemap, ids = company_map(IT_DESK)
    rolemap.roles[ids["Desk Lead"]].update(assign_scope="named", assign_departments=[ids["Networks"]])
    fay = person(rolemap, ids, "Fay")
    assert rolemap.assignable_department_ids(fay) == [ids["Service desk"], ids["Networks"]]


def test_an_acting_holder_answers_for_a_vacant_role():
    people = {n: r for n, r in IT_DESK["people"].items() if n != "Fay"}
    rolemap, ids = build(IT_DESK["levels"], IT_DESK["departments"], IT_DESK["roles"], people)
    rolemap.roles[ids["Desk Lead"]]["acting_person_id"] = ids["Gus"]
    assert rolemap.manager_of(person(rolemap, ids, "Hal"))["full_name"] == "Gus"
    assert rolemap.department_lead(ids["Service desk"])["full_name"] == "Gus"


def test_the_tops_and_the_line_up_to_them():
    rolemap, ids = company_map(IT_DESK)
    assert [r["name"] for r in rolemap.tops()] == ["IT Director"]
    assert [r["name"] for r in rolemap.line_from(ids["Apprentice"])] == [
        "Apprentice",
        "Desk Engineer",
        "Desk Lead",
        "IT Director",
    ]
    assert rolemap.line_from(None) == []
    assert [r["name"] for r in rolemap.ordered(rolemap.children(ids["IT Director"]))] == ["Desk Lead", "Network Lead"]


def test_a_company_may_have_several_tops():
    roles = dict(CLAIMS["roles"], **{"Survey Lead": ("Surveys", "Manager", None)})
    rolemap, _ = build(CLAIMS["levels"], CLAIMS["departments"], roles, CLAIMS["people"])
    assert [r["name"] for r in rolemap.ordered(rolemap.tops())] == ["Head of Claims", "Survey Lead"]
