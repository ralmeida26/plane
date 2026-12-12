# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""TeamOS reacts to work item changes, whoever made them and wherever: our pages, Plane's own
screens, Plane's API.

Plane writes a work item's history (IssueActivity rows) in its Celery task issue_activity
(plane/bgtasks/issue_activities_task.py). A marked line at its end calls activity_saved() with the
rows it just saved, and activity_saved() queues our task (tasks.on_activity), which hands the rows to
every reaction registered with @on_activity("name"). Django signals would miss these rows: Plane
saves them with bulk_create, which sends none. This replaces test-plane's polling of the activity
table (org/rules.py, custom_activity_watermark, custom_processed_activity).

Each reaction runs in its own transaction. One that fails is retried, alone, after each of
RETRY_DELAYS (about an hour in all, as test-plane retried), and then logged as given up.

Plane's task module imports this one when Plane starts, so this module imports the rest of TeamOS
only inside its functions.
"""

import logging

from django.db import transaction

# Seconds before each retry of a failed reaction.
RETRY_DELAYS = (60, 300, 900, 2400)

REACTIONS = {}
log = logging.getLogger("plane.teamos")


def on_activity(name):
    """Register a function(workspace, rows) as a reaction to the activity rows of one change: rows
    are IssueActivity rows of one work item and one actor, oldest first. What it returns is its result.
    A reaction leaves alone the changes TeamOS itself made (its system user), so it never answers itself."""

    def register(fn):
        if name in REACTIONS:
            raise ValueError(f"A reaction named {name!r} is registered already")
        REACTIONS[name] = fn
        return fn

    return register


def activity_saved(type, issue_id, rows):
    """Called by Plane's issue_activity with the rows it saved. Never raises: whatever goes wrong
    here is logged, and Plane's task carries on as if TeamOS were not there."""
    try:
        ids = [str(row.id) for row in rows]
        # Plane saves the "created the work item" row on its own (create_issue_activity), not in rows.
        created = str(issue_id) if type == "issue.activity.created" else None
        if ids or created:
            transaction.on_commit(lambda: queue(ids, created))
    except Exception:
        log.exception("TeamOS could not queue its reaction to work item %s", issue_id)


def queue(ids, created):
    """Queue tasks.on_activity once the rows are committed. Never raises, as activity_saved()."""
    try:
        from .tasks import on_activity

        on_activity.delay(ids, created)
    except Exception:
        log.exception("TeamOS could not queue its reaction to activity %s", ids)


def load(ids, created=None):
    """The activity rows activity_saved() queued, oldest first: these ids, and the "created the work
    item" row of the work item created, when there is one. Rows of the system user's changes are
    left out, so TeamOS never reacts to what it did itself."""
    from django.db.models import Q

    from .plane import IssueActivity
    from .system import USERNAME

    which = Q(id__in=ids)
    if created:
        which |= Q(issue_id=created, verb="created", field__isnull=True)
    rows = IssueActivity.objects.filter(which).exclude(actor__username=USERNAME)
    return list(rows.select_related("workspace").order_by("created_at"))


def react(ids, created=None, only=None):
    """Run the reactions (all, or those named) on the rows. Returns {reaction: its result, or
    "failed: <the reason>"}."""
    from .errors import describe

    rows = load(ids, created)
    if not rows:
        return {}
    workspace = rows[0].workspace
    results = {}
    for name, fn in REACTIONS.items():
        if only is not None and name not in only:
            continue
        try:
            with transaction.atomic():
                results[name] = fn(workspace, rows)
        except Exception as exc:
            results[name] = f"failed: {describe(exc)[1]['error']}"
    return results
