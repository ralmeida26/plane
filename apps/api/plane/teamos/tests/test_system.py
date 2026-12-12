# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

import pytest
from django.apps import apps
from django.db.models.signals import post_migrate

from plane.teamos import hooks, system
from plane.teamos.plane import (
    ROLE,
    Issue,
    IssueActivity,
    Project,
    User,
    UserNotificationPreference,
    Workspace,
    WorkspaceMember,
)
from plane.teamos.system import system_user

from .test_hooks import plane_activity


@pytest.fixture
def workspace(db, create_user):
    return Workspace.objects.create(name="Test Workspace", owner=create_user, slug="test-workspace")


def preferences(user):
    return list(
        UserNotificationPreference.objects.filter(user=user).values(*system.NOTIFICATIONS_OFF, "workspace", "project")
    )


ALL_OFF = [{**system.NOTIFICATIONS_OFF, "workspace": None, "project": None}]


@pytest.mark.django_db
class TestMadeAfterMigrate:
    def test_migrate_makes_the_system_user(self):
        user = User.objects.get(username=system.USERNAME)
        assert (user.display_name, user.first_name, user.email) == ("System", "System", "system@teamos.invalid")
        assert user.is_bot and user.bot_type == "TEAMOS_SYSTEM" and user.is_active
        assert not user.has_usable_password()
        assert preferences(user) == ALL_OFF

    def test_each_migrate_repairs_it_and_makes_no_second_one(self):
        User.objects.filter(username=system.USERNAME).update(is_bot=False)
        config = apps.get_app_config("teamos")
        for _ in range(2):
            post_migrate.send(
                sender=config, app_config=config, verbosity=0, interactive=False, using="default", apps=apps, plan=[]
            )
        assert User.objects.get(username=system.USERNAME).is_bot
        assert UserNotificationPreference.objects.filter(user__username=system.USERNAME).count() == 1


@pytest.mark.django_db
class TestSystemUser:
    def test_it_is_made_again_when_deleted(self):
        User.objects.filter(username=system.USERNAME).delete()
        user = system_user()
        assert user.is_bot and not user.has_usable_password()
        assert preferences(user) == ALL_OFF

    def test_it_is_repaired_when_changed(self):
        user = system_user()
        user.is_bot, user.is_active, user.bot_type = False, False, None
        user.set_password("a password someone set")
        user.save()
        UserNotificationPreference.objects.filter(user=user).update(comment=True, mention=True)

        user = system_user()
        user.refresh_from_db()
        assert user.is_bot and user.is_active and user.bot_type == system.BOT_TYPE
        assert not user.has_usable_password()
        assert preferences(user) == ALL_OFF

    def test_given_a_workspace_it_is_an_active_member(self, workspace):
        user = system_user(workspace)
        member = WorkspaceMember.objects.get(workspace=workspace, member=user)
        assert member.is_active and member.role == ROLE.MEMBER.value

        member.is_active = False
        member.save()
        system_user(workspace)
        system_user(workspace)
        assert WorkspaceMember.objects.filter(workspace=workspace, member=user).count() == 1
        assert WorkspaceMember.objects.get(workspace=workspace, member=user).is_active

    def test_plane_sends_it_marked_as_a_bot(self, workspace, create_user, session_client):
        """Plane's members API lists it, so the web app can show its name on what it did; it is marked
        is_bot, which the web app's member store leaves out of every member list and picker."""
        WorkspaceMember.objects.create(workspace=workspace, member=create_user, role=ROLE.ADMIN.value)
        system_user(workspace)
        response = session_client.get(f"/api/workspaces/{workspace.slug}/members/")
        assert response.status_code == 200
        members = {str(row["member"]["id"]): row["member"] for row in response.json()}
        assert members[str(system_user().id)]["is_bot"] is True
        assert members[str(create_user.id)]["is_bot"] is False


@pytest.mark.django_db
class TestTheHookLeavesItsOwnChangesAlone:
    @pytest.fixture
    def issue(self, workspace, create_user):
        project = Project.objects.create(name="Tasks", identifier="TASK", workspace=workspace, created_by=create_user)
        return Issue.objects.create(
            name="Survey the roof", project=project, workspace=workspace, created_by=create_user, priority="none"
        )

    def test_a_change_by_the_system_user_reaches_no_reaction(self, issue, workspace, create_user, monkeypatch):
        monkeypatch.setattr(hooks, "REACTIONS", {})
        seen = []
        hooks.on_activity("watch")(lambda ws, rows: seen.extend(row.actor_id for row in rows))

        plane_activity(
            issue, "issue.activity.updated", {"priority": "high"}, {"priority": "none"}, system_user(workspace)
        )
        plane_activity(issue, "issue.activity.updated", {"priority": "low"}, {"priority": "high"}, create_user)
        ids = [str(row.id) for row in IssueActivity.objects.filter(issue=issue, field="priority")]
        assert len(ids) == 2

        assert hooks.react(ids) == {"watch": None}
        assert seen == [create_user.id]

    def test_only_its_changes_mean_nothing_to_react_to(self, issue, workspace, monkeypatch):
        monkeypatch.setattr(hooks, "REACTIONS", {})
        hooks.on_activity("watch")(lambda ws, rows: "ran")
        plane_activity(
            issue, "issue.activity.updated", {"priority": "high"}, {"priority": "none"}, system_user(workspace)
        )
        ids = [str(row.id) for row in IssueActivity.objects.filter(issue=issue, field="priority")]
        assert hooks.react(ids) == {}
