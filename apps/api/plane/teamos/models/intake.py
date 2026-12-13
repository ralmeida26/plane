# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Inbound webhooks (intake_hooks.py): another system posts its own JSON to a hook's address, and the hook
makes, or updates, a work item of its project from it."""

from django.conf import settings
from django.db import models
from django.db.models import F
from django.db.models.functions import Lower

from ..plane import Project
from .base import PLANE, WorkspaceModel
from .templates import WorkItemTemplate


class IntakeHook(WorkspaceModel):
    """A hook of one project: its address is /api/teamos/hooks/<id>/, and a delivery must carry its secret.
    Only the secret's SHA-256 is kept (and its last four characters, so people can tell two apart), as
    test-plane kept its intake keys: it is shown once, when it is made. mapping says where each part of the
    work item is in the sender's JSON (intake_hooks.clean_mapping); template, which template's fields and rules
    apply (none: the project's default when the delivery comes)."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name=PLANE)
    name = models.CharField(max_length=120)
    about = models.TextField(null=True, blank=True)
    template = models.ForeignKey(WorkItemTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    mapping = models.JSONField(default=dict)
    secret_hash = models.CharField(max_length=64)
    secret_hint = models.CharField(max_length=4)
    secret_made_at = models.DateTimeField()
    paused = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )

    class Meta:
        db_table = "teamos_intake_hook"
        constraints = [
            models.UniqueConstraint(
                F("project"),
                Lower("name"),
                name="teamos_intake_hook_name_unique",
                violation_error_message="This project already has a hook with this name.",
            ),
        ]
