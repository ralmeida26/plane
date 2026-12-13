# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.urls import Resolver404, resolve
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from plane.app.views.base import BaseAPIView

from . import audit, invitations, members, work_items, workspace_settings
from .errors import TeamosError, error_response
from .permissions import IsWorkspaceMember


class TeamosView(BaseAPIView):
    """The base of every TeamOS view. BaseAPIView is Plane's own: Plane's session sign-in, and 401 for a
    request without one. Every error comes back in one shape, with the real reason (errors.py)."""

    def handle_exception(self, exc):
        return error_response(exc, self)


class TeamosEndpoint(TeamosView):
    """GET /api/teamos/: shows that TeamOS is installed, to a signed-in user."""

    def get(self, request):
        return Response({"name": "TeamOS"}, status=status.HTTP_200_OK)


class WorkspaceEndpoint(TeamosView):
    """A view of one workspace, under /api/teamos/workspaces/<slug>/. Only its active members get in;
    anyone else gets 403 with the reason. self.access says what the user may do there."""

    permission_classes = [IsAuthenticated, IsWorkspaceMember]

    @property
    def access(self):
        return self.request.teamos_access


class MyAccessEndpoint(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/me/: what the signed-in user may do in the workspace, so a page
    shows only what they can use. The server still checks every change."""

    def get(self, request, slug):
        return Response(self.access.as_dict(), status=status.HTTP_200_OK)


class AuditEndpoint(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/audit/: the audit trail, newest first, for whoever may manage the
    company set-up, and for the instance admin (the Structure page's Logs): our own rows with Plane's history
    of the Tasks project (area "tickets"). Query: area, entity, from, to, q, before, limit (audit.trail)."""

    def get(self, request, slug):
        if not self.access.edits_chart:
            self.access.require("can_edit_chart")
        entries, next_before = audit.trail(self.access.workspace, request.query_params)
        return Response({"entries": entries, "next_before": next_before}, status=status.HTTP_200_OK)


class InvitationsEndpoint(WorkspaceEndpoint):
    """For Plane's Members settings page, whose invitations only a workspace admin sees and changes."""

    def require_admin(self):
        if not self.access.is_admin:
            raise TeamosError(
                "Only an admin of the workspace sees its invitations and sends them again, as in Plane's "
                "Members settings.",
                code="not_allowed",
                status=403,
            )


class InvitationList(InvitationsEndpoint):
    """GET /api/teamos/workspaces/<slug>/invitations/: the invitations with when each was sent and expires,
    newest first, and how many days an invitation is valid for (invitations.py)."""

    def get(self, request, slug):
        self.require_admin()
        return Response(invitations.pending(self.access.workspace), status=status.HTTP_200_OK)


class InvitationResend(InvitationsEndpoint):
    """POST /api/teamos/workspaces/<slug>/invitations/<id>/resend/: "Resend invite" in the Members settings.
    A new invitation to the same address with the same role, valid for its days again; the earlier link
    stops working."""

    def post(self, request, slug, invitation_id):
        self.require_admin()
        return Response(invitations.resend(self.access.workspace, request, invitation_id), status=status.HTTP_200_OK)


class InstanceAdminsEndpoint(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/instance-admins/: {"user_ids"} of the members who are instance
    admins, whose role, removal and leaving Plane's Members settings lock (members.py), and "is_super_user": whether
    the signed-in user is one."""

    def get(self, request, slug):
        return Response(
            {
                "user_ids": members.instance_admins_of(self.access.workspace),
                # Whether the signed-in user is the super user, who alone invites, promotes and changes admins.
                "is_super_user": self.access.edits_chart,
            },
            status=status.HTTP_200_OK,
        )


class MemberReactivate(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/members/<user_id>/reactivate/: bring back a member who was removed
    (deactivated), with the role they had (members.reactivate). An admin may; only the super user brings back an
    admin."""

    def post(self, request, slug, user_id):
        return Response(members.reactivate(self.access, user_id, request), status=status.HTTP_200_OK)


class SettingsEndpoint(WorkspaceEndpoint):
    """GET, PATCH /api/teamos/workspaces/<slug>/settings/: the workspace's own settings, each with its value,
    default, label and limits, and the company's word for a level (workspace_settings.py). Every member reads
    them; an admin of the workspace or a role that may manage the company set-up changes them, and each change is
    written to the audit trail."""

    def get(self, request, slug):
        return Response(workspace_settings.listing(self.access), status=status.HTTP_200_OK)

    def patch(self, request, slug):
        return Response(workspace_settings.change(self.access, request.data), status=status.HTTP_200_OK)


class NoSuchEndpoint(TeamosView):
    """Any other address under /api/teamos/: 404 in the same shape, not Django's HTML page."""

    def refuse(self, request, *args, **kwargs):
        if not request.path.endswith("/"):
            try:
                match = resolve(request.path + "/")
            except Resolver404:
                match = None
            if match and getattr(match.func, "view_class", None) is not NoSuchEndpoint:
                raise NotFound(f"Add a slash at the end of the address: {request.path}/")
        raise NotFound("There is no TeamOS API at this address.")

    get = post = put = patch = delete = refuse


class WorkItemFieldsEndpoint(WorkspaceEndpoint):
    """GET, PATCH /api/teamos/workspaces/<slug>/projects/<project_id>/work-items/<issue_id>/fields/: a work
    item's template fields, and a change to some of them ({"values": {field key: value}})."""

    def get(self, request, slug, project_id, issue_id):
        project = work_items.project_of(self.access, project_id)
        work_items.require_read(self.access, project)
        return Response(
            {"fields": work_items.listing(work_items.work_item_of(self.access, project, issue_id))},
            status=status.HTTP_200_OK,
        )

    def patch(self, request, slug, project_id, issue_id):
        project = work_items.project_of(self.access, project_id)
        issue = work_items.work_item_of(self.access, project, issue_id)
        work_items.require_edit(self.access, project, issue)
        return Response(work_items.change(self.access, project, issue, request.data), status=status.HTTP_200_OK)
