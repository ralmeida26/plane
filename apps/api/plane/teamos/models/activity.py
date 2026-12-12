# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The audit trail, the workspace and installation settings, saved filters and notifications. Rebuilt from
test-plane's custom_audit, custom_setting, custom_saved_filter, custom_notification and
custom_notification_pref; the installation settings were environment variables there (MAX_WORKSPACES).
"""

from django.conf import settings
from django.db import models
from django.db.models import F
from django.db.models.functions import Lower

from ..plane import Issue
from .base import PLANE, TeamosModel, WorkspaceModel, one_of


class InstanceSetting(TeamosModel):
    """A setting of the whole installation, set in God mode (God mode › TeamOS), one row per key. A key
    without a row has its default (workspaces.py has the workspace limit's)."""

    key = models.CharField(max_length=255, unique=True)
    value = models.JSONField()
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name=PLANE)

    class Meta:
        db_table = "teamos_instance_setting"


class AuditArea(models.TextChoices):
    CHART = "chart"
    TICKETS = "tickets"
    SETTINGS = "settings"
    # Plane's own workspace and project settings pages.
    WORKSPACE = "workspace"
    PROJECT = "project"


class Audit(WorkspaceModel):
    """Who changed what and when, with the values before and after. created_at is when: the clock at
    each save, so rows written by one request keep their order."""

    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    # The name at the time, kept after the login is gone.
    actor_name = models.CharField(max_length=255, null=True, blank=True)
    area = models.CharField(max_length=20, choices=AuditArea.choices)
    action = models.CharField(max_length=255)
    entity_type = models.CharField(max_length=255)
    entity_id = models.UUIDField(null=True, blank=True)
    summary = models.TextField()
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "teamos_audit"
        constraints = [one_of("area", AuditArea, "teamos_audit_area_check")]
        indexes = [
            models.Index(F("workspace"), F("created_at").desc(), name="teamos_audit_at_idx"),
            models.Index(fields=["entity_id"], name="teamos_audit_entity_idx"),
        ]


class Setting(WorkspaceModel):
    """A workspace setting (a limit or a threshold), one row per key."""

    key = models.CharField(max_length=255)
    value = models.JSONField()

    class Meta:
        db_table = "teamos_setting"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "key"],
                name="teamos_setting_key_unique",
                violation_error_message="This setting already has a value in this workspace.",
            )
        ]


class SavedFilter(WorkspaceModel):
    """A person's saved ticket filter, shown on the home page when pinned."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name=PLANE)
    name = models.CharField(max_length=255)
    filter = models.JSONField(default=dict)
    pinned = models.BooleanField(default=False)

    class Meta:
        db_table = "teamos_saved_filter"
        constraints = [
            models.UniqueConstraint(
                F("workspace"),
                F("user"),
                Lower("name"),
                name="teamos_saved_filter_name_unique",
                violation_error_message="You already have a saved filter with this name.",
            ),
        ]


class Channel(models.TextChoices):
    IN_APP = "in_app"
    EMAIL = "email"
    BOTH = "both"


class Notification(WorkspaceModel):
    """One message in a person's in-app inbox. dedupe_key makes each event tell a person once, for
    example overdue:<work item>:<deadline>. created_at is the clock at the save, as in Audit."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name=PLANE)
    kind = models.CharField(max_length=64)
    title = models.TextField()
    body = models.TextField(null=True, blank=True)
    issue = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    link = models.TextField(null=True, blank=True)
    dedupe_key = models.TextField()
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.IN_APP)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_notification"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user", "dedupe_key"],
                name="teamos_notification_dedupe_unique",
                violation_error_message="This notification has already been sent.",
            ),
            one_of("channel", Channel, "teamos_notification_channel_check"),
        ]
        indexes = [
            models.Index(F("workspace"), F("user"), F("created_at").desc(), name="teamos_notification_inbox_idx"),
        ]


class NotificationPref(WorkspaceModel):
    """How a person wants to be told (in app, by email, or both), and the kinds they switched off."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name=PLANE)
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.IN_APP)
    muted = models.JSONField(default=list)

    class Meta:
        db_table = "teamos_notification_pref"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "user"],
                name="teamos_notification_pref_unique",
                violation_error_message="This person already has notification preferences in this workspace.",
            ),
            one_of("channel", Channel, "teamos_notification_pref_channel_check"),
        ]
