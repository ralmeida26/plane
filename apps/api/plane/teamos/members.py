# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The instance admin's place in a workspace: their role there cannot be changed, and they cannot be
removed from it or leave it. Rebuilt from test-plane's org/members.py, which checked Plane's three
requests in its proxy.

Plane lets any admin of a workspace change any other member's role and remove them, the instance admin
included, and lets every member leave. The instance admin set the installation up, and creates its
workspaces in God mode: a second admin could otherwise make them a guest or put them out, and they
could leave by mistake. Plane's member views (app/views/workspace/member.py) call these in marked
lines, before their own checks, so this reason is the one given; everything else stays Plane's (who
may change roles or remove members at all, the last admin, the only admin of a project).

An account that is deactivated altogether, and project roles, stay Plane's.
"""

from rest_framework import status
from rest_framework.response import Response

from .plane import InstanceAdmin, WorkspaceMember

LOCKED = "INSTANCE_ADMIN_LOCKED"
ROLE_LOCKED = "This member is the instance admin. The instance admin's role in a workspace cannot be changed."
REMOVE_LOCKED = "This member is the instance admin. The instance admin cannot be removed from a workspace."
LEAVE_LOCKED = "You are the instance admin. The instance admin cannot leave a workspace."


def is_instance_admin(user_id):
    return InstanceAdmin.objects.filter(user_id=user_id).exists()


def _refusal(membership, message):
    """None, or 403 with the reason when the membership is an instance admin's."""
    if not is_instance_admin(membership.member_id):
        return None
    return Response({"error": message, "error_code": LOCKED}, status=status.HTTP_403_FORBIDDEN)


def refuse_role_change(membership):
    return _refusal(membership, ROLE_LOCKED)


def refuse_removal(membership):
    return _refusal(membership, REMOVE_LOCKED)


def refuse_leaving(membership):
    return _refusal(membership, LEAVE_LOCKED)


def instance_admins_of(workspace):
    """The user ids of the workspace's active members who are instance admins, for its Members settings."""
    admins = InstanceAdmin.objects.values_list("user_id", flat=True)
    return sorted(
        str(user_id)
        for user_id in WorkspaceMember.objects.filter(
            workspace=workspace, is_active=True, member_id__in=admins
        ).values_list("member_id", flat=True)
    )
