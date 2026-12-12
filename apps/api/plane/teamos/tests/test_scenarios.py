# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The setup of an end-to-end scenario (plane/teamos/scenarios.py, manage.py teamos_scenario): what it
makes, that the session keys it returns sign a browser in, and what it refuses."""

import io
import json

import pytest
from django.conf import settings
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import Client
from django.utils import timezone

from plane.db.models import Profile, User, Workspace, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin
from plane.teamos.models import Department, Person, Role
from plane.teamos.scenarios import ScenarioError, setup

COMPANY = {
    "levels": [
        {"name": "Head", "rank": 1},
        {"name": "Agent", "rank": 2, "can_reassign": True},
    ],
    "departments": [{"name": "IT", "lead_role": "Head of IT"}, {"name": "Desk"}],
    "roles": [
        {"name": "Head of IT", "department": "IT", "level": "Head"},
        {
            "name": "Agent",
            "department": "Desk",
            "level": "Agent",
            "reports_to": "Head of IT",
            "assign_departments": ["IT"],
        },
    ],
}


def document(slug="e2e-desk-1", **changes):
    people = [
        {
            "key": "admin",
            "email": "admin-1@e2e.teamos.invalid",
            "first_name": "Ada",
            "last_name": "Admin",
            "plane_role": "admin",
            "instance_admin": True,
        },
        {
            "key": "head",
            "email": "head-1@e2e.teamos.invalid",
            "first_name": "Hal",
            "last_name": "Head",
            "plane_role": "member",
            "role": "Head of IT",
        },
        {
            "key": "agent",
            "email": "agent-1@e2e.teamos.invalid",
            "first_name": "Ari",
            "plane_role": "member",
            "role": "Agent",
        },
        {"key": "outsider", "email": "out-1@e2e.teamos.invalid", "first_name": "Oz", "plane_role": "guest"},
    ]
    return {"slug": slug, "name": "Desk", "company": COMPANY, "people": people, **changes}


@pytest.fixture
def e2e(monkeypatch):
    monkeypatch.setenv("TEAMOS_E2E", "1")


@pytest.fixture
def instance(db):
    return Instance.objects.create(
        instance_name="", instance_id="teamos-e2e-test", current_version="0", last_checked_at=timezone.now()
    )


@pytest.mark.django_db
class TestSetup:
    def test_makes_the_workspace_people_and_chart(self, e2e, instance):
        answer = setup(document())
        workspace = Workspace.objects.get(slug="e2e-desk-1")
        assert answer["workspace"] == {"id": str(workspace.id), "slug": "e2e-desk-1"}
        assert workspace.owner.email == "admin-1@e2e.teamos.invalid"
        roles = dict(WorkspaceMember.objects.filter(workspace=workspace).values_list("member__email", "role"))
        assert roles == {
            "admin-1@e2e.teamos.invalid": 20,
            "head-1@e2e.teamos.invalid": 15,
            "agent-1@e2e.teamos.invalid": 15,
            "out-1@e2e.teamos.invalid": 5,
        }
        agent = Role.objects.get(workspace=workspace, name="Agent")
        assert agent.reports_to_role.name == "Head of IT"
        assert [d.name for d in agent.assign_departments.all()] == ["IT"]
        assert agent.level.can_reassign is True
        assert Department.objects.get(workspace=workspace, name="IT").lead_role.name == "Head of IT"
        people = dict(Person.objects.filter(workspace=workspace).values_list("full_name", "role__name"))
        assert people == {"Hal Head": "Head of IT", "Ari": "Agent"}

    def test_nobody_can_sign_in_with_a_password_and_nobody_is_onboarded_again(self, e2e, instance):
        setup(document())
        for user in User.objects.filter(email__endswith="@e2e.teamos.invalid"):
            assert not user.has_usable_password()
            profile = Profile.objects.get(user=user)
            assert profile.is_onboarded and all(profile.onboarding_step.values())
            assert profile.last_workspace_id == Workspace.objects.get(slug="e2e-desk-1").id

    def test_the_session_keys_sign_the_browser_in(self, e2e, instance):
        answer = setup(document())
        sessions = answer["sessions"]
        head = Client()
        head.cookies[settings.SESSION_COOKIE_NAME] = sessions["head"]["app"]
        me = head.get("/api/teamos/workspaces/e2e-desk-1/me/")
        assert me.status_code == 200
        assert me.json()["person"]["role"]["name"] == "Head of IT"
        assert sessions["head"]["admin"] is None

        admin = Client()
        admin.cookies[settings.ADMIN_SESSION_COOKIE_NAME] = sessions["admin"]["admin"]
        assert admin.get("/api/instances/admins/me/").status_code == 200
        # The app's session is not God mode's.
        head.cookies[settings.ADMIN_SESSION_COOKIE_NAME] = sessions["head"]["app"]
        assert head.get("/api/instances/admins/me/").status_code in (401, 403)

    def test_the_first_instance_admin_finishes_the_instance_setup(
        self, e2e, instance, django_capture_on_commit_callbacks
    ):
        # Plane's cached GET /api/instances/, which still says the setup is not done.
        cache.set("/api/instances/", {"data": {"instance": {"is_setup_done": False}}, "status": 200})
        with django_capture_on_commit_callbacks(execute=True):
            setup(document())
        instance.refresh_from_db()
        assert instance.is_setup_done
        assert InstanceAdmin.objects.filter(user__email="admin-1@e2e.teamos.invalid", instance=instance).exists()
        assert cache.get("/api/instances/") is None

    def test_only_where_the_installation_is_marked_for_the_tests(self, monkeypatch, instance):
        monkeypatch.delenv("TEAMOS_E2E", raising=False)
        with pytest.raises(ScenarioError, match="TEAMOS_E2E is not 1"):
            setup(document())
        assert not Workspace.all_objects.filter(slug="e2e-desk-1").exists()

    @pytest.mark.parametrize(
        "changes, reason",
        [
            ({"slug": "claims"}, '"claims" is not a test workspace'),
            (
                {"people": [{"key": "x", "email": "x@example.com", "first_name": "X", "plane_role": "admin"}]},
                '"x@example.com" is not a test address',
            ),
            (
                {"people": [{"key": "x", "email": "x@e2e.teamos.invalid", "first_name": "X", "plane_role": "member"}]},
                "no workspace admin",
            ),
        ],
    )
    def test_refuses_what_is_not_a_test(self, e2e, instance, changes, reason):
        with pytest.raises(ScenarioError, match=reason):
            setup(document(**changes))

    def test_all_or_nothing(self, e2e, instance):
        broken = document()
        broken["people"][2]["role"] = "Nobody"
        with pytest.raises(ScenarioError, match='the role "Nobody"'):
            setup(broken)
        assert not Workspace.all_objects.filter(slug="e2e-desk-1").exists()
        assert not User.objects.filter(email__endswith="@e2e.teamos.invalid").exists()

    def test_each_run_needs_its_own_slug(self, e2e, instance):
        setup(document())
        with pytest.raises(ScenarioError, match="already exists"):
            setup(document())


@pytest.mark.django_db
class TestCommand:
    def test_reads_the_document_and_writes_the_answer(self, e2e, instance, monkeypatch):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(document())))
        out = io.StringIO()
        call_command("teamos_scenario", "setup", stdout=out)
        answer = json.loads(out.getvalue())
        assert answer["workspace"]["slug"] == "e2e-desk-1"
        assert set(answer["sessions"]) == {"admin", "head", "agent", "outsider"}

    def test_a_refusal_says_why(self, instance, monkeypatch):
        monkeypatch.delenv("TEAMOS_E2E", raising=False)
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(document())))
        with pytest.raises(CommandError, match="TEAMOS_E2E is not 1"):
            call_command("teamos_scenario", "setup", stdout=io.StringIO())
