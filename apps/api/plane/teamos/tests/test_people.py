# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""People: the review of where a person lands (rolemap.py, preview_person) and the endpoints under
/api/teamos/workspaces/<slug>/people/ (people.py)."""

import datetime
import uuid

import pytest
from django.utils import timezone

from plane.db.models import User
from plane.teamos import jobs
from plane.license.models import InstanceAdmin
from plane.teamos.models import Audit, Level, Person, PersonHistory, Role
from plane.teamos.people import apply_planned_moves, name_of
from plane.teamos.permissions import CHART_EDITOR_ONLY, DESIGNATION_ASSIGNERS_ONLY, workspace_today
from plane.teamos.rolemap import RuleError

from .harbour import LONG_AGO, client_for, user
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
        assert body["edit_refusal"] == CHART_EDITOR_ONLY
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
class TestLine:
    @pytest.fixture
    def trainee(self, company):
        """A third level under Harbour's staff: Tia, a trainee who reports to the handler's role."""
        level = Level.objects.create(workspace=company["ws"], name="Trainee", rank=3)
        role = Role.objects.create(
            workspace=company["ws"],
            department=company["claims"],
            level=level,
            name="Trainee",
            reports_to_role=company["handler_role"],
        )
        return Person.objects.create(
            workspace=company["ws"], full_name="Tia", email="tia@example.com", role=role, start_date=LONG_AGO
        )

    def line(self, company, person, who="handler"):
        return client_for(company[who]).get(f"{URL}{person.id}/line/")

    def test_the_chain_above_runs_to_the_top(self, company, trainee):
        body = self.line(company, trainee).json()
        assert body["person"]["full_name"] == "Tia" and body["manager"]["full_name"] == "Hugo"
        assert [step["role"]["name"] for step in body["chain"]] == ["Handler", "Head of Claims"]
        assert [names(step["holders"]) for step in body["chain"]] == [["Hugo"], ["Lena"]]
        assert body["chain"][0]["level"]["name"] == "Staff" and body["chain"][1]["department"]["name"] == "Claims"
        assert body["direct_reports"] == []

    def test_the_direct_reports_below(self, company, trainee):
        lena = self.line(company, Person.objects.get(full_name="Lena")).json()
        assert lena["chain"] == [] and lena["manager"] is None
        assert names(lena["direct_reports"]) == ["Harper", "Hugo"]
        hugo = self.line(company, Person.objects.get(full_name="Hugo")).json()
        assert [step["role"]["name"] for step in hugo["chain"]] == ["Head of Claims"]
        assert names(hugo["direct_reports"]) == ["Tia"]

    def test_a_vacant_role_above_is_in_the_chain_with_no_holder(self, company, trainee):
        Person.objects.filter(full_name="Hugo").update(end_date=LONG_AGO + datetime.timedelta(days=1))
        body = self.line(company, trainee, who="head").json()
        assert [step["role"]["name"] for step in body["chain"]] == ["Handler", "Head of Claims"]
        assert body["chain"][0]["holders"] == [] and body["manager"]["full_name"] == "Lena"
        lena = self.line(company, Person.objects.get(full_name="Lena"), who="head").json()
        assert names(lena["direct_reports"]) == ["Harper", "Tia"]

    def test_an_own_reporting_role_starts_the_chain(self, company, trainee):
        Person.objects.filter(id=trainee.id).update(reports_to_role=company["head_role"])
        body = self.line(company, trainee).json()
        assert [step["role"]["name"] for step in body["chain"]] == ["Head of Claims"]
        assert body["manager"]["full_name"] == "Lena"

    def test_an_unknown_person_or_another_company(self, company):
        assert client_for(company["handler"]).get(f"{URL}{uuid.uuid4()}/line/").status_code == 404
        outsider = user("outsider")
        answer = client_for(outsider).get(f"{URL}{Person.objects.get(full_name='Lena').id}/line/")
        assert answer.status_code == 403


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

    def test_a_workspace_admin_only_gives_someone_a_role(self, company):
        # A role that may manage the company set-up edits the chart no more, and gives no role either.
        InstanceAdmin.objects.filter(user=company["hr"]).delete()
        hr = self.add(company, who="hr")
        assert hr.status_code == 403 and hr.json() == {"error": DESIGNATION_ASSIGNERS_ONLY, "code": "not_allowed"}
        # A workspace admin gives someone a role (AXX-92), but anything more, such as a start date, changes the
        # chart, which stays the instance admin's.
        later = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
        dated = self.add(company, who="admin", start_date=later)
        assert dated.status_code == 403 and dated.json() == {"error": CHART_EDITOR_ONLY, "code": "not_allowed"}
        assert not Person.objects.filter(user=company["newcomer"]).exists()
        body = client_for(company["admin"]).get(URL).json()
        assert body["can_edit"] is False
        # Nor do they read what only an editor reads: other people's emails.
        assert [p["email"] for p in body["people"]] == [None, None, None]
        assert self.add(company, who="admin").status_code == 201
        assert Person.objects.get(user=company["newcomer"]).role_id == company["handler_role"].id

    def test_refusals_say_why(self, company):
        assert self.add(company, who="handler").json()["error"] == DESIGNATION_ASSIGNERS_ONLY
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


# ---- planned moves, end dates and history ------------------------------------------------------
def today_of(company):
    return workspace_today(company["ws"])


def days(company, n):
    return (today_of(company) + datetime.timedelta(days=n)).isoformat()


@pytest.mark.django_db
class TestPlannedMoves:
    change = TestChanging.change

    def profile(self, company, name, who="hr"):
        target = Person.objects.get(full_name=name)
        return client_for(company[who]).get(f"{URL}{target.id}/").json()

    def test_a_move_on_a_later_day_is_planned(self, company):
        later = days(company, 10)
        officer = str(company["officer"].id)
        review = self.change(company, "Hugo", review=True, role_id=officer, effective_date=later).json()["review"]
        assert review["moving"] is True and review["applies_now"] is False and review["effective_date"] == later

        body = self.change(company, "Hugo", role_id=officer, effective_date=later).json()
        assert body["person"]["role"]["name"] == "Handler"
        assert body["planned_move"]["role_name"] == "HR Officer" and body["planned_move"]["effective_date"] == later
        assert body["history"][0]["state"] == "planned" and body["history"][0]["change"] == "Role change"
        assert Audit.objects.get(action="person_changed").summary == (
            f'Hugo: role change to "HR Officer" in "People" planned for {later}'
        )
        listing = client_for(company["hr"]).get(URL).json()
        assert [(m["full_name"], m["effective_date"]) for m in listing["planned_moves"]] == [("Hugo", later)]

    def test_a_second_plan_replaces_the_first(self, company):
        self.change(company, "Hugo", role_id=str(company["officer"].id), effective_date=days(company, 10))
        self.change(company, "Hugo", role_id=str(company["officer"].id), effective_date=days(company, 20))
        assert PersonHistory.objects.filter(kind="move", cancelled_at__isnull=False).count() == 1
        assert (
            Audit.objects.filter(action="person_changed")
            .latest("created_at")
            .summary.endswith("; the earlier planned change is cancelled")
        )

    def test_cancel_a_planned_move(self, company):
        later = days(company, 10)
        self.change(company, "Hugo", role_id=str(company["officer"].id), effective_date=later)
        hugo = Person.objects.get(full_name="Hugo")
        answer = client_for(company["hr"]).delete(f"{URL}{hugo.id}/planned-move/")
        assert answer.status_code == 200 and answer.json()["planned_move"] is None
        assert answer.json()["history"][0]["state"] == "cancelled"
        assert Audit.objects.get(action="move_cancelled").summary == (
            f'Cancelled the planned role change of Hugo to "HR Officer" on {later}'
        )
        again = client_for(company["hr"]).delete(f"{URL}{hugo.id}/planned-move/")
        assert again.status_code == 404 and again.json()["error"] == "Hugo has no planned role change to cancel."
        refused = client_for(company["handler"]).delete(f"{URL}{hugo.id}/planned-move/")
        assert refused.status_code == 403

    def plan(self, company, role, effective):
        hugo = Person.objects.get(full_name="Hugo")
        return PersonHistory.objects.create(
            workspace=company["ws"],
            person=hugo,
            kind="move",
            role=role,
            role_name=role.name,
            department_name=role.department.name,
            effective_date=effective,
            changed_by=company["hr"],
        )

    def test_the_job_makes_a_move_on_its_day(self, company):
        planned = self.plan(company, company["officer"], today_of(company))
        assert jobs.run_for(company["ws"], ["apply planned moves"]) == {"apply planned moves": 1}
        assert Person.objects.get(full_name="Hugo").role_id == company["officer"].id
        planned.refresh_from_db()
        assert planned.applied_at is not None
        audit = Audit.objects.get(action="move_applied")
        assert audit.summary == 'Planned role change of Hugo took effect: "HR Officer" in "People"'
        assert audit.actor_name == "System" and audit.actor_user is None
        # Once made, it is not made again.
        assert apply_planned_moves(company["ws"], today_of(company)) == 0

    def test_the_job_leaves_a_move_for_later_alone(self, company):
        self.plan(company, company["officer"], today_of(company) + datetime.timedelta(days=1))
        assert apply_planned_moves(company["ws"], today_of(company)) == 0
        assert Person.objects.get(full_name="Hugo").role_id == company["handler_role"].id

    def test_the_job_cancels_a_move_to_a_retired_role(self, company):
        planned = self.plan(company, company["officer"], today_of(company))
        Role.objects.filter(id=company["officer"].id).update(retired_at=timezone.now())
        assert apply_planned_moves(company["ws"], today_of(company)) == 0
        planned.refresh_from_db()
        assert planned.cancelled_at is not None
        assert Audit.objects.get(action="move_cancelled").summary == (
            'Cancelled the planned role change of Hugo: the role "HR Officer" has been retired'
        )


@pytest.mark.django_db
class TestEndDates:
    change = TestChanging.change
    profile = TestPlannedMoves.profile

    def test_someone_leaves_and_comes_back(self, company):
        hugo = Person.objects.get(full_name="Hugo")
        Role.objects.filter(id=company["officer"].id).update(acting_person=hugo)
        today = days(company, 0)
        review = self.change(company, "Hugo", review=True, end_date=today).json()["review"]
        assert review["end_date"] == today and review["moving"] is False
        body = self.change(company, "Hugo", end_date=today).json()
        assert body["person"]["status"] == "left" and body["person"]["end_date"] == today
        assert body["history"][0]["change"] == "Leaves" and body["history"][0]["effective_date"] == today
        assert Audit.objects.get(action="person_changed").summary == f"Hugo: end date set to {today}"
        assert Role.objects.get(id=company["officer"].id).acting_person is None
        # Out of the chart: gone for a reader, shown to an editor.
        assert "Hugo" not in names(client_for(company["head"]).get(URL).json()["people"])
        assert "Hugo" in names(client_for(company["hr"]).get(URL).json()["people"])

        back = self.change(company, "Hugo", end_date=None).json()
        assert back["person"]["status"] == "active" and back["history"][0]["change"] == "Returned"
        assert Audit.objects.filter(action="person_changed").latest("created_at").summary == "Hugo: end date cleared"

    def test_a_leaving_date_later_on(self, company):
        later = days(company, 30)
        body = self.change(company, "Hugo", end_date=later).json()
        assert body["person"]["status"] == "active" and body["person"]["end_date"] == later

    def test_an_end_date_before_the_start(self, company):
        answer = self.change(company, "Hugo", end_date="2019-12-31")
        assert answer.status_code == 400
        assert answer.json()["fields"] == {"end_date": "The end date cannot be before the start date."}

    def test_leaving_cancels_a_move_planned_after_it(self, company):
        self.change(company, "Hugo", role_id=str(company["officer"].id), effective_date=days(company, 20))
        self.change(company, "Hugo", end_date=days(company, 10))
        assert not PersonHistory.objects.filter(kind="move", cancelled_at__isnull=True).exists()
        assert (
            Audit.objects.filter(action="person_changed")
            .latest("created_at")
            .summary.endswith("; the planned role change after it is cancelled")
        )

    def test_a_retired_role_needs_a_new_one_to_come_back(self, company):
        self.change(company, "Hugo", end_date=days(company, 0))
        Role.objects.filter(id=company["handler_role"].id).update(retired_at=timezone.now())
        refused = self.change(company, "Hugo", end_date=None)
        assert refused.status_code == 400
        assert refused.json()["error"] == (
            "Hugo's role has been retired since they left: give them a role to bring them back."
        )
        renamed = self.change(company, "Hugo", review=True, full_name="Hugo H").json()["review"]
        assert renamed["role"] is None and renamed["notes"][0].startswith("Their role has been retired")
        back = self.change(company, "Hugo", end_date=None, role_id=str(company["officer"].id)).json()
        assert back["person"]["status"] == "active" and back["person"]["role"]["name"] == "HR Officer"


@pytest.mark.django_db
class TestHistory:
    profile = TestPlannedMoves.profile

    def test_who_sees_a_history(self, company):
        # Lena is above Hugo: he does not see her history, nor a move planned for her.
        lena = self.profile(company, "Lena", who="handler")
        assert lena["history"] is None and lena["planned_move"] is None
        later = (workspace_today(company["ws"]) + datetime.timedelta(days=5)).isoformat()
        TestChanging.change(None, company, "Hugo", role_id=str(company["officer"].id), effective_date=later)
        # He sees his own, Lena sees the history of whoever is below her, and HR sees everyone's.
        own = self.profile(company, "Hugo", who="handler")
        assert own["history"][0]["changed_by"] == "Hr" and own["planned_move"]["effective_date"] == later
        assert self.profile(company, "Hugo", who="head")["history"] is not None
        assert self.profile(company, "Hugo", who="hr")["planned_move"] is not None


@pytest.mark.django_db
class TestLeavingDates:
    change = TestChanging.change
    profile = TestPlannedMoves.profile

    def kinds(self, company):
        return [(h["change"], h["state"]) for h in self.profile(company, "Hugo")["history"]]

    def test_a_leaving_date_to_come_is_planned_and_withdrawn_when_cleared(self, company):
        self.change(company, "Hugo", end_date=days(company, 30))
        assert self.kinds(company) == [("Leaves", "planned")]
        self.change(company, "Hugo", end_date=None)
        # They never left: no "Returned", and the leaving date is withdrawn.
        assert self.kinds(company) == [("Leaves", "cancelled")]

    def test_a_new_leaving_date_replaces_the_one_to_come(self, company):
        self.change(company, "Hugo", end_date=days(company, 30))
        self.change(company, "Hugo", end_date=days(company, 40))
        assert self.kinds(company) == [("Leaves", "planned"), ("Leaves", "cancelled")]

    def test_someone_who_left_comes_back_until_a_later_day(self, company):
        self.change(company, "Hugo", end_date=days(company, 0))
        self.change(company, "Hugo", end_date=days(company, 30))
        assert self.kinds(company) == [("Leaves", "planned"), ("Returned", "done"), ("Leaves", "done")]
        assert self.profile(company, "Hugo")["person"]["status"] == "active"


@pytest.mark.django_db
class TestChart:
    URL = "/api/teamos/workspaces/harbour/chart/"

    def test_the_chart_of_today_from_where_the_reader_is(self, company):
        data = client_for(company["handler"]).get(self.URL).json()
        ids = {p["full_name"]: p["id"] for p in data["people"]}
        assert data["me_id"] == ids["Hugo"]
        assert [p["full_name"] for p in data["people"]] == ["Harper", "Hugo", "Lena"]
        managers = {p["full_name"]: p["manager_id"] for p in data["people"]}
        assert managers == {"Harper": ids["Lena"], "Hugo": ids["Lena"], "Lena": None}
        lena = next(p for p in data["people"] if p["full_name"] == "Lena")
        assert lena["level"]["name"] == "Manager" and lena["level"]["rank"] == 1
        assert lena["role"]["name"] == "Head of Claims" and lena["department"]["name"] == "Claims"
        departments = {d["name"]: (d["path"], d["lead_person_id"]) for d in data["departments"]}
        assert departments == {"Claims": (["Claims"], ids["Lena"]), "People": (["Claims", "People"], ids["Harper"])}

    def test_someone_outside_the_chart_or_not_started_is_not_in_it(self, company):
        later = (workspace_today(company["ws"]) + datetime.timedelta(days=5)).isoformat()
        client_for(company["hr"]).post(
            URL,
            {"user_id": str(company["newcomer"].id), "role_id": str(company["handler_role"].id), "start_date": later},
            format="json",
        )
        data = client_for(company["newcomer"]).get(self.URL).json()
        assert data["me_id"] is None
        assert "Newcomer" not in [p["full_name"] for p in data["people"]]
