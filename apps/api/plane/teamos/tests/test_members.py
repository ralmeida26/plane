# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The instance admin's place in a workspace: a locked role, not removed, not leaving (members.py, and the
marked lines in Plane's member views). The `workspace` fixture's owner, signed in as `session_client`, is a
second admin of the workspace."""

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, WorkspaceMember
from plane.license.models import Instance, InstanceAdmin
from plane.teamos.members import (
    ADMIN_REMOVE_LOCKED,
    LEAVE_LOCKED,
    REMOVE_LOCKED,
    ROLE_CHANGE_SUPER_USER,
    ROLE_LOCKED,
)


def locked(message):
    return 403, {"error": message, "error_code": "INSTANCE_ADMIN_LOCKED"}


def super_user_only(message):
    return 403, {"error": message, "error_code": "SUPER_USER_ONLY"}


@pytest.fixture
def root(workspace):
    """The instance admin, an admin of the workspace too, and a client signed in as them."""
    instance = Instance.objects.create(
        instance_name="", instance_id="teamos-test", current_version="0", last_checked_at=timezone.now()
    )
    user = User.objects.create(email="root@teamos.invalid", username="root")
    InstanceAdmin.objects.create(instance=instance, user=user, role=20)
    membership = WorkspaceMember.objects.create(workspace=workspace, member=user, role=20)
    client = APIClient()
    client.force_authenticate(user=user)
    return membership, client


@pytest.fixture
def member(workspace):
    user = User.objects.create(email="member@teamos.invalid", username="member")
    return WorkspaceMember.objects.create(workspace=workspace, member=user, role=15)


def answer(response):
    return response.status_code, (response.json() if response.content else None)


def members(workspace):
    return f"/api/workspaces/{workspace.slug}/members/"


@pytest.mark.django_db
class TestLockedRole:
    def test_another_admin_cannot_change_it(self, workspace, session_client, root):
        membership, _ = root
        assert answer(
            session_client.patch(f"{members(workspace)}{membership.id}/", {"role": 5}, format="json")
        ) == locked(ROLE_LOCKED)
        membership.refresh_from_db()
        assert membership.role == 20

    def test_the_instance_admin_is_given_this_reason_too(self, workspace, root):
        membership, client = root
        assert answer(client.patch(f"{members(workspace)}{membership.id}/", {"role": 15}, format="json")) == locked(
            ROLE_LOCKED
        )

    def test_only_the_instance_admin_changes_another_member_s_role(self, workspace, session_client, root, member):
        refused = session_client.patch(f"{members(workspace)}{member.id}/", {"role": 5}, format="json")
        assert answer(refused) == super_user_only(ROLE_CHANGE_SUPER_USER)
        member.refresh_from_db()
        assert member.role == 15
        _, client = root
        assert client.patch(f"{members(workspace)}{member.id}/", {"role": 5}, format="json").status_code == 200
        member.refresh_from_db()
        assert member.role == 5


@pytest.mark.django_db
class TestNotRemoved:
    def test_another_admin_cannot_remove_the_instance_admin(self, workspace, session_client, root):
        membership, _ = root
        assert answer(session_client.delete(f"{members(workspace)}{membership.id}/")) == locked(REMOVE_LOCKED)
        membership.refresh_from_db()
        assert membership.is_active

    def test_another_member_is_still_removed(self, workspace, session_client, root, member):
        assert session_client.delete(f"{members(workspace)}{member.id}/").status_code == 204
        member.refresh_from_db()
        assert not member.is_active


@pytest.mark.django_db
class TestNotLeaving:
    def test_the_instance_admin_cannot_leave(self, workspace, root):
        membership, client = root
        assert answer(client.post(f"{members(workspace)}leave/")) == locked(LEAVE_LOCKED)
        membership.refresh_from_db()
        assert membership.is_active

    def test_another_admin_still_leaves(self, workspace, session_client, root, create_user):
        assert session_client.post(f"{members(workspace)}leave/").status_code == 204
        assert not WorkspaceMember.objects.get(workspace=workspace, member=create_user).is_active

    def test_an_instance_admin_no_longer_is_one_once_removed_as_such(self, workspace, session_client, root):
        # Their place is no longer locked: they are an admin like any other, whom only the super user removes.
        membership, _ = root
        InstanceAdmin.objects.filter(user_id=membership.member_id).delete()
        refused = session_client.delete(f"{members(workspace)}{membership.id}/")
        assert answer(refused) == super_user_only(ADMIN_REMOVE_LOCKED)


@pytest.mark.django_db
class TestWhoIsLocked:
    def test_a_member_sees_which_members_are_instance_admins(self, workspace, root, member):
        membership, _ = root
        client = APIClient()
        client.force_authenticate(user=member.member)
        response = client.get(f"/api/teamos/workspaces/{workspace.slug}/instance-admins/")
        assert answer(response) == (200, {"user_ids": [str(membership.member_id)], "is_super_user": False})

    def test_someone_outside_the_workspace_is_refused(self, workspace, root):
        client = APIClient()
        client.force_authenticate(user=User.objects.create(email="else@teamos.invalid", username="else"))
        assert client.get(f"/api/teamos/workspaces/{workspace.slug}/instance-admins/").status_code == 403
