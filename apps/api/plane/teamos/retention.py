# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""How long TeamOS keeps what grows every day: the audit trail (its events), the inbox's notifications, and the
delivery logs of the intake hooks. Each is a workspace setting in days (workspace_settings.py), 0 = kept for ever,
and a scheduled job of its own (jobs.py) removes what is older. Replaces test-plane's pruning (org/rules.py,
prune_processed), which forgot handled activity ids: TeamOS keeps none (hooks.py), so what grows here is ours.

  audit_days         changes in the audit trail; 0 by default, since the trail is the company's evidence
  notification_days  notifications, read or not; 90 by default
  delivery_days      a hook's deliveries, with what was sent; 30 by default

The cut is the start of the workspace's day, so a row is kept for that many whole days, and every pass of a day
removes up to the same moment: the first pass of the day removes what has come of age, the others find nothing.
A pass removes at most BATCH rows of each; what is left goes on the next pass, five minutes later.

A notification a job would send again is kept while it would: an overdue notice (KEEPS_WHILE_OPEN) while its work
item is still open, since the rule tells once per task and deadline by the notification it finds. Removing audit
rows writes one audit row, by the System, saying what went and from when; the others write none.

Plane's own logs (API activity, webhook deliveries, email) are not ours: Plane removes them after the days its
environment says (API_ACTIVITY_LOG_RETENTION_DAYS, WEBHOOK_LOG_RETENTION_DAYS, EMAIL_LOG_RETENTION_DAYS).
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from . import audit, jobs, workspace_settings
from .models import Audit, IntakeDelivery, Notification
from .plane import Issue

# The most rows of one kind a pass removes.
BATCH = 5000
# Notification kinds that a job sends again while their work item is open, unless it finds the notification.
KEEPS_WHILE_OPEN = ("overdue",)
OPEN_GROUPS = ("backlog", "unstarted", "started")
TRIMMED = "audit_trimmed"


def cutoff(workspace, today, days):
    """The moment before which rows go: the start of the workspace's today, days days back."""
    return datetime.combine(today - timedelta(days=days), time.min, tzinfo=ZoneInfo(workspace.timezone or "UTC"))


def day(moment, workspace):
    local = moment.astimezone(ZoneInfo(workspace.timezone or "UTC"))
    return f"{local.day} {local:%B %Y}"


def remove(queryset):
    """Remove up to BATCH rows of queryset, oldest first. How many went."""
    ids = list(queryset.order_by("created_at").values_list("id", flat=True)[:BATCH])
    if not ids:
        return 0
    return queryset.model.objects.filter(id__in=ids).delete()[0]


@jobs.job("remove old notifications")
def old_notifications(workspace, today):
    """Notifications older than notification_days, but an overdue notice while its work item is open."""
    days = workspace_settings.get(workspace, "notification_days")
    if not days:
        return 0
    still_open = Issue.objects.filter(
        workspace=workspace,
        archived_at__isnull=True,
        deleted_at__isnull=True,
        is_draft=False,
        state__group__in=OPEN_GROUPS,
    ).values("id")
    old = Notification.objects.filter(workspace=workspace, created_at__lt=cutoff(workspace, today, days)).exclude(
        kind__in=KEEPS_WHILE_OPEN, issue_id__in=still_open
    )
    return remove(old)


@jobs.job("remove old deliveries")
def old_deliveries(workspace, today):
    """The intake hooks' deliveries older than delivery_days."""
    days = workspace_settings.get(workspace, "delivery_days")
    if not days:
        return 0
    return remove(IntakeDelivery.objects.filter(workspace=workspace, created_at__lt=cutoff(workspace, today, days)))


@jobs.job("remove old audit rows")
def old_audit(workspace, today):
    """Changes in the audit trail older than audit_days (off by default), with one audit row saying so."""
    days = workspace_settings.get(workspace, "audit_days")
    if not days:
        return 0
    before = cutoff(workspace, today, days)
    n = remove(Audit.objects.filter(workspace=workspace, created_at__lt=before))
    if n:
        audit.record(
            workspace,
            None,
            "settings",
            TRIMMED,
            "audit",
            None,
            f"Removed {n} change{'' if n == 1 else 's'} older than {day(before, workspace)} from the audit trail: "
            f"it keeps {days} day{'' if days == 1 else 's'}",
            before={"removed": n, "older_than": before.isoformat(), "audit_days": days},
        )
    return n
