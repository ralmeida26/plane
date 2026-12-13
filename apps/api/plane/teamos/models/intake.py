# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Inbound webhooks (intake_hooks.py): another system posts its own JSON to a hook's address, and the hook
makes, or updates, a work item of its project from it. Each delivery is logged with its result."""

from django.conf import settings
from django.db import models
from django.db.models import F
from django.db.models.functions import Lower

from ..plane import Issue, Project
from .base import PLANE, WorkspaceModel, one_of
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


class DeliveryResult(models.TextChoices):
    CREATED = "created"
    UPDATED = "updated"
    REFUSED = "refused"


class IntakeDelivery(WorkspaceModel):
    """A delivery to a hook, with its result (intake_hooks.record): written once the hook is found, after the
    delivery's own transaction, so a refused one is kept with its reason. Deliveries the rate limit refused, and
    those to an address with no hook, are not logged. body is what was sent, kept only when it carried the
    hook's secret and is at most intake_hooks.BODY_KEPT bytes; sender, the address it came from."""

    hook = models.ForeignKey(IntakeHook, on_delete=models.CASCADE, related_name="deliveries")
    status = models.PositiveSmallIntegerField()
    result = models.CharField(max_length=10)
    code = models.CharField(max_length=40, null=True, blank=True)
    reason = models.TextField(null=True, blank=True)
    work_item = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    external_id = models.CharField(max_length=255, null=True, blank=True)
    sender = models.CharField(max_length=100, null=True, blank=True)
    size = models.PositiveIntegerField(default=0)
    body = models.TextField(null=True, blank=True)

    class Meta:
        db_table = "teamos_intake_delivery"
        constraints = [one_of("result", DeliveryResult, "teamos_intake_delivery_result_check")]
        indexes = [
            models.Index(F("hook"), F("created_at").desc(), name="teamos_intake_delivery_at_idx"),
        ]
