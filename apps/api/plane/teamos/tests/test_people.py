# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""People: the review of where a person lands (rolemap.py, preview_person) and the endpoints under
/api/teamos/workspaces/<slug>/people/ (people.py)."""

import datetime
import uuid

import pytest

from plane.db.models import User
from plane.teamos.models import Audit, Person, PersonHistory, Role
from plane.teamos.people import name_of
from plane.teamos.rolemap import RuleError

from .harbour import client_for, user
from .test_structure import CHART, rolemap

URL = "/api/teamos/workspaces/harbour/people/"


# ---- the review, on plain data -------------------------------------------------------------------
def person(pid, role, start=datetime.date(2020, 1, 1)):
    return {"id": pid, "full_name": pid.title(), "role_id": role, "reports_to_role_id": None, "start_date": start}


class TestPreview:
    def test_the_manager_is_who_holds_the_role_above(self):
        rm = rolemap(CHART, [person("ann", "head"), person("bob", "manager"), person("cy", "handler")])
        preview = rm.preview_person("handler")
        assert preview["manager"] == {"id": "bob", "full_name": "Bob", "role": "Manager"}
        assert preview["reports_to_role"] == {"id": "manager", "name": "Manager"}
        assert preview["notes"] == ["1 other person holds this role."]

    def test_a_vacant_role_above_passes_to_the_role_above_it(self):
        rm = rolemap(CHART, [person("ann", "head")])
        preview = rm.preview_person("handler")
        assert preview["manager"]["full_name"] == "Ann"
        assert preview["notes"] == ['The role "Manager" is vacant, so they report to Ann (Head) until it is filled.']

    def test_the_top_reports_to_no_one(self):
        preview = rolemap(CHART).preview_person("head")
        assert preview["manager"] is None
        assert preview["notes"] == ["This role reports to no one: it is the top of the chart."]

    def test_an_own_reporting_role_must_be_higher(self):
        rm = rolemap(CHART, [person("ann", "head")])
        assert rm.preview_person("handler", "head")["notes"][-1] == (
            "This differs from the role map, and holds for this person only."
        )
        with pytest.raises(RuleError, match='"Handler" is on "Level 3", which is not above "Level 2"'):
            rm.preview_person("manager", "handler")
        with pytest.raises(RuleError, match="cannot report to their own role"):
            rm.preview_person("handler", "handler")
        with pytest.raises(RuleError, match="The role does not exist"):
            rm.preview_person("gone")


# ---- the endpoints -------------------------------------------------------------------------------
def names(people):
    return [p["full_name"] for p in people]


@pytest.mark.django_db
class TestReading:
    def test_every_member_reads_the_people_in_the_chart(self, company):
        body = client_for(company["handler"]).get(URL).json()
        assert names(body["people"]) == ["Harper", "Hugo", "Lena"]
        assert body["can_edit"] is False
        assert body["edit_refusal"] == "You may not edit the org chart: your role, Handler, does not allow it."
        assert "roles" not in body and "can_be_added" not in body
        hugo = body["people"][1]
        assert hugo["role"]["name"] == "Handler" and hugo["manager"]["full_name"] == "Lena"
        assert hugo["status"] == "active" and hugo["login"] == "Handler"
        # Their own email, nobody else's.
        assert hugo["email"] == "handler@example.com" and body["people"][0]["email"] is None

    def test_an_editor_also_gets_the_roles_and_who_can_be_added(self, company):
        body = client_for(company["hr"]).get(URL).json()
        assert body["can_edit"] is True
        assert [m["name"] for m in body["can_be_added"]] == sorted(
            [name_of(company["admin"]), "Newcomer"],
            key=str.lower,
        )
        assert [r["name"] for r in body["roles"]] == ["Head of Claims", "Handler", "HR Officer"]
        assert body["people"][0]["email"] == "hr@example.com"

    def test_a_profile(self, company):
        lena = Person.objects.get(full_name="Lena")
        body = client_for(company["handler"]).get(f"{URL}{lena.id}/").json()
        assert body["person"]["level"]["name"] == "Manager" and body["person"]["manager"] is None
        assert body["department_path"] == ["Claims"]
        assert names(body["reports"]) == ["Harper", "Hugo"]
        assert names(body["team"]) == ["Hugo"]

    def test_the_image_is_the_login_s_picture_in_plane(self, company):
        User.objects.filter(id=company["head"].id).update(avatar="https://images.example.com/lena.png")
        lena = Person.objects.get(full_name="Lena")
        body = client_for(company["handler"]).get(f"{URL}{lena.id}/").json()
        assert body["person"]["image_url"] == "https://images.example.com/lena.png"
        assert body["reports"][1]["image_url"] is None

    def test_an_unknown_person(self, company):
        answer = client_for(company["handler"]).get(f"{URL}{uuid.uuid4()}/")
        assert answer.status_code == 404
        assert answer.json() == {"error": "There is no such person in this workspace's chart.", "code": "not_found"}


@pytest.mark.django_db
class TestAdding:
    def add(self, company, who="hr", review=False, **body):
        body.setdefault("user_id", str(company["newcomer"].id))
        body.setdefault("role_id", str(company["handler_role"].id))
        return client_for(company[who]).post(URL + ("?review=1" if review else ""), body, format="json")

    def test_the_review_says_where_they_land_and_saves_nothing(self, company):
        answer = self.add(company, review=True)
        assert answer.status_code == 200
        review = answer.json()["review"]
        assert review["role"]["name"] == "Handler" and review["department"]["path"] == ["Claims"]
        assert review["manager"]["full_name"] == "Lena" and review["starts_on"] is None
        assert review["notes"] == ["1 other person holds this role."]
        assert not Person.objects.filter(user=company["newcomer"]).exists()
        assert not Audit.objects.filter(action="person_added").exists()

    def test_add_a_member_to_the_chart(self, company):
        answer = self.add(company)
        assert answer.status_code == 201
        body = answer.json()
        assert body["person"]["full_name"] == "Newcomer" and body["person"]["status"] == "active"
        assert body["person"]["manager"]["full_name"] == "Lena" and body["department_path"] == ["Claims"]
        added = Person.objects.get(user=company["newcomer"])
        assert added.email == "newcomer@example.com" and added.reports_to_role_id is None
        joined = PersonHistory.objects.get(person=added)
        assert joined.kind == "join" and joined.role_name == "Handler" and joined.department_name == "Claims"
        audit = Audit.objects.get(action="person_added")
        assert audit.summary == 'Added Newcomer as "Handler" in "Claims", manager Lena' and audit.actor_name == "hr"
        # Their login is linked: TeamOS knows them from now on.
        me = client_for(company["newcomer"]).get("/api/teamos/workspaces/harbour/me/").json()
        assert me["person"]["role"]["name"] == "Handler"

    def test_a_name_and_a_reporting_role_that_says_what_the_role_map_says(self, company):
        answer = self.add(company, full_name="  Nia   Newcomer ", reports_to_role_id=str(company["head_role"].id))
        assert answer.json()["person"]["full_name"] == "Nia Newcomer"
        assert Person.objects.get(user=company["newcomer"]).reports_to_role_id is None

    def test_someone_who_starts_later(self, company):
        later = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
        assert self.add(company, review=True, start_date=later).json()["review"]["starts_on"] == later
        answer = self.add(company, start_date=later)
        assert answer.json()["person"]["status"] == "upcoming"
        assert Audit.objects.get(action="person_added").summary.endswith(f", starting on {later}")
        assert "Newcomer" not in names(client_for(company["handler"]).get(URL).json()["people"])
        assert "Newcomer" in names(client_for(company["hr"]).get(URL).json()["people"])

    def test_refusals_say_why(self, company):
        assert self.add(company, who="handler").json()["error"] == (
            "You may not edit the org chart: your role, Handler, does not allow it."
        )
        taken = self.add(company, user_id=str(company["handler"].id))
        assert taken.status_code == 409 and taken.json()["error"] == "Handler is already in the chart, as Hugo."
        stranger = self.add(company, user_id=str(user("stranger").id))
        assert stranger.status_code == 400 and stranger.json()["error"].startswith(
            "That account is not a member of this workspace"
        )
        no_role = self.add(company, role_id=None)
        assert no_role.json() == {
            "error": "Choose the person's role.",
            "code": "invalid",
            "fields": {"role_id": "Choose the person's role."},
        }
        sideways = self.add(company, reports_to_role_id=str(company["officer"].id))
        assert sideways.status_code == 409 and sideways.json() == {
            "error": 'A person may only report to a role on a higher level than their own: "HR Officer" is on '
            '"Staff", which is not above "Staff".',
            "code": "breaks_the_chart",
        }
        bad_date = self.add(company, start_date="next week")
        assert bad_date.json()["fields"] == {"start_date": "start_date must be a date (YYYY-MM-DD), not 'next week'."}
        assert not Person.objects.filter(user=company["newcomer"]).exists()


@pytest.mark.django_db
class TestChanging:
    def change(self, company, name, review=False, **body):
        target = Person.objects.get(full_name=name)
        return client_for(company["hr"]).patch(
            f"{URL}{target.id}/" + ("?review=1" if review else ""), body, format="json"
        )

    def test_move_someone_after_the_review(self, company):
        officer = str(company["officer"].id)
        review = self.change(company, "Hugo", review=True, role_id=officer).json()["review"]
        assert review["moving"] is True and review["department"]["name"] == "People"
        assert review["notes"] == ["1 other person holds this role."]
        assert Person.objects.get(full_name="Hugo").role_id == company["handler_role"].id

        body = self.change(company, "Hugo", role_id=officer).json()
        assert body["person"]["role"]["name"] == "HR Officer" and body["department_path"] == ["Claims", "People"]
        assert names(body["team"]) == ["Harper"]
        moved = PersonHistory.objects.get(kind="move")
        assert moved.role_name == "HR Officer" and moved.changed_by == company["hr"]
        assert (
            Audit.objects.get(action="person_changed").summary
            == 'Hugo: moved to "HR Officer" in "People", manager Lena'
        )

    def test_rename_and_a_new_start_date(self, company):
        body = self.change(company, "Hugo", full_name="Hugo Hale", start_date="2021-03-01").json()
        assert body["person"]["full_name"] == "Hugo Hale" and body["person"]["start_date"] == "2021-03-01"
        audit = Audit.objects.get(action="person_changed")
        assert audit.summary == 'Hugo Hale: renamed from "Hugo"; start date changed to 2021-03-01'
        assert audit.before == {"full_name": "Hugo", "start_date": "2020-01-01"}
        assert not PersonHistory.objects.exists()

    def test_nothing_changed_writes_nothing(self, company):
        assert self.change(company, "Hugo", full_name="Hugo").status_code == 200
        assert not Audit.objects.exists()

    def test_whoever_holds_a_role_no_longer_stands_in_for_it(self, company):
        vacant = Role.objects.create(
            workspace=company["ws"],
            department=company["claims"],
            level=company["staff"],
            name="Senior Handler",
            reports_to_role=company["head_role"],
            acting_person=Person.objects.get(full_name="Hugo"),
        )
        self.change(company, "Hugo", role_id=str(vacant.id))
        vacant.refresh_from_db()
        assert vacant.acting_person is None

    def test_refusals_say_why(self, company):
        hugo = Person.objects.get(full_name="Hugo")
        refused = client_for(company["handler"]).patch(f"{URL}{hugo.id}/", {"full_name": "Hugh"}, format="json")
        assert refused.status_code == 403
        up = self.change(company, "Lena", reports_to_role_id=str(company["handler_role"].id))
        assert up.status_code == 409 and up.json()["code"] == "breaks_the_chart"
        assert self.change(company, "Hugo", full_name="  ").json()["error"] == "Type a name for the person."
        assert Person.objects.get(full_name="Hugo").role_id == company["handler_role"].id
        assert not Audit.objects.exists()
