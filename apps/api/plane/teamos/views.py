# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from rest_framework import status
from rest_framework.response import Response

from plane.app.views.base import BaseAPIView


class TeamosEndpoint(BaseAPIView):
    """GET /api/teamos/: shows that TeamOS is installed, to a signed-in user.

    BaseAPIView is Plane's own: Plane's session sign-in, and 401 for a request without one.
    """

    def get(self, request):
        return Response({"name": "TeamOS"}, status=status.HTTP_200_OK)
