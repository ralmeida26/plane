# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Workspaces are created in God mode only, and an installation holds so many (workspaces.py, instance.py,
and the marked lines in Plane's two create views and its instance view)."""

from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, Workspace
from plane.license.models import Instance, InstanceAdmin, InstanceConfiguration
from plane.teamos.models import Audit
from plane.teamos.workspaces import GOD_MODE_ONLY, VARIABLE, refresh_instance

WEB = "/api/workspaces/"
GOD_MODE = "/api/instances/workspaces/"
LIMIT = "/api/teamos/instances/workspace-limit/"
SEED = "plane.bgtasks.workspace_seed_task.workspace_seed.delay"


@pytest.fixture(autouse=True)
def fresh_cache():
    """Plane keeps its instance answer in the cache; each test starts without it."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def admin(db):
    """The instance admin, signed in to God mode."""
    instance = Instance.objects.create(
        instance_name="", instance_id="teamos-test", current_version="0", last_checked_at=timezone.now()
    )
    user = User.objects.create(email="root@teamos.invalid", username="root", first_name="Root", last_name="Admin")
    InstanceAdmin.objects.create(instance=instance, user=user, role=20)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def set_limit(monkeypatch):
    """TEAMOS_MAX_WORKSPACES in plane.env, as the api reads it."""

    def to(value):
        monkeypatch.setenv(VARIABLE, str(value))
        refresh_instance()

    return to


def god_mode_only():
    InstanceConfiguration.objects.update_or_create(key="DISABLE_WORKSPACE_CREATION", defaults={"value": "1"})


@pytest.mark.django_db
class TestGodModeOnly:
    def test_the_web_app_is_refused_with_the_reason(self, session_client):
        god_mode_only()
        answer = session_client.post(WEB, {"name": "Elsewhere", "slug": "elsewhere"}, format="json")
        assert answer.status_code == 403
        assert answer.json() == {"error": GOD_MODE_ONLY}
        assert not Workspace.objects.filter(slug="elsewhere").exists()

    @patch(SEED)
    def test_with_plane_s_setting_off_the_web_app_creates_while_there_is_room(self, seed, session_client):
        answer = session_client.post(WEB, {"name": "First", "slug": "first"}, format="json")
        assert answer.status_code == 201
        row = Audit.objects.get(action="workspace_created")
        assert row.workspace.slug == "first" and row.area == "workspace"
        assert row.summary == 'Created the workspace "First"'


@pytest.mark.django_db
class TestLimit:
    def test_one_workspace_by_default(self, admin, workspace):
        answer = admin.post(GOD_MODE, {"name": "Second", "slug": "second"}, format="json")
        assert answer.status_code == 403
        assert answer.json() == {
            "error": "This installation is limited to one workspace and it already exists. Another workspace "
            "cannot be created. To work in an existing one, ask the instance admin for an invitation.",
            "error_code": "WORKSPACE_LIMIT_REACHED",
        }
        assert Workspace.objects.count() == 1

    def test_the_web_app_is_held_to_it_too(self, session_client, workspace):
        answer = session_client.post(WEB, {"name": "Second", "slug": "second"}, format="json")
        assert answer.status_code == 403
        assert answer.json()["error_code"] == "WORKSPACE_LIMIT_REACHED"

    def test_plane_s_own_checks_come_first(self, admin, workspace):
        answer = admin.post(GOD_MODE, {}, format="json")
        assert answer.status_code == 400
        assert answer.json() == {"error": "Both name and slug are required"}

    def test_god_mode_creates_while_there_is_room(self, admin, workspace, set_limit):
        set_limit(2)
        answer = admin.post(GOD_MODE, {"name": "Second", "slug": "second"}, format="json")
        assert answer.status_code == 201
        row = Audit.objects.get(action="workspace_created")
        # The trail names the instance admin as Plane shows them: their display name.
        assert row.workspace.slug == "second" and row.actor_name == "root"
        assert row.summary == 'Created the workspace "Second" in God mode'
        assert row.after == {"name": "Second", "slug": "second"}
        third = admin.post(GOD_MODE, {"name": "Third", "slug": "third"}, format="json")
        assert third.json()["error"].startswith("This installation is limited to 2 workspaces and it already has 2.")

    def test_no_limit(self, admin, workspace, set_limit):
        set_limit(0)
        assert admin.post(GOD_MODE, {"name": "Second", "slug": "second"}, format="json").status_code == 201

    def test_workspaces_over_a_lower_limit_stay(self, admin, workspace, set_limit):
        set_limit(0)
        admin.post(GOD_MODE, {"name": "Second", "slug": "second"}, format="json")
        set_limit(1)
        assert Workspace.objects.count() == 2
        assert "it already has 2" in admin.get(LIMIT).json()["message"]


@pytest.mark.django_db
class TestInstanceAnswer:
    def test_creation_shows_as_disabled_at_the_limit(self, api_client, workspace, set_limit):
        # Plane answers with its config only once the instance is set up.
        Instance.objects.create(instance_name="", instance_id="t", current_version="0", last_checked_at=timezone.now())
        assert api_client.get("/api/instances/").json()["config"]["is_workspace_creation_disabled"] is True
        set_limit(0)
        assert api_client.get("/api/instances/").json()["config"]["is_workspace_creation_disabled"] is False

    def test_and_by_plane_s_setting(self, api_client):
        god_mode_only()
        Instance.objects.create(instance_name="", instance_id="t", current_version="0", last_checked_at=timezone.now())
        assert api_client.get("/api/instances/").json()["config"]["is_workspace_creation_disabled"] is True


@pytest.mark.django_db
class TestWorkspaceLimit:
    def test_the_instance_admin_reads_where_the_installation_stands(self, admin, workspace, set_limit):
        assert admin.get(LIMIT).json() == {
            "workspace_limit": 1,
            "workspaces": 1,
            "reached": True,
            "message": "This installation is limited to one workspace and it already exists. Another workspace "
            "cannot be created. To work in an existing one, ask the instance admin for an invitation.",
        }
        set_limit(3)
        assert admin.get(LIMIT).json() == {"workspace_limit": 3, "workspaces": 1, "reached": False, "message": None}

    @pytest.mark.parametrize("value", ["-1", "2.5", "many"])
    def test_a_limit_that_is_not_a_whole_number_keeps_the_default(self, admin, workspace, set_limit, value):
        set_limit(value)
        assert admin.get(LIMIT).json()["workspace_limit"] == 1

    def test_only_the_instance_admin(self, session_client):
        refused = session_client.get(LIMIT)
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only the instance admin reads this, in God mode."
        assert APIClient().get(LIMIT).status_code == 401
