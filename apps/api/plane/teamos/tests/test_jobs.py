# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Scheduled jobs in Plane's Celery worker: the beat row, the task, and a pass over the workspaces."""

import psycopg
import pytest
from django.db import connection
from django_celery_beat.models import IntervalSchedule, PeriodicTask

from plane.db.models import Workspace
from plane.teamos import jobs
from plane.teamos.models import Level
from plane.teamos.tasks import run_jobs

SCHEDULE = "teamos: run the scheduled jobs"


@pytest.fixture
def harbour(db, create_user):
    return Workspace.objects.create(name="Harbour", owner=create_user, slug="harbour", timezone="Asia/Dubai")


@pytest.fixture
def registry(monkeypatch):
    """An empty job registry for the test, so the jobs of real features do not run."""
    monkeypatch.setattr(jobs, "JOBS", {})
    return jobs.JOBS


@pytest.mark.django_db
class TestSchedule:
    def test_migrate_writes_the_beat_row(self):
        row = PeriodicTask.objects.get(name=SCHEDULE)
        assert row.task == "plane.teamos.tasks.run_jobs" and row.enabled
        assert (row.interval.every, row.interval.period) == (5, IntervalSchedule.MINUTES)

    def test_writing_it_again_changes_nothing_and_keeps_a_pause(self):
        PeriodicTask.objects.filter(name=SCHEDULE).update(enabled=False)
        jobs.ensure_schedules()
        jobs.ensure_schedules()
        rows = PeriodicTask.objects.filter(name=SCHEDULE)
        assert rows.count() == 1 and not rows.get().enabled
        assert IntervalSchedule.objects.filter(every=5, period=IntervalSchedule.MINUTES).count() == 1

    def test_a_row_no_longer_in_the_code_is_removed_and_plane_rows_stay(self):
        every = IntervalSchedule.objects.create(every=1, period=IntervalSchedule.HOURS)
        PeriodicTask.objects.create(name="teamos: an old job", task="plane.teamos.tasks.old", interval=every)
        PeriodicTask.objects.create(name="plane's own", task="plane.bgtasks.x", interval=every)
        jobs.ensure_schedules()
        names = set(PeriodicTask.objects.values_list("name", flat=True))
        assert "teamos: an old job" not in names and {"plane's own", SCHEDULE} <= names

    def test_plane_worker_knows_the_task(self):
        from plane.celery import app

        app.loader.import_default_modules()
        assert "plane.teamos.tasks.run_jobs" in app.tasks


@pytest.mark.django_db
class TestPass:
    def test_every_job_runs_for_every_workspace(self, harbour, create_user, registry):
        Workspace.objects.create(name="Second", owner=create_user, slug="second")
        seen = []

        @jobs.job("count")
        def count(workspace, today):
            seen.append((workspace.slug, today))
            return 1

        assert run_jobs() == {"harbour": {"count": 1}, "second": {"count": 1}}
        assert [slug for slug, _ in seen] == ["harbour", "second"]
        assert seen[0][1] == jobs.workspace_today(harbour)

    def test_a_failing_job_rolls_back_only_its_own_changes(self, harbour, registry):
        @jobs.job("adds a level")
        def adds(workspace, today):
            Level.objects.create(workspace=workspace, name="Staff", rank=1)
            return "added"

        @jobs.job("adds a duplicate")
        def fails(workspace, today):
            Level.objects.create(workspace=workspace, name="Partner", rank=2)
            Level.objects.create(workspace=workspace, name="staff", rank=3)

        @jobs.job("breaks")
        def breaks(workspace, today):
            raise KeyError("rank")

        results = jobs.run_for(harbour)
        assert results["adds a level"] == "added"
        assert results["adds a duplicate"] == "failed: A level with this name already exists."
        assert results["breaks"].startswith(
            "failed: TeamOS could not finish this because of an unexpected error (KeyError)"
        )
        assert list(Level.objects.values_list("name", flat=True)) == ["Staff"]

    def test_only_the_named_jobs(self, harbour, registry):
        jobs.job("one")(lambda workspace, today: 1)
        jobs.job("two")(lambda workspace, today: 2)
        assert jobs.run_for(harbour, names=["two"]) == {"two": 2}

    def test_a_name_is_registered_once(self, registry):
        jobs.job("one")(lambda workspace, today: 1)
        with pytest.raises(ValueError):
            jobs.job("one")(lambda workspace, today: 1)

    def test_one_pass_per_workspace_at_a_time(self, harbour, registry):
        jobs.job("one")(lambda workspace, today: 1)
        other = psycopg.connect(**connection.get_connection_params())
        try:
            other.execute("SELECT pg_advisory_lock(%s, hashtext(%s))", (jobs.JOB_LOCK, str(harbour.id)))
            assert jobs.run_for(harbour) is None
            other.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", (jobs.JOB_LOCK, str(harbour.id)))
            assert jobs.run_for(harbour) == {"one": 1}
        finally:
            other.close()

    def test_the_lock_is_let_go_after_a_pass(self, harbour, registry):
        jobs.run_for(harbour)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND classid = %s", [jobs.JOB_LOCK]
            )
            assert cursor.fetchone()[0] == 0
