# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Hooks that pull: the hook fetches records from its source on a schedule (a Notion database, any JSON API) and
each record goes through the same mapping, mode and checks as a delivery (intake_hooks.apply_records).

The job "pull intake hooks" runs with the others every five minutes (jobs.py) and pulls each hook whose pull is
on, that is not paused, and whose every_minutes have passed since it last pulled. A pull reads at most
intake_sources.MAX_PAGES pages; where it stopped is kept (pull_state), so the next pull goes on from there.
Each record is logged (channel "pull") with its result, as a delivery's are. A source that cannot be read is
kept as pull_error, shown on the hook's page, and tried again at the next due pull.

An admin of the project pulls at once with POST …/hooks/<id>/pull/.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import intake_hooks, intake_sources
from .errors import TeamosError, describe
from .intake_sources import SourceError
from .jobs import job
from .models import IntakeHook
from .models.intake import DeliveryChannel
from .views import WorkspaceEndpoint
from .work_items import project_of


def due(hook, now):
    pull = hook.pull or {}
    if not pull.get("enabled") or hook.paused:
        return False
    if hook.pulled_at is None:
        return True
    return (now - hook.pulled_at).total_seconds() >= int(pull.get("every_minutes") or 0) * 60 - 30


def pull_hook(hook, now=None):
    """Pull the hook's source once. Returns {"counts": {result: n}, "pages": n, "error": reason or None}."""
    now = now or timezone.now()
    started = now.isoformat().replace("+00:00", "Z")
    counts = {key: 0 for key in ("created", "updated", "refused", "ignored")}
    pages, error, state = 0, None, dict(hook.pull_state or {})
    try:
        context = intake_hooks.context_of(hook)
        for records, next_state in intake_sources.pull_pages(hook):
            pages += 1
            outcomes = intake_hooks.apply_records(hook, context, records, DeliveryChannel.PULL, now)
            if outcomes:
                intake_hooks.log_rows(hook, outcomes, DeliveryChannel.PULL, sender="pull")
            for outcome in outcomes:
                counts[outcome.result] += 1
            state = next_state
        if hook.adapter != "notion" and not state.get("cursor"):
            state["since"] = started  # a JSON source's whole list was read: {$since} moves on to this pull
    except SourceError as problem:
        error = str(problem)
    except TeamosError as problem:  # the hook's template was removed, and the like
        error = describe(problem)[1]["error"]
    hook.pull_state, hook.pull_error, hook.pulled_at = state, error, now
    hook.save(update_fields=["pull_state", "pull_error", "pulled_at", "updated_at"])
    return {"counts": counts, "pages": pages, "error": error}


@job("pull intake hooks")
def pull_due(workspace, today):
    """Every due pull of the workspace's hooks. {hook name: its counts, or its error}."""
    now = timezone.now()
    hooks = (
        IntakeHook.objects.filter(workspace=workspace, paused=False, project__archived_at__isnull=True)
        .exclude(pull={})
        .select_related("project", "project__workspace", "template")
    )
    results = {}
    for hook in hooks:
        if due(hook, now):
            with transaction.atomic():
                result = pull_hook(hook, now)
            results[hook.name] = result["error"] or result["counts"]
    return results


def pull_now(access, project_id, hook_id):
    project = project_of(access, project_id)
    intake_hooks.require_admin(access, project)
    hook = intake_hooks.hook_of(project, hook_id)
    if not hook.pull:
        raise TeamosError(
            f'The hook "{hook.name}" does not pull: set what it pulls from first.', code="no_pull", status=409
        )
    if hook.paused:
        raise TeamosError(f'The hook "{hook.name}" is paused: turn it back on to pull.', code="paused", status=409)
    with transaction.atomic():
        result = pull_hook(hook)
    access.record(
        "project",
        "hook_pulled",
        "intake_hook",
        hook.id,
        f'Pulled the hook "{hook.name}" of the {project.name} project: '
        + (result["error"] or ", ".join(f"{n} {key}" for key, n in result["counts"].items() if n) or "nothing new"),
    )
    return result


class HookPull(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/projects/<project_id>/hooks/<id>/pull/: pull the hook's source now."""

    def post(self, request, slug, project_id, hook_id):
        return Response(pull_now(self.access, project_id, hook_id), status=status.HTTP_200_OK)
