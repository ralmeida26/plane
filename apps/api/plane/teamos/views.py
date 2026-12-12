# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from plane.app.views.base import BaseAPIView

from .permissions import IsWorkspaceMember


class TeamosEndpoint(BaseAPIView):
    """GET /api/teamos/: shows that TeamOS is installed, to a signed-in user.

    BaseAPIView is Plane's own: Plane's session sign-in, and 401 for a request without one.
    """

    def get(self, request):
        return Response({"name": "TeamOS"}, status=status.HTTP_200_OK)


class WorkspaceEndpoint(BaseAPIView):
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
