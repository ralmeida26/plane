# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The jobs TeamOS runs on a schedule, in Plane's own Celery worker. They replace test-plane's
scheduler thread (org/rules.py): no thread and no container of our own.

A job is a function of one workspace and its today: @job("name") registers it, and the feature it
belongs to brings it. Every SCHEDULES entry is a django_celery_beat row, which Plane's beat-worker
already reads (its DatabaseScheduler), so plane/celery.py stays as Plane ships it. ensure_schedules()
writes those rows on every migrate (apps.py).

run_for() runs every job for one workspace, each in its own transaction: a failing job rolls back
only its own changes, is logged, and is tried again on the next pass; the other jobs still run. One
pass per workspace at a time: whoever runs it holds a Postgres advisory lock for it.
"""

from contextlib import contextmanager

from django.db import connection, transaction

from .errors import describe
from .permissions import workspace_today
from .plane import Workspace

# The advisory lock of a pass, with the workspace id (hashtext) as its second key.
JOB_LOCK = 7_770_101
# The name of every beat row of ours starts with this; ensure_schedules() owns them.
PREFIX = "teamos: "
SCHEDULES = {
    "teamos: run the scheduled jobs": {"task": "plane.teamos.tasks.run_jobs", "every_minutes": 5},
}

JOBS = {}


def job(name):
    """Register a function(workspace, today) as a scheduled job. What it returns is its result."""

    def register(fn):
        if name in JOBS:
            raise ValueError(f"A job named {name!r} is registered already")
        JOBS[name] = fn
        return fn

    return register


@contextmanager
def workspace_lock(workspace):
    """True while this connection holds the workspace's pass, False when another one does."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, hashtext(%s))", [JOB_LOCK, str(workspace.id)])
        held = cursor.fetchone()[0]
    try:
        yield held
    finally:
        if held:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", [JOB_LOCK, str(workspace.id)])


def run_for(workspace, names=None):
    """Run the jobs (all, or those named) for one workspace. Returns {job: its result, or "failed:
    <the reason>"}, or None when another pass of this workspace is running."""
    with workspace_lock(workspace) as held:
        if not held:
            return None
        today = workspace_today(workspace)
        results = {}
        for name, fn in JOBS.items():
            if names is not None and name not in names:
                continue
            try:
                with transaction.atomic():
                    results[name] = fn(workspace, today)
            except Exception as exc:
                # describe() logs an unexpected error and gives the reason, as the API would.
                results[name] = f"failed: {describe(exc)[1]['error']}"
        return results


def run_all():
    """One pass over every workspace of the installation. {slug: run_for's result}."""
    return {workspace.slug: run_for(workspace) for workspace in Workspace.objects.order_by("created_at")}


def ensure_schedules(**kwargs):
    """Make django_celery_beat's rows match SCHEDULES: add or update ours, remove ours that are gone.
    An operator's enabled or disabled is kept."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    for name, entry in SCHEDULES.items():
        every = {"every": entry["every_minutes"], "period": IntervalSchedule.MINUTES}
        interval = IntervalSchedule.objects.filter(**every).order_by("id").first() or IntervalSchedule.objects.create(
            **every
        )
        PeriodicTask.objects.update_or_create(name=name, defaults={"task": entry["task"], "interval": interval})
    for stale in PeriodicTask.objects.filter(name__startswith=PREFIX).exclude(name__in=SCHEDULES):
        stale.delete()
