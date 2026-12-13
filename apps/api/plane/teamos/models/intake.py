# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Inbound webhooks (intake_hooks.py): another system posts its own JSON to a hook's address, and the hook
makes, or updates, a work item of its project from it. Each delivery is logged with its result.

A hook is also the one standard way in for any outside source (intake_sources.py): an adapter reads the
source's own shape (plain JSON, Notion), a hook can pull records on a schedule instead of waiting for them,
and hooks that share a match key work on the same work items (a clock-in hook makes one, a clock-out hook
finishes it)."""

from django.conf import settings
from django.db import models
from django.db.models import F
from django.db.models.functions import Lower

from ..plane import Issue, Project
from .base import PLANE, WorkspaceModel, one_of
from .templates import WorkItemTemplate


class HookMode(models.TextChoices):
    # Make a work item, or update the one made before for the same external id.
    UPSERT = "upsert"
    # Only make: a record whose external id has a work item already is refused.
    CREATE = "create"
    # Only update: a record whose external id has no work item yet is refused (a clock-out).
    UPDATE = "update"


class HookAdapter(models.TextChoices):
    # The sender's JSON as it is.
    JSON = "json"
    # Notion: pages of a database, pulled or announced by Notion's webhooks, with their properties made plain.
    NOTION = "notion"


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
    # What a record may do (HookMode), and which hooks' work items it finds by external id: those with the same
    # match key in the project, or (none) only this hook's own.
    mode = models.CharField(max_length=10, default=HookMode.UPSERT)
    match_key = models.CharField(max_length=64, null=True, blank=True)
    # How the source's data is read (HookAdapter), and where its records are in it: a dotted path to a list
    # ("results"), or none for one record that is the whole body.
    adapter = models.CharField(max_length=10, default=HookAdapter.JSON)
    records_path = models.CharField(max_length=200, null=True, blank=True)
    # A signed sender (Notion, GitHub and the like) instead of the bearer secret: {"header": …, "prefix": …},
    # and the key the signature is made with, encrypted. {} : the bearer secret.
    signature = models.JSONField(default=dict, blank=True)
    signing_key = models.TextField(null=True, blank=True)
    # A token Notion sent to verify a new subscription, kept until an admin copies it into Notion.
    pending_verification = models.TextField(null=True, blank=True)
    # What the hook sends to the source when it fetches from it, encrypted JSON ({"token": …} for Notion,
    # {"header": …, "value": …} for any JSON API).
    credentials = models.TextField(null=True, blank=True)
    # Pulling on a schedule (intake_sources.PULL_KEYS); {} : the hook only takes deliveries.
    pull = models.JSONField(default=dict, blank=True)
    pulled_at = models.DateTimeField(null=True, blank=True)
    pull_state = models.JSONField(default=dict, blank=True)
    pull_error = models.TextField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )

    class Meta:
        db_table = "teamos_intake_hook"
        constraints = [
            one_of("mode", HookMode, "teamos_intake_hook_mode_check"),
            one_of("adapter", HookAdapter, "teamos_intake_hook_adapter_check"),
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
    # Taken and nothing done: a verification, an event the hook does not act on.
    IGNORED = "ignored"


class DeliveryChannel(models.TextChoices):
    PUSH = "push"
    PULL = "pull"


class IntakeDelivery(WorkspaceModel):
    """A delivery to a hook, with its result (intake_hooks.record): written once the hook is found, after the
    delivery's own transaction, so a refused one is kept with its reason. Deliveries the rate limit refused, and
    those to an address with no hook, are not logged. A delivery of several records, and a pull, log a row for
    each record; channel says which way it came. body is what was sent, kept only when it carried the
    hook's secret and is at most intake_hooks.BODY_KEPT bytes; sender, the address it came from."""

    hook = models.ForeignKey(IntakeHook, on_delete=models.CASCADE, related_name="deliveries")
    channel = models.CharField(max_length=10, default=DeliveryChannel.PUSH)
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
        constraints = [
            one_of("result", DeliveryResult, "teamos_intake_delivery_result_check"),
            one_of("channel", DeliveryChannel, "teamos_intake_delivery_channel_check"),
        ]
        indexes = [
            models.Index(F("hook"), F("created_at").desc(), name="teamos_intake_delivery_at_idx"),
        ]
