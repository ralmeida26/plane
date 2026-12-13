# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""TeamOS's Celery tasks. Plane's Celery app finds this module by itself (autodiscover_tasks looks
for tasks.py in each installed app), so Plane's worker runs them. Work tasks, the company's, are
models/tasks.py."""

import logging

from celery import shared_task

# intake_pull, invitations, logins, people, task_rules and task_notices register their jobs, and task_rules and
# task_notices their reactions.
from . import hooks, intake_pull, invitations, jobs, logins, people, retention, task_notices, task_rules  # noqa: F401

log = logging.getLogger("plane.teamos")


@shared_task(name="plane.teamos.tasks.run_jobs")
def run_jobs():
    """Every scheduled job, for every workspace (jobs.py). Queued by beat every five minutes."""
    return jobs.run_all()


@shared_task(bind=True, name="plane.teamos.tasks.on_activity")
def on_activity(self, ids, created=None, only=None, attempt=0):
    """The reactions to one change of a work item (hooks.py), queued by Plane's issue_activity. A
    reaction that failed is queued again, alone, after each of hooks.RETRY_DELAYS, then given up."""
    results = hooks.react(ids, created, only)
    failed = [name for name, result in results.items() if isinstance(result, str) and result.startswith("failed: ")]
    if failed and attempt < len(hooks.RETRY_DELAYS):
        self.apply_async(
            args=[ids, created],
            kwargs={"only": failed, "attempt": attempt + 1},
            countdown=hooks.RETRY_DELAYS[attempt],
        )
    elif failed:
        for name in failed:
            log.error("TeamOS gave up on the reaction %s to activity %s: %s", name, ids, results[name])
    return results
