# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What God mode reads of TeamOS. Plane reads God mode's own session (admin-session-id) for every address
with "instances" in it, so these live under /api/teamos/instances/.

- The workspace limit and where the installation stands, for its Workspaces page. The limit is set in plane.env
  (TEAMOS_MAX_WORKSPACES, workspaces.py), not in God mode.
"""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from plane.license.api.permissions import InstanceAdminPermission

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
