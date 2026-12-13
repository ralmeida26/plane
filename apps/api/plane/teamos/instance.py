# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What God mode reads and does of TeamOS. Plane reads God mode's own session (admin-session-id) for every address
with "instances" in it, so these live under /api/teamos/instances/.

- The workspace limit and where the installation stands, for its Workspaces page. The limit is set in plane.env
  (TEAMOS_MAX_WORKSPACES, workspaces.py), not in God mode.
- People: invite someone new to a workspace and place them in its org chart in one save (name, department, role,
  who they report to, start date), with a review first. It is the org chart's own add (people.PeopleList), sent
  with invite_role, as the instance admin in that workspace: so they must be a member of it, and an admin of it to
  invite (invitations.check_new).
- Structure, from the same page: add a department, a level or a role to a workspace when the one a person needs
  is not there yet. Each is the Structure page's own add (structure.DepartmentList, LevelList, RoleList), sent
  with workspace, as the instance admin in that workspace: so they must be a member who may edit its chart.
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from plane.license.api.permissions import InstanceAdminPermission

from . import invitations
from .people import PeopleList, department_options, level_options, role_options
from .permissions import Access
from .plane import Workspace
from .structure import DepartmentList, LevelList, RoleList, body_of, invalid
from .views import TeamosView
from .workspaces import state


class IsInstanceAdmin(InstanceAdminPermission):
    message = "Only the instance admin reads this, in God mode."


class WorkspaceLimit(TeamosView):
    """GET /api/teamos/instances/workspace-limit/: the limit, how many workspaces there are, and whether no more
    may be created, and why."""

    permission_classes = [IsAuthenticated, IsInstanceAdmin]

    def get(self, request):
        return Response(state(), status=status.HTTP_200_OK)


def why_not(access, workspace):
    """Why the instance admin may not invite and place people in this workspace, or None."""
    if access is None:
        return f"You are not a member of {workspace.name}, so you cannot invite people to it or add them to its chart."
    return invitations.invite_refusal(access.workspace, access.user) or access.chart_refusal()


def in_workspace(request):
    """The workspace named by the body's "workspace" (its slug), and what the instance admin may do there. They
    must be a member of it; each add then checks what it needs, as it does in the web app."""
    slug = body_of(request).get("workspace")
    workspace = Workspace.objects.filter(slug=slug).first() if isinstance(slug, str) and slug else None
    if workspace is None:
        raise invalid("workspace", "Choose the workspace.")
    access = Access.of(request.user, workspace.slug)
    if access is None:
        raise invalid(None, why_not(None, workspace), "not_allowed", 403)
    # The workspace view below reads it from here (WorkspaceEndpoint.access).
    request.teamos_access = access
    return workspace


class InGodMode:
    """A structure add of the web app, sent from God mode with the workspace in its body."""

    permission_classes = [IsAuthenticated, IsInstanceAdmin]

    def post(self, request):
        return super().post(request, in_workspace(request).slug)


class InstanceDepartments(InGodMode, DepartmentList):
    """POST /api/teamos/instances/structure/departments/: structure.DepartmentList's add, with workspace."""


class InstanceLevels(InGodMode, LevelList):
    """POST /api/teamos/instances/structure/levels/: structure.LevelList's add, with workspace."""


class InstanceRoles(InGodMode, RoleList):
    """POST /api/teamos/instances/structure/roles/: structure.RoleList's add, with workspace."""


class InstancePeople(PeopleList):
    """GET /api/teamos/instances/people/?workspace=<slug>: the workspaces, and for the one chosen (the first by
    name when none is) its departments, levels (top first) and roles, today there, how many days an invitation is
    valid, and why the instance admin may not invite there (refusal, or null). POST: invite someone new and place
    them in the chart, the body of people.PeopleList's POST with workspace (its slug) and invite_role; ?review=1
    checks it first."""

    permission_classes = [IsAuthenticated, IsInstanceAdmin]

    def get(self, request):
        workspaces = list(Workspace.objects.order_by("name"))
        slug = request.query_params.get("workspace") or (workspaces[0].slug if workspaces else None)
        workspace = next((w for w in workspaces if w.slug == slug), None)
        out = {
            "workspaces": [{"slug": w.slug, "name": w.name} for w in workspaces],
            "workspace": workspace.slug if workspace else None,
            "valid_days": invitations.VALID_DAYS,
            "today": None,
            "departments": [],
            "levels": [],
            "roles": [],
            "refusal": None,
        }
        if workspace is None:
            out["refusal"] = (
                f"There is no workspace {slug!r}." if workspaces else "There is no workspace yet: create one first."
            )
            return Response(out, status=status.HTTP_200_OK)
        access = Access.of(request.user, workspace.slug)
        out["refusal"] = why_not(access, workspace)
        if access is not None:
            rm = access.rolemap
            out.update(
                today=rm.today, departments=department_options(rm), levels=level_options(rm), roles=role_options(rm)
            )
        return Response(out, status=status.HTTP_200_OK)

    def post(self, request):
        workspace = in_workspace(request)
        if body_of(request).get("invite_role") is None:
            raise invalid("invite_role", "Choose what they may do in the workspace: Admin, Member or Guest.")
        # The org chart's own add, as the instance admin in this workspace.
        return super().post(request, workspace.slug)
