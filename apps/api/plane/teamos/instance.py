# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The settings of the whole installation, for God mode (God mode › TeamOS). Plane reads God mode's own
session (admin-session-id) for every address with "instances" in it, so these live under
/api/teamos/instances/."""

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from plane.license.api.permissions import InstanceAdminPermission

from .errors import TeamosError
from .models import InstanceSetting
from .views import TeamosView
from .workspaces import HIGHEST_LIMIT, WORKSPACE_LIMIT, refresh_instance, state


class IsInstanceAdmin(InstanceAdminPermission):
    message = "Only the instance admin may read or change the settings of this installation, in God mode."


class InstanceSettings(TeamosView):
    """GET and PATCH /api/teamos/instances/settings/: the settings of the whole installation, for God mode.
    Plane reads God mode's own session for an address with "instances" in it."""

    permission_classes = [IsAuthenticated, IsInstanceAdmin]

    def get(self, request):
        return Response(state(), status=status.HTTP_200_OK)

    def patch(self, request):
        if WORKSPACE_LIMIT in request.data:
            value = request.data[WORKSPACE_LIMIT]
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= HIGHEST_LIMIT:
                raise TeamosError(
                    f"Type a whole number from 0 to {HIGHEST_LIMIT}: how many workspaces this installation may "
                    "hold, or 0 for no limit.",
                    code="invalid_workspace_limit",
                )
            InstanceSetting.objects.update_or_create(
                key=WORKSPACE_LIMIT, defaults={"value": value, "updated_by": request.user}
            )
            refresh_instance()
        return Response(state(), status=status.HTTP_200_OK)
