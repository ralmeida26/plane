# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""TeamOS's Celery tasks. Plane's Celery app finds this module by itself (autodiscover_tasks looks
for tasks.py in each installed app), so Plane's worker runs them. Work tasks, the company's, are
models/tasks.py."""

from celery import shared_task

from . import jobs


@shared_task(name="plane.teamos.tasks.run_jobs")
def run_jobs():
    """Every scheduled job, for every workspace (jobs.py). Queued by beat every five minutes."""
    return jobs.run_all()
