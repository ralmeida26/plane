# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The TeamOS API, served under /api/teamos/ (plane/urls.py includes it)."""

from django.urls import path, re_path

from .views import AuditEndpoint, MyAccessEndpoint, NoSuchEndpoint, TeamosEndpoint

urlpatterns = [
    path("", TeamosEndpoint.as_view(), name="teamos"),
    path("workspaces/<str:slug>/me/", MyAccessEndpoint.as_view(), name="teamos-me"),
    path("workspaces/<str:slug>/audit/", AuditEndpoint.as_view(), name="teamos-audit"),
    # Last: any other address under /api/teamos/ gets a 404 in TeamOS's error shape.
    re_path(r"^.*$", NoSuchEndpoint.as_view(), name="teamos-no-such-endpoint"),
]
