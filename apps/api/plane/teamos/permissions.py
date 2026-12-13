# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Who may do what in a workspace: Plane's own workspace role, plus the role map.

A Plane workspace admin may do everything but edit the org chart. Anyone else is what their place in
the role map gives them (rolemap.py); someone who is not in the chart today may do what any Plane member
may. Only the instance admin edits the org chart (its levels, departments, roles and people), and reads
what only an editor of the chart reads. A refusal says why, in words the person can act on.
"""

from zoneinfo import ZoneInfo

from django.utils import timezone
from rest_framework.permissions import BasePermission

from . import audit
from .errors import TeamosError
from .members import is_instance_admin
from .plane import ROLE, Workspace, WorkspaceMember
from .rolemap import PERMISSION_ACTIONS, RoleMap

PLANE_ROLES = {ROLE.ADMIN.value: "admin", ROLE.MEMBER.value: "member", ROLE.GUEST.value: "guest"}
NOT_A_MEMBER = "You are not a member of this workspace."
CHART_EDITOR_ONLY = (
    "You may not edit the org chart: only the instance admin changes its levels, departments, roles and people."
)
DESIGNATION_ASSIGNERS_ONLY = (
    "You may not give members their roles: only the instance admin and the admins of the workspace do."
)


def workspace_today(workspace):
    """Today's date where the workspace is (its time zone in Plane), which decides who is in the chart."""
    return timezone.now().astimezone(ZoneInfo(workspace.timezone or "UTC")).date()


class Access:
    """What one signed-in user may do in one workspace."""

    def __init__(self, user, workspace, plane_role, rolemap):
        self.user = user
        self.workspace = workspace
        self.plane_role = plane_role
        self.rolemap = rolemap
        self.person = rolemap.person_of_user(user.id)
        # The instance admin alone edits the org chart, whatever their role in the workspace or the chart.
        self.edits_chart = is_instance_admin(user.id)
        self.permissions, self.sources = rolemap.permissions(self.person, self.is_admin)

    @classmethod
    def of(cls, user, slug):
        """The user's access to the workspace with this slug, or None when they are not an active member."""
        workspace = Workspace.objects.filter(slug=slug).first()
        if workspace is None or user.is_anonymous:
            return None
        role = (
            WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True)
            .values_list("role", flat=True)
            .first()
        )
        if role is None:
            return None
        from .logins import sync  # logins registers a job, and jobs imports this module

        today = workspace_today(workspace)
        # The chart as the members are now: a login that joined is linked, one that left is out of it.
        sync(workspace, today)
        return cls(user, workspace, role, RoleMap.load(workspace.id, today))

    @property
    def is_admin(self):
        return self.plane_role == ROLE.ADMIN.value

    @property
    def role(self):
        return self.rolemap.roles.get(self.person["role_id"]) if self.person else None

    def can(self, permission):
        return bool(self.permissions[permission])

    def refusal(self, permission):
        """Why the user may not do it, or None when they may."""
        if self.can(permission):
            return None
        action = PERMISSION_ACTIONS[permission]
        if self.person is None:
            return f"You may not {action}: you are not in this workspace's org chart."
        return f"You may not {action}: your role, {self.role['name']}, does not allow it."

    def chart_refusal(self):
        """Why the user may not edit the org chart, or None when they may."""
        return None if self.edits_chart else CHART_EDITOR_ONLY

    @property
    def assigns_designations(self):
        """The super user (the instance admin) and the workspace's admins give members their roles in the chart."""
        return self.edits_chart or self.is_admin

    def designation_refusal(self):
        return None if self.assigns_designations else DESIGNATION_ASSIGNERS_ONLY

    def require_designation_assigner(self):
        """Refuse with 403 and the reason unless the user is the instance admin or an admin of the workspace."""
        reason = self.designation_refusal()
        if reason:
            raise TeamosError(reason, code="not_allowed", status=403)

    def require_chart_editor(self):
        """Refuse with 403 and the reason unless the user is the instance admin."""
        reason = self.chart_refusal()
        if reason:
            raise TeamosError(reason, code="not_allowed", status=403)

    def record(self, area, action, entity_type, entity_id, summary, before=None, after=None):
        """Write an audit row for a change this user made here (audit.record)."""
        return audit.record(self.workspace, self.user, area, action, entity_type, entity_id, summary, before, after)

    def require(self, permission):
        """Refuse with 403 and the reason unless the user may do it."""
        reason = self.refusal(permission)
        if reason:
            raise TeamosError(reason, code="not_allowed", status=403)

    def as_dict(self):
        """What the pages need to show only what the user may use."""
        person, role = self.person, self.role
        department = self.rolemap.department_of(person) if person else None
        return {
            "plane_role": PLANE_ROLES.get(self.plane_role, str(self.plane_role)),
            "person": {
                "id": person["id"],
                "full_name": person["full_name"],
                "role": {"id": role["id"], "name": role["name"]},
                "department": {"id": department["id"], "name": department["name"]} if department else None,
            }
            if person
            else None,
            "permissions": self.permissions,
            "sources": self.sources,
            "visible_departments": self.rolemap.visible_department_ids(person, self.is_admin),
            "assignable_departments": self.rolemap.assignable_department_ids(person, self.is_admin),
        }


class IsWorkspaceMember(BasePermission):
    """The user is an active member of the workspace in the URL (its slug). The view reads what they
    may do there from request.teamos_access."""

    message = NOT_A_MEMBER
    code = "not_a_member"

    def has_permission(self, request, view):
        access = Access.of(request.user, view.kwargs.get("slug"))
        request.teamos_access = access
        return access is not None
