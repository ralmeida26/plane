# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Logins (logins.py): adding someone invited, linking their login when they join, parked logins,
linking and taking off a login by hand, and a login that leaves the workspace taking its person out of
the chart."""

import datetime

import pytest
from django.utils import timezone

from plane.db.models import WorkspaceMember, WorkspaceMemberInvite
from plane.teamos import jobs
from plane.teamos.models import Audit, Person, PersonHistory, Role
from plane.teamos.permissions import workspace_today

from .harbour import client_for, user

URL = "/api/teamos/workspaces/harbour/people/"


def invite(company, email):
    return WorkspaceMemberInvite.objects.create(workspace=company["ws"], email=email, token=email)


def join(company, someone):
    """As Plane does when an invitation is accepted: a membership, and the invitation gone."""
    WorkspaceMember.objects.create(workspace=company["ws"], member=someone, role=15)
    WorkspaceMemberInvite.objects.filter(workspace=company["ws"], email=someone.email).delete()


def leave(company, someone):
    WorkspaceMember.objects.filter(workspace=company["ws"], member=someone).update(is_active=False)


def add(company, review=False, **body):
    body.setdefault("role_id", str(company["handler_role"].id))
    return client_for(company["hr"]).post(URL + ("?review=1" if review else ""), body, format="json")


def change(company, name, **body):
    target = Person.objects.get(full_name=name)
    return client_for(company["hr"]).patch(f"{URL}{target.id}/", body, format="json")


def listing(company, who="hr"):
    return client_for(company[who]).get(URL).json()


def today_of(company):
    return workspace_today(company["ws"])


@pytest.mark.django_db
class TestInviteFirst:
    def test_someone_invited_is_added_and_linked_when_they_join(self, company):
        invite(company, "nina@example.com")
        assert [i["email"] for i in listing(company)["invited"]] == ["nina@example.com"]

        review = add(company, review=True, email="nina@example.com", full_name="Nina").json()["review"]
        assert review["email"] == "nina@example.com" and review["login"] is None
        body = add(company, email="nina@example.com", full_name="Nina").json()
        assert body["person"]["login_state"] == "waiting" and body["person"]["login"] is None
        assert Audit.objects.get(action="person_added").summary.endswith(
            "; their login is linked when nina@example.com joins the workspace"
        )
        # Once in the chart, the invitation is no longer waiting for an editor.
        assert listing(company)["invited"] == []

        nina = user("nina")
        join(company, nina)
        # The next read of the chart links her login.
        assert Person.objects.get(full_name="Nina").user_id is None
        assert listing(company)["me_id"] is not None
        person = Person.objects.get(full_name="Nina")
        assert person.user_id == nina.id
        audit = Audit.objects.get(action="login_linked")
        assert audit.actor_name == "System"
        assert audit.summary == (
            "Nina: login linked (nina@example.com joined the workspace and is the email on their record)"
        )
        assert client_for(nina).get(URL).json()["me_id"] == str(person.id)

    def test_an_address_nobody_invited_is_refused(self, company):
        answer = add(company, email="stranger@example.com", full_name="Stranger")
        assert answer.status_code == 400
        assert answer.json()["fields"] == {
            "email": "Invite stranger@example.com to the workspace first, in Plane's workspace settings (Members): "
            "only a member, or someone invited, can be in the chart."
        }

    def test_an_invited_person_needs_a_name(self, company):
        invite(company, "nina@example.com")
        answer = add(company, email="nina@example.com")
        assert answer.json()["fields"] == {"full_name": "Type a name for the person."}

    def test_an_email_in_the_chart_already_is_refused(self, company):
        invite(company, "nina@example.com")
        add(company, email="nina@example.com", full_name="Nina")
        answer = add(company, email="NINA@example.com", full_name="Nina Two")
        assert answer.status_code == 409
        assert answer.json()["error"] == "Nina already has the email NINA@example.com in the chart."

    def test_a_members_address_adds_that_member(self, company):
        body = add(company, email="newcomer@example.com").json()
        assert body["person"]["full_name"] == "Newcomer" and body["person"]["login_state"] == "linked"

    def test_choose_who_to_add(self, company):
        answer = add(company)
        assert answer.json()["fields"] == {
            "user_id": "Choose who to add: a member of the workspace who is not in the chart yet, or someone "
            "invited to it."
        }


@pytest.mark.django_db
class TestParkedLogins:
    def test_a_member_outside_the_chart_is_a_parked_login(self, company):
        data = listing(company)
        # The workspace admin is outside the chart too.
        assert [m["name"] for m in data["can_be_added"]] == ["Newcomer", "Test User"]
        assert client_for(company["newcomer"]).get(URL).json()["me_id"] is None

    def test_link_a_parked_login_to_someone_without_one(self, company):
        invite(company, "nina@example.com")
        add(company, email="nina@example.com", full_name="Nina")
        body = change(company, "Nina", user_id=str(company["newcomer"].id)).json()
        assert body["person"]["login"] == "Newcomer" and body["person"]["login_state"] == "linked"
        assert Audit.objects.filter(action="person_changed").latest("created_at").summary == (
            "Nina: login linked: Newcomer"
        )

    def test_a_login_taken_off_is_not_linked_again_by_email(self, company):
        body = change(company, "Hugo", user_id=None).json()
        assert body["person"]["login_state"] == "none" and body["person"]["link_by_email"] is False
        assert Audit.objects.filter(action="person_changed").latest("created_at").summary == (
            "Hugo: login taken off (it is not linked again by email)"
        )
        listing(company)  # a read, which would link it again by email
        assert Person.objects.get(full_name="Hugo").user_id is None
        # A new address asks again.
        invite(company, "hugo.new@example.com")
        body = change(company, "Hugo", email="hugo.new@example.com").json()
        assert body["person"]["login_state"] == "waiting" and body["person"]["email"] == "hugo.new@example.com"

    def test_a_login_already_linked_is_refused(self, company):
        answer = change(company, "Hugo", user_id=str(company["head"].id))
        assert answer.status_code == 409
        assert answer.json()["error"] == "Head is already in the chart, as Lena."

    def test_two_people_with_one_email_are_left_to_an_editor(self, company):
        invite(company, "twin@example.com")
        ws, role = company["ws"], company["handler_role"]
        for name in ("Twin A", "Twin B"):
            Person.objects.create(workspace=ws, full_name=name, email="twin@example.com", role=role)
        join(company, user("twin"))
        listing(company)
        assert not Person.objects.filter(full_name__startswith="Twin", user__isnull=False).exists()


@pytest.mark.django_db
class TestLeavingTheWorkspace:
    def test_a_login_that_leaves_takes_its_person_out_of_the_chart(self, company):
        later = (today_of(company) + datetime.timedelta(days=10)).isoformat()
        change(company, "Hugo", role_id=str(company["officer"].id), effective_date=later)
        Role.objects.filter(id=company["officer"].id).update(acting_person=Person.objects.get(full_name="Hugo"))
        leave(company, company["handler"])

        data = listing(company)
        hugo = next(p for p in data["people"] if p["full_name"] == "Hugo")
        assert hugo["status"] == "left" and hugo["end_date"] == today_of(company).isoformat()
        assert hugo["login_state"] == "gone"
        assert not PersonHistory.objects.filter(kind="move", cancelled_at__isnull=True).exists()
        assert Role.objects.get(id=company["officer"].id).acting_person is None
        audit = Audit.objects.get(action="person_left_workspace")
        assert audit.actor_name == "System"
        assert audit.summary == (
            "Hugo left the org chart: their login is no longer a member of the workspace; end date set to "
            f"{today_of(company).isoformat()}; the planned role change is cancelled"
        )
        # Once is enough.
        listing(company)
        assert Audit.objects.filter(action="person_left_workspace").count() == 1

        # Back only once the login is a member again, or is taken off.
        answer = change(company, "Hugo", end_date=None)
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            "Hugo's login is no longer a member of the workspace: invite them again, or take the login off, "
            "to bring them back."
        )
        WorkspaceMember.objects.filter(workspace=company["ws"], member=company["handler"]).update(is_active=True)
        assert change(company, "Hugo", end_date=None).json()["person"]["status"] == "active"

    def test_someone_who_has_not_started_ends_on_their_start_date(self, company):
        start = today_of(company) + datetime.timedelta(days=20)
        add(company, user_id=str(company["newcomer"].id), start_date=start.isoformat())
        leave(company, company["newcomer"])
        assert jobs.run_for(company["ws"], ["sync logins"]) == {"sync logins": 1}
        assert Person.objects.get(full_name="Newcomer").end_date == start
        assert jobs.run_for(company["ws"], ["sync logins"]) == {"sync logins": 0}

    def test_a_leaving_date_to_come_gives_way(self, company):
        later = (today_of(company) + datetime.timedelta(days=30)).isoformat()
        change(company, "Hugo", end_date=later)
        leave(company, company["handler"])
        listing(company)
        states = {
            h.effective_date.isoformat(): bool(h.cancelled_at) for h in PersonHistory.objects.filter(kind="leave")
        }
        assert states == {later: True, today_of(company).isoformat(): False}


def reactivate(company, someone, who="admin"):
    url = f"/api/teamos/workspaces/harbour/members/{someone.id}/reactivate/"
    return client_for(company[who]).post(url, {}, format="json")


@pytest.mark.django_db
class TestReactivating:
    def test_a_reactivated_login_brings_its_person_back_in_the_role_they_had(self, company):
        later = (today_of(company) + datetime.timedelta(days=10)).isoformat()
        change(company, "Hugo", role_id=str(company["officer"].id), effective_date=later)
        leave(company, company["handler"])
        assert next(p for p in listing(company)["people"] if p["full_name"] == "Hugo")["status"] == "left"

        answer = reactivate(company, company["handler"])
        assert answer.status_code == 200 and answer.json()["chart"] == "returned"

        hugo = next(p for p in listing(company, "head")["people"] if p["full_name"] == "Hugo")
        assert hugo["status"] == "active" and hugo["end_date"] is None
        assert hugo["login_state"] == "linked"
        assert Person.objects.get(full_name="Hugo").role_id == company["handler_role"].id
        assert PersonHistory.objects.filter(kind="return", applied_at__isnull=False).count() == 1
        # The planned move the leave cancelled is back.
        assert PersonHistory.objects.filter(kind="move", applied_at__isnull=True, cancelled_at__isnull=True).exists()
        assert Audit.objects.get(action="person_returned_to_workspace").summary.startswith(
            "Hugo is back in the org chart: their login was reactivated in the workspace"
        )
        # Nothing to undo a second time, and the next read leaves them in.
        listing(company)
        assert Person.objects.get(full_name="Hugo").end_date is None

    def test_a_leaving_date_to_come_is_restored(self, company):
        later = today_of(company) + datetime.timedelta(days=30)
        change(company, "Hugo", end_date=later.isoformat())
        leave(company, company["handler"])
        listing(company)
        assert reactivate(company, company["handler"]).json()["chart"] == "returned"
        assert Person.objects.get(full_name="Hugo").end_date == later
        assert PersonHistory.objects.filter(kind="leave", effective_date=later, cancelled_at__isnull=True).exists()

    def test_someone_who_had_not_started_starts_as_planned(self, company):
        start = today_of(company) + datetime.timedelta(days=20)
        add(company, user_id=str(company["newcomer"].id), start_date=start.isoformat())
        leave(company, company["newcomer"])
        listing(company)
        assert reactivate(company, company["newcomer"]).json()["chart"] == "returned"
        newcomer = Person.objects.get(full_name="Newcomer")
        assert newcomer.end_date is None and newcomer.start_date == start
        assert not PersonHistory.objects.filter(person=newcomer, kind="leave", cancelled_at__isnull=True).exists()

    def test_an_end_date_set_by_hand_is_left_to_an_editor(self, company):
        yesterday = today_of(company) - datetime.timedelta(days=1)
        Person.objects.filter(full_name="Hugo").update(end_date=yesterday)
        PersonHistory.objects.create(
            workspace=company["ws"],
            person=Person.objects.get(full_name="Hugo"),
            kind="leave",
            role=company["handler_role"],
            effective_date=yesterday,
            applied_at=timezone.now(),
            changed_by=company["hr"],
        )
        leave(company, company["handler"])
        assert reactivate(company, company["handler"]).json()["chart"] is None
        assert Person.objects.get(full_name="Hugo").end_date == yesterday

    def test_a_login_that_is_a_member_again_brings_its_person_back_at_the_next_read(self, company):
        leave(company, company["handler"])
        listing(company)
        # Made active some other way (Plane's own views, a command): the next read of the chart catches it.
        WorkspaceMember.objects.filter(workspace=company["ws"], member=company["handler"]).update(is_active=True)
        hugo = next(p for p in listing(company)["people"] if p["full_name"] == "Hugo")
        assert hugo["status"] == "active" and hugo["end_date"] is None
        assert Audit.objects.get(action="person_returned_to_workspace").actor_name == "System"
        assert jobs.run_for(company["ws"], ["sync logins"]) == {"sync logins": 0}

