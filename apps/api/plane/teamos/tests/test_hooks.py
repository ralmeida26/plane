# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Reacting to work item changes: the marked line in Plane's issue_activity queues our task with the
rows Plane just saved, and the task runs each reaction, retrying the ones that fail."""

import json
import time

import pytest

from plane.bgtasks.issue_activities_task import issue_activity
from plane.db.models import Issue, IssueActivity, Project, Workspace
from plane.teamos import hooks, tasks
from plane.teamos.models import Level


@pytest.fixture
def workspace(db, create_user):
    return Workspace.objects.create(name="Test Workspace", owner=create_user, slug="test-workspace")


@pytest.fixture
def issue(workspace, create_user):
    project = Project.objects.create(name="Tasks", identifier="TASK", workspace=workspace, created_by=create_user)
    return Issue.objects.create(
        name="Survey the roof", project=project, workspace=workspace, created_by=create_user, priority="none"
    )


@pytest.fixture
def queued(monkeypatch):
    """What our task was queued with, instead of a broker."""
    calls = []
    monkeypatch.setattr(tasks.on_activity, "delay", lambda *args: calls.append(args))
    return calls


@pytest.fixture
def reactions(monkeypatch):
    """An empty reaction registry for the test, so the reactions of real features do not run."""
    monkeypatch.setattr(hooks, "REACTIONS", {})
    return hooks.REACTIONS


def plane_activity(issue, type, requested, current, actor):
    issue_activity(
        type=type,
        requested_data=json.dumps(requested),
        current_instance=json.dumps(current) if current is not None else None,
        issue_id=str(issue.id),
        actor_id=str(actor.id),
        project_id=str(issue.project_id),
        epoch=int(time.time()),
    )


@pytest.mark.django_db
class TestPlaneCallsUs:
    def test_a_change_queues_the_rows_plane_saved(self, issue, create_user, queued, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            plane_activity(issue, "issue.activity.updated", {"priority": "high"}, {"priority": "none"}, create_user)
        saved = IssueActivity.objects.filter(issue=issue, field="priority")
        assert len(queued) == 1 and saved.count() == 1
        ids, created = queued[0]
        assert ids == [str(saved.get().id)] and created is None
        assert [row.new_value for row in hooks.load(ids, created)] == ["high"]

    def test_a_new_work_item_brings_its_created_row(
        self, issue, create_user, queued, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks(execute=True):
            plane_activity(issue, "issue.activity.created", {}, None, create_user)
        ids, created = queued[0]
        assert created == str(issue.id)
        assert [(row.verb, row.field) for row in hooks.load(ids, created)] == [("created", None)]

    def test_nothing_saved_queues_nothing(self, issue, create_user, queued, django_capture_on_commit_callbacks):
        with django_capture_on_commit_callbacks(execute=True):
            plane_activity(issue, "issue.activity.updated", {"priority": "none"}, {"priority": "none"}, create_user)
        assert queued == []

    def test_our_failure_never_reaches_plane(self, issue, create_user, monkeypatch, django_capture_on_commit_callbacks):
        def broker_down(*args):
            raise ConnectionError("no broker")

        monkeypatch.setattr(tasks.on_activity, "delay", broker_down)
        with django_capture_on_commit_callbacks(execute=True):
            plane_activity(issue, "issue.activity.updated", {"priority": "high"}, {"priority": "none"}, create_user)
        assert IssueActivity.objects.filter(issue=issue, field="priority").exists()
        hooks.activity_saved("issue.activity.updated", issue.id, [object()])


@pytest.mark.django_db
class TestReactions:
    def rows(self, issue, actor):
        first = IssueActivity.objects.create(
            issue=issue, project=issue.project, workspace=issue.workspace, actor=actor, verb="updated", field="priority"
        )
        second = IssueActivity.objects.create(
            issue=issue, project=issue.project, workspace=issue.workspace, actor=actor, verb="updated", field="state"
        )
        return [str(first.id), str(second.id)]

    def test_each_reaction_gets_the_workspace_and_rows_oldest_first(self, issue, create_user, reactions):
        @hooks.on_activity("fields")
        def fields(workspace, rows):
            return (workspace.slug, [row.field for row in rows])

        assert hooks.react(self.rows(issue, create_user)) == {"fields": ("test-workspace", ["priority", "state"])}

    def test_a_failing_reaction_rolls_back_only_itself(self, issue, create_user, reactions):
        @hooks.on_activity("adds a level")
        def adds(workspace, rows):
            Level.objects.create(workspace=workspace, name="Staff", rank=1)
            return "added"

        @hooks.on_activity("breaks")
        def breaks(workspace, rows):
            Level.objects.create(workspace=workspace, name="Partner", rank=2)
            raise KeyError("state")

        results = hooks.react(self.rows(issue, create_user))
        assert results["adds a level"] == "added" and results["breaks"].startswith("failed: ")
        assert list(Level.objects.values_list("name", flat=True)) == ["Staff"]

    def test_rows_that_are_gone_run_nothing(self, reactions):
        hooks.on_activity("any")(lambda workspace, rows: 1)
        assert hooks.react(["00000000-0000-0000-0000-000000000000"]) == {}

    def test_a_name_is_registered_once(self, reactions):
        hooks.on_activity("one")(lambda workspace, rows: 1)
        with pytest.raises(ValueError):
            hooks.on_activity("one")(lambda workspace, rows: 1)


@pytest.mark.django_db
class TestRetries:
    @pytest.fixture
    def requeued(self, monkeypatch):
        calls = []
        monkeypatch.setattr(tasks.on_activity, "apply_async", lambda **kw: calls.append(kw))
        return calls

    def test_only_the_failed_reaction_is_tried_again(self, issue, create_user, reactions, requeued):
        hooks.on_activity("works")(lambda workspace, rows: "done")

        @hooks.on_activity("breaks")
        def breaks(workspace, rows):
            raise KeyError("state")

        ids = TestReactions().rows(issue, create_user)
        tasks.on_activity(ids, None, None, 0)
        assert requeued == [
            {"args": [ids, None], "kwargs": {"only": ["breaks"], "attempt": 1}, "countdown": hooks.RETRY_DELAYS[0]}
        ]

    def test_given_up_after_the_last_delay(self, issue, create_user, reactions, requeued, caplog):
        @hooks.on_activity("breaks")
        def breaks(workspace, rows):
            raise KeyError("state")

        ids = TestReactions().rows(issue, create_user)
        tasks.on_activity(ids, None, ["breaks"], len(hooks.RETRY_DELAYS))
        assert requeued == []

    def test_all_done_is_not_queued_again(self, issue, create_user, reactions, requeued):
        hooks.on_activity("works")(lambda workspace, rows: "done")
        assert tasks.on_activity(TestReactions().rows(issue, create_user), None, None, 0) == {"works": "done"}
        assert requeued == []
