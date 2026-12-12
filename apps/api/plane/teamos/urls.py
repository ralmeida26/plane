# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The TeamOS API, served under /api/teamos/ (plane/urls.py includes it)."""

from django.urls import path

from .views import MyAccessEndpoint, TeamosEndpoint

urlpatterns = [
    path("", TeamosEndpoint.as_view(), name="teamos"),
    path("workspaces/<str:slug>/me/", MyAccessEndpoint.as_view(), name="teamos-me"),
]
