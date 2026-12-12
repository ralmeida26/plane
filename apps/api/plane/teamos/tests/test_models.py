# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company tables: each rule that test-plane's schema.sql had is checked by the database here too."""

import datetime

import pytest
from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import RestrictedError
from django.utils import timezone

from plane.bgtasks.deletion_task import soft_delete_related_objects
from plane.db.models import Issue, Label, Project, Workspace
from plane.teamos.models import (
    Audit,
    Department,
    IntakeTemplate,
    IntakeTemplateFirstType,
    Level,
    Notification,
    Person,
    PersonHistory,
    Role,
    SavedFilter,
    Setting,
    Task,
    TaskType,
    WorkItemTemplate,
)


def refused(**kwargs):
    """The database refuses the write inside the block; the test's transaction goes on."""
    return pytest.raises(IntegrityError, **kwargs)


@pytest.fixture
def workspace(db, create_user):
    return Workspace.objects.create(name="Northwind", owner=create_user, slug="northwind")


@pytest.fixture
def project(workspace, create_user):
    return Project.objects.create(name="Tasks", identifier="TSK", workspace=workspace, created_by=create_user)


@pytest.fixture
def chart(workspace):
    """A level, a department and two roles, the second reporting to the first."""
    top = Level.objects.create(workspace=workspace, name="Executive", rank=1)
    staff = Level.objects.create(workspace=workspace, name="Staff", rank=2)
    claims = Department.objects.create(workspace=workspace, name="Claims")
    head = Role.objects.create(workspace=workspace, department=claims, level=top, name="Head of Claims")
    handler = Role.objects.create(
        workspace=workspace, department=claims, level=staff, name="Claims Handler", reports_to_role=head
    )
    return {"top": top, "staff": staff, "claims": claims, "head": head, "handler": handler}


@pytest.mark.unit
def test_every_table_is_ours():
    """Every table of the app is named teamos_*, so none can be taken for one of Plane's."""
    tables = [m._meta.db_table for m in apps.get_app_config("teamos").get_models(include_auto_created=True)]
    assert len(tables) == 30
    assert all(t.startswith("teamos_") for t in tables), [t for t in tables if not t.startswith("teamos_")]


@pytest.mark.unit
def test_plane_models_get_no_new_attributes():
    """Our links to Plane's tables add nothing to Plane's models (related_name '+')."""
    for model in (Workspace, Project, Issue, Label):
        added = [
            f.name
            for f in model._meta.get_fields()
            if f.auto_created and not f.concrete and f.related_model._meta.app_label == "teamos"
        ]
        assert added == [], f"{model.__name__} gained {added}"


@pytest.mark.django_db
class TestOrg:
    def test_names_are_unique_per_workspace_ignoring_case(self, workspace, chart):
        with transaction.atomic(), refused():
            Department.objects.create(workspace=workspace, name="CLAIMS")

    def test_a_retired_name_can_be_used_again(self, workspace, chart):
        chart["claims"].retired_at = timezone.now()
        chart["claims"].save()
        Department.objects.create(workspace=workspace, name="Claims")

    def test_role_names_are_unique_per_department(self, workspace, chart):
        with transaction.atomic(), refused():
            Role.objects.create(
                workspace=workspace, department=chart["claims"], level=chart["staff"], name="claims handler"
            )

    def test_a_role_cannot_report_to_itself(self, chart):
        chart["head"].reports_to_role = chart["head"]
        with transaction.atomic(), refused(match="teamos_role_not_self"):
            chart["head"].save()

    def test_a_role_with_people_cannot_be_deleted(self, workspace, chart):
        Person.objects.create(workspace=workspace, full_name="Ana", role=chart["handler"])
        with pytest.raises(RestrictedError):
            chart["handler"].delete()

    def test_a_scope_outside_the_list_is_refused(self, chart):
        chart["top"].assign_scope = "everyone"
        with transaction.atomic(), refused(match="teamos_level_assign_scope_check"):
            chart["top"].save()

    def test_named_departments_are_a_join_table(self, workspace, chart):
        surveys = Department.objects.create(workspace=workspace, name="Surveys")
        chart["head"].assign_scope = "named"
        chart["head"].save()
        chart["head"].assign_departments.add(chart["claims"], surveys)
        assert set(chart["head"].assign_departments.values_list("name", flat=True)) == {"Claims", "Surveys"}

    def test_an_end_date_before_the_start_is_refused(self, workspace, chart):
        with transaction.atomic(), refused(match="teamos_person_dates"):
            Person.objects.create(
                workspace=workspace,
                full_name="Ana",
                role=chart["handler"],
                start_date=datetime.date(2026, 5, 1),
                end_date=datetime.date(2026, 4, 30),
            )

    def test_one_person_per_login_in_a_workspace(self, workspace, chart, create_user):
        Person.objects.create(workspace=workspace, full_name="Ana", role=chart["handler"], user=create_user)
        Person.objects.create(workspace=workspace, full_name="Not linked yet", role=chart["handler"])
        Person.objects.create(workspace=workspace, full_name="Nor this one", role=chart["handler"])
        with transaction.atomic(), refused(match="teamos_person_user_unique"):
            Person.objects.create(workspace=workspace, full_name="Ana again", role=chart["handler"], user=create_user)

    def test_history_goes_with_the_person(self, workspace, chart):
        ana = Person.objects.create(workspace=workspace, full_name="Ana", role=chart["handler"])
        PersonHistory.objects.create(
            workspace=workspace, person=ana, kind="join", role=chart["handler"], effective_date=ana.start_date
        )
        ana.delete()
        assert not PersonHistory.objects.exists()


@pytest.mark.django_db
class TestTasks:
    def test_a_task_is_a_plane_work_item(self, workspace, project, chart):
        issue = Issue.objects.create(name="Inspect the roof", project=project, workspace=workspace)
        task = Task.objects.create(
            issue=issue, workspace=workspace, project=project, department=chart["claims"], origin="person"
        )
        assert task.pk == issue.pk
        Issue.all_objects.filter(pk=issue.pk).delete()
        assert not Task.objects.exists()

    def test_plane_soft_delete_leaves_the_task(self, workspace, project, mock_celery):
        """Plane deletes a work item by setting deleted_at; our row stays until the work item is purged."""
        issue = Issue.objects.create(name="Inspect the roof", project=project, workspace=workspace)
        Task.objects.create(issue=issue, workspace=workspace, project=project)
        issue.delete()
        # The task Plane queues on a delete, run here as the worker would.
        soft_delete_related_objects("db", "issue", issue.pk)
        assert Issue.all_objects.get(pk=issue.pk).deleted_at is not None
        assert Task.objects.filter(pk=issue.pk).exists()

    def test_task_type_rules(self, workspace):
        TaskType.objects.create(workspace=workspace, name="Survey", turnaround_days=5)
        with transaction.atomic(), refused(match="teamos_task_type_turnaround_check"):
            TaskType.objects.create(workspace=workspace, name="Forever", turnaround_days=366)
        with transaction.atomic(), refused(match="teamos_task_type_priority_check"):
            TaskType.objects.create(workspace=workspace, name="Odd", default_priority="critical")
        with transaction.atomic(), refused(match="teamos_task_type_name_unique"):
            TaskType.objects.create(workspace=workspace, name="SURVEY")

    def test_an_intake_starts_with_its_types_in_order(self, workspace):
        survey = TaskType.objects.create(workspace=workspace, name="Survey")
        report = TaskType.objects.create(workspace=workspace, name="Report")
        claim = IntakeTemplate.objects.create(workspace=workspace, name="Claim", title_pattern="Claim {reference}")
        IntakeTemplateFirstType.objects.create(template=claim, task_type=report, position=1)
        IntakeTemplateFirstType.objects.create(template=claim, task_type=survey, position=0)
        assert list(
            IntakeTemplateFirstType.objects.filter(template=claim).values_list("task_type__name", flat=True)
        ) == [
            "Survey",
            "Report",
        ]
        with transaction.atomic(), refused():
            IntakeTemplateFirstType.objects.create(template=claim, task_type=survey, position=2)


@pytest.mark.django_db
class TestTemplates:
    def test_one_default_per_project_and_names_free_after_delete(self, workspace, project, chart, create_user):
        bug = WorkItemTemplate.objects.create(workspace=workspace, project=project, name="Bug", is_default=True)
        with transaction.atomic(), refused(match="teamos_work_item_template_one_default"):
            WorkItemTemplate.objects.create(workspace=workspace, project=project, name="Other", is_default=True)
        with transaction.atomic(), refused(match="teamos_work_item_template_name_unique"):
            WorkItemTemplate.objects.create(workspace=workspace, project=project, name="BUG")
        bug.deleted_at = timezone.now()
        bug.save()
        again = WorkItemTemplate.objects.create(workspace=workspace, project=project, name="Bug", is_default=True)
        label = Label.objects.create(name="urgent", project=project, workspace=workspace)
        again.labels.add(label)
        again.assignees.add(create_user)
        again.assignee_roles.add(chart["handler"])
        assert (again.labels.get(), again.assignees.get(), again.assignee_roles.get()) == (
            label,
            create_user,
            chart["handler"],
        )


@pytest.mark.django_db
class TestActivity:
    def test_audit_area_is_checked(self, workspace):
        Audit.objects.create(workspace=workspace, area="chart", action="role.create", entity_type="role", summary="x")
        with transaction.atomic(), refused(match="teamos_audit_area_check"):
            Audit.objects.create(workspace=workspace, area="shifts", action="x", entity_type="x", summary="x")

    def test_a_notification_is_sent_once_per_dedupe_key(self, workspace, create_user):
        Notification.objects.create(workspace=workspace, user=create_user, kind="overdue", title="t", dedupe_key="k")
        with transaction.atomic(), refused(match="teamos_notification_dedupe_unique"):
            Notification.objects.create(
                workspace=workspace, user=create_user, kind="overdue", title="t", dedupe_key="k"
            )

    def test_one_setting_per_key_and_filter_names_per_person(self, workspace, create_user):
        Setting.objects.create(workspace=workspace, key="max_open", value=10)
        with transaction.atomic(), refused():
            Setting.objects.create(workspace=workspace, key="max_open", value=20)
        SavedFilter.objects.create(workspace=workspace, user=create_user, name="Mine")
        with transaction.atomic(), refused():
            SavedFilter.objects.create(workspace=workspace, user=create_user, name="MINE")

    def test_updated_at_is_set_on_every_save(self, workspace):
        setting = Setting.objects.create(workspace=workspace, key="max_open", value=10)
        first = setting.updated_at
        setting.value = 11
        setting.save()
        assert setting.updated_at > first
