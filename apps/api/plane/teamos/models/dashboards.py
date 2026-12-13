# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboards made of widgets. test-plane had one Dashboard page (static/dashboard.html), the same for
everyone, with no table; here people make as many as they need, and each is kept as data: the dashboard,
and its widgets with their kind, settings and place. A widget's figures are never stored: they are counted
from Plane's tables when it is shown (widgets.py)."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from ..plane import Project
from .base import PLANE, WorkspaceModel, one_of

# A widget's width, in twelfths of the dashboard's width (a quarter, a third, a half, two thirds, all of it),
# and its height, in rows.
WIDTHS = (3, 4, 6, 8, 12)
HEIGHTS = (1, 2, 3, 4)


class Sharing(models.TextChoices):
    PRIVATE = "private"  # only its owner sees it
    WORKSPACE = "workspace"  # every member of the workspace sees it


class Dashboard(WorkspaceModel):
    """A dashboard someone made. Its owner changes it; when shared, an admin of the workspace may too, so one
    that outlives its owner's place can still be kept. Its project, picked when it is made, is the one project
    every widget of it counts; none: all the projects of whoever is looking."""

    name = models.CharField(max_length=120)
    description = models.TextField(null=True, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name=PLANE)
    sharing = models.CharField(max_length=20, choices=Sharing.choices, default=Sharing.PRIVATE)
    project = models.ForeignKey(Project, null=True, blank=True, on_delete=models.SET_NULL, related_name=PLANE)

    class Meta:
        db_table = "teamos_dashboard"
        constraints = [
            one_of("sharing", Sharing, "teamos_dashboard_sharing_check"),
            models.UniqueConstraint(
                F("workspace"),
                F("owner"),
                Lower("name"),
                name="teamos_dashboard_name_unique",
                violation_error_message="You already have a dashboard with this name.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "sharing"], name="teamos_dashboard_sharing_idx")]


class Widget(WorkspaceModel):
    """One widget of a dashboard: its kind (widgets.KINDS), its title, its settings (which work items it
    counts, and how), and its place: position in the dashboard's order, width and height."""

    dashboard = models.ForeignKey(Dashboard, on_delete=models.CASCADE, related_name="widgets")
    kind = models.CharField(max_length=40)
    title = models.CharField(max_length=120)
    config = models.JSONField(default=dict)
    position = models.PositiveSmallIntegerField(default=0)
    # Plain numbers: the checks below bound them (Postgres would give a positive one a check of the same name).
    width = models.SmallIntegerField(default=3)
    height = models.SmallIntegerField(default=1)

    class Meta:
        db_table = "teamos_widget"
        constraints = [
            models.CheckConstraint(
                condition=Q(width__in=WIDTHS),
                name="teamos_widget_width_check",
                violation_error_message="A widget is 3, 4, 6, 8 or 12 twelfths of the dashboard wide.",
            ),
            models.CheckConstraint(
                condition=Q(height__gte=HEIGHTS[0], height__lte=HEIGHTS[-1]),
                name="teamos_widget_height_check",
                violation_error_message="A widget is 1 to 4 rows high.",
            ),
        ]
        indexes = [models.Index(fields=["dashboard", "position"], name="teamos_widget_order_idx")]
