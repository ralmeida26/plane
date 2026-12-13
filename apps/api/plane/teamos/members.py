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

The super user. The instance admin is the company's super user: only they may make someone an admin of the
workspace or change what an admin may do. Plane lets any admin invite another admin, promote a member to
admin, demote an admin and remove one. These are refused for anyone but the instance admin, in marked lines
of Plane's views, after the lock above: inviting as an admin and changing a pending invitation to admin
(refuse_admin_invite; the web app's invite view and the public API's), changing an admin's role or making
someone an admin (refuse_admin_role_change), and removing, that is deactivating, an admin
(refuse_admin_removal). reactivate() brings back a member who was removed, with the role they had, under the
same rules. Since the instance admin cannot be removed or demoted, the last super user stays.

An account that is deactivated altogether, and project roles, stay Plane's.
"""

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from . import audit
from .errors import TeamosError
from .plane import ROLE, InstanceAdmin, User, WorkspaceMember, invalidate_cache_directly

LOCKED = "INSTANCE_ADMIN_LOCKED"
ROLE_LOCKED = "This member is the instance admin. The instance admin's role in a workspace cannot be changed."
REMOVE_LOCKED = "This member is the instance admin. The instance admin cannot be removed from a workspace."
LEAVE_LOCKED = "You are the instance admin. The instance admin cannot leave a workspace."

SUPER_USER_ONLY = "SUPER_USER_ONLY"
INVITE_ADMIN = (
    "Only the super user (the instance admin) can invite someone as an admin. Invite them as a member, or ask "
    "the instance admin to invite them as an admin."
)
PROMOTE_ADMIN = "Only the super user (the instance admin) can make a member an admin."
ADMIN_ROLE_LOCKED = "This member is an admin. Only the super user (the instance admin) can change an admin's role."
ADMIN_REMOVE_LOCKED = "This member is an admin. Only the super user (the instance admin) can deactivate an admin."
ADMIN_REACTIVATE_LOCKED = "This member was an admin. Only the super user (the instance admin) can reactivate an admin."
REACTIVATED = "member_reactivated"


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


# ---- what only the super user may do -----------------------------------------------------------
def _role(value, default=ROLE.GUEST.value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _super_user_only(user, message):
    """None for the instance admin; else 403 with the reason."""
    if is_instance_admin(user.id):
        return None
    return Response({"error": message, "error_code": SUPER_USER_ONLY}, status=status.HTTP_403_FORBIDDEN)


def refuse_admin_invite(user, roles):
    """None, or the refusal when someone other than the super user invites as an admin (any of the roles)."""
    if not any(_role(role) >= ROLE.ADMIN.value for role in roles):
        return None
    return _super_user_only(user, INVITE_ADMIN)


def refuse_admin_role_change(user, membership, role):
    """None, or the refusal when someone other than the super user changes an admin's role or makes a member
    an admin."""
    if membership.role >= ROLE.ADMIN.value:
        return _super_user_only(user, ADMIN_ROLE_LOCKED)
    if _role(role, default=membership.role) >= ROLE.ADMIN.value:
        return _super_user_only(user, PROMOTE_ADMIN)
    return None


def refuse_admin_removal(user, membership):
    """None, or the refusal when someone other than the super user removes (deactivates) an admin."""
    if membership.role < ROLE.ADMIN.value:
        return None
    return _super_user_only(user, ADMIN_REMOVE_LOCKED)


# ---- reactivating ---------------------------------------------------------------------------------
def reactivate(access, user_id, request):
    """Bring back a member of the workspace who was removed (deactivated), with the role they had. An admin of
    the workspace may; only the super user brings back an admin. Their project memberships stay as Plane left
    them: a project's admins add them again. Returns the member as {"id", "member_id", "role", "is_active"}."""
    if not access.is_admin:
        raise TeamosError("Only an admin of the workspace can reactivate a member.", code="not_allowed", status=403)
    workspace = access.workspace
    with transaction.atomic():
        membership = (
            WorkspaceMember.objects.select_for_update()
            .select_related("member")
            .filter(workspace=workspace, member_id=user_id, member__is_bot=False)
            .first()
        )
        if membership is None:
            raise TeamosError("This person was never a member of the workspace.", code="not_found", status=404)
        if membership.is_active:
            raise TeamosError(
                f"{membership.member.email} is already an active member of the workspace.",
                code="conflict",
                status=409,
            )
        if membership.role >= ROLE.ADMIN.value and not is_instance_admin(access.user.id):
            raise TeamosError(ADMIN_REACTIVATE_LOCKED, code="not_allowed", status=403)
        if not User.objects.filter(pk=membership.member_id, is_active=True).exists():
            raise TeamosError(
                f"The account of {membership.member.email} is deactivated in God mode. Ask the instance admin to "
                "turn it back on first.",
                code="conflict",
                status=409,
            )
        membership.is_active = True
        membership.save(update_fields=["is_active", "updated_at"])
        audit.record(
            workspace,
            access.user,
            "workspace",
            REACTIVATED,
            "member",
            membership.member_id,
            f"Reactivated {membership.member.email} in the workspace",
            before={"is_active": False, "role": membership.role},
            after={"is_active": True, "role": membership.role},
        )
    for path in (f"/api/workspaces/{workspace.slug}/members/", "/api/users/me/workspaces/"):
        invalidate_cache_directly(path=path, user=False, request=request, multiple=True)
    return {
        "id": str(membership.id),
        "member_id": str(membership.member_id),
        "role": membership.role,
        "is_active": True,
    }
