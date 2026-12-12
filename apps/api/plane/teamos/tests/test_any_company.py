# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fields, flows, schedules and escalation are rows a company sets (ADR 0006).

These tests use a company unlike test-plane's, an IT support desk, so the tables are shown to fit
another company's process too.
"""

import datetime
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.db.models import RestrictedError

from plane.db.models import Issue, Project, Workspace
from plane.teamos.models import (
    Department,
    EscalationStep,
    Field,
    FieldOption,
    FieldValue,
    IntakeTemplate,
    IntakeTemplateField,
    Level,
    Role,
    Task,
    TaskSchedule,
    TaskType,
    TaskTypeField,
    TaskTypeTransition,
    WorkItemTemplate,
    WorkItemTemplateField,
)


def refused(**kwargs):
    return pytest.raises(IntegrityError, **kwargs)


@pytest.fixture
def desk(db, create_user):
    """An IT support desk: a Support team, a triage type with an Outcome choice, and a work item."""
    workspace = Workspace.objects.create(name="Harbour IT", owner=create_user, slug="harbour-it")
    project = Project.objects.create(name="Desk", identifier="DESK", workspace=workspace, created_by=create_user)
    support = Department.objects.create(workspace=workspace, name="Support")
    outcome = Field.objects.create(workspace=workspace, key="outcome", label="Outcome", type="choice")
    fixed = FieldOption.objects.create(field=outcome, label="Fixed", position=0)
    replace = FieldOption.objects.create(field=outcome, label="Needs a new part", position=1)
    triage = TaskType.objects.create(workspace=workspace, name="Triage", default_department=support)
    issue = Issue.objects.create(name="Laptop will not start", project=project, workspace=workspace)
    return {
        "workspace": workspace,
        "project": project,
        "support": support,
        "user": create_user,
        "outcome": outcome,
        "fixed": fixed,
        "replace": replace,
        "triage": triage,
        "issue": issue,
    }


@pytest.mark.django_db
class TestFields:
    def test_one_field_list_serves_types_templates_and_intake(self, desk):
        ws = desk["workspace"]
        serial = Field.objects.create(workspace=ws, key="serial", label="Serial number", type="text")
        TaskTypeField.objects.create(task_type=desk["triage"], field=serial, required=True, position=1)
        TaskTypeField.objects.create(task_type=desk["triage"], field=desk["outcome"], position=0)
        in_order = TaskTypeField.objects.filter(task_type=desk["triage"]).values_list("field__key", flat=True)
        assert list(in_order) == ["outcome", "serial"]
        template = WorkItemTemplate.objects.create(workspace=ws, project=desk["project"], name="Hardware fault")
        WorkItemTemplateField.objects.create(template=template, field=serial, required=True)
        intake = IntakeTemplate.objects.create(workspace=ws, name="Repair", title_pattern="Repair {serial}")
        IntakeTemplateField.objects.create(template=intake, field=serial)
        assert template.fields.get() == intake.fields.get() == serial
        with transaction.atomic(), refused(match="teamos_task_type_field_unique"):
            TaskTypeField.objects.create(task_type=desk["triage"], field=serial)

    def test_a_field_in_use_is_retired_not_deleted(self, desk):
        TaskTypeField.objects.create(task_type=desk["triage"], field=desk["outcome"])
        with pytest.raises(RestrictedError):
            desk["outcome"].delete()

    def test_keys_are_checked_and_unique_while_in_use(self, desk):
        ws = desk["workspace"]
        with transaction.atomic(), refused(match="teamos_field_key_check"):
            Field.objects.create(workspace=ws, key="Bad key", label="Bad", type="text")
        with transaction.atomic(), refused(match="teamos_field_key_unique"):
            Field.objects.create(workspace=ws, key="outcome", label="Result", type="text")
        with transaction.atomic(), refused(match="teamos_field_type_check"):
            Field.objects.create(workspace=ws, key="colour", label="Colour", type="rainbow")

    def test_values_are_typed_and_searchable(self, desk):
        ws, issue = desk["workspace"], desk["issue"]
        hours = Field.objects.create(workspace=ws, key="hours", label="Hours spent", type="number")
        FieldValue.objects.create(workspace=ws, issue=issue, field=hours, value_number=Decimal("2.5"))
        FieldValue.objects.create(workspace=ws, issue=issue, field=desk["outcome"], value_option=desk["replace"])
        assert FieldValue.objects.filter(field=hours, value_number__gt=2).count() == 1
        assert FieldValue.objects.filter(value_option=desk["replace"]).get().issue_id == issue.id

    def test_a_value_sets_one_column_and_one_row_per_field(self, desk):
        ws, issue = desk["workspace"], desk["issue"]
        with transaction.atomic(), refused(match="teamos_field_value_one_column"):
            FieldValue.objects.create(
                workspace=ws, issue=issue, field=desk["outcome"], value_text="Fixed", value_option=desk["fixed"]
            )
        FieldValue.objects.create(workspace=ws, issue=issue, field=desk["outcome"], value_option=desk["fixed"])
        with transaction.atomic(), refused(match="teamos_field_value_unique"):
            FieldValue.objects.create(workspace=ws, issue=issue, field=desk["outcome"], value_option=desk["replace"])

    def test_values_go_with_the_work_item(self, desk):
        ws, issue = desk["workspace"], desk["issue"]
        FieldValue.objects.create(workspace=ws, issue=issue, field=desk["outcome"], value_option=desk["fixed"])
        Issue.all_objects.filter(pk=issue.pk).delete()
        assert not FieldValue.objects.exists()


@pytest.mark.django_db
class TestFlow:
    def test_a_flow_can_branch_on_a_field(self, desk):
        ws, triage = desk["workspace"], desk["triage"]
        close = TaskType.objects.create(workspace=ws, name="Close the call")
        order = TaskType.objects.create(workspace=ws, name="Order the part")
        TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=close, when_option=desk["fixed"])
        TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=order, when_option=desk["replace"])
        assert {t.to_type.name for t in triage.transitions.all()} == {"Close the call", "Order the part"}

    def test_a_type_follows_itself_only_on_a_condition(self, desk):
        ws, triage = desk["workspace"], desk["triage"]
        with transaction.atomic(), refused(match="teamos_task_type_transition_not_self"):
            TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=triage)
        TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=triage, when_option=desk["replace"])

    def test_the_same_transition_once(self, desk):
        ws, triage = desk["workspace"], desk["triage"]
        close = TaskType.objects.create(workspace=ws, name="Close the call")
        TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=close)
        with transaction.atomic(), refused(match="teamos_task_type_transition_unique"):
            TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=close)

    def test_a_transition_makes_its_task_once(self, desk):
        ws, project, triage = desk["workspace"], desk["project"], desk["triage"]
        close = TaskType.objects.create(workspace=ws, name="Close the call")
        rule = TaskTypeTransition.objects.create(workspace=ws, from_type=triage, to_type=close)
        Task.objects.create(issue=desk["issue"], workspace=ws, project=project, type=triage)
        first = Issue.objects.create(name="Close", project=project, workspace=ws)
        again = Issue.objects.create(name="Close again", project=project, workspace=ws)
        Task.objects.create(issue=first, workspace=ws, project=project, previous_issue=desk["issue"], transition=rule)
        with transaction.atomic(), refused(match="teamos_task_once_per_transition"):
            Task.objects.create(
                issue=again, workspace=ws, project=project, previous_issue=desk["issue"], transition=rule
            )


@pytest.mark.django_db
class TestSchedules:
    def test_every_other_monday_and_the_last_day_of_the_month(self, desk):
        ws, triage = desk["workspace"], desk["triage"]
        TaskSchedule.objects.create(workspace=ws, task_type=triage, frequency="weekly", interval=2, weekdays=[0])
        TaskSchedule.objects.create(workspace=ws, task_type=triage, frequency="monthly", month_day=-1)
        TaskSchedule.objects.create(workspace=ws, task_type=triage, frequency="daily", interval=3)
        assert triage.schedules.count() == 3

    @pytest.mark.parametrize(
        "kwargs, rule",
        [
            ({"frequency": "weekly"}, "teamos_task_schedule_weekdays_check"),
            ({"frequency": "weekly", "weekdays": [7]}, "teamos_task_schedule_weekdays_check"),
            ({"frequency": "weekly", "weekdays": []}, "teamos_task_schedule_weekdays_check"),
            ({"frequency": "daily", "weekdays": [1]}, "teamos_task_schedule_weekdays_check"),
            ({"frequency": "monthly"}, "teamos_task_schedule_month_day_check"),
            ({"frequency": "monthly", "month_day": 0}, "teamos_task_schedule_month_day_check"),
            ({"frequency": "daily", "interval": 0}, "teamos_task_schedule_interval_range"),
            ({"frequency": "hourly"}, "teamos_task_schedule_frequency_check"),
            (
                {"frequency": "daily", "starts_on": datetime.date(2027, 1, 2), "ends_on": datetime.date(2027, 1, 1)},
                "teamos_task_schedule_dates",
            ),
        ],
    )
    def test_a_rule_that_cannot_run_is_refused(self, desk, kwargs, rule):
        with transaction.atomic(), refused(match=rule):
            TaskSchedule.objects.create(workspace=desk["workspace"], task_type=desk["triage"], **kwargs)

    def test_one_task_per_date(self, desk):
        ws, project = desk["workspace"], desk["project"]
        schedule = TaskSchedule.objects.create(workspace=ws, task_type=desk["triage"], frequency="daily")
        day = datetime.date(2027, 1, 4)
        Task.objects.create(issue=desk["issue"], workspace=ws, project=project, schedule=schedule, scheduled_for=day)
        other = Issue.objects.create(name="Daily check", project=project, workspace=ws)
        with transaction.atomic(), refused(match="teamos_task_once_per_date"):
            Task.objects.create(issue=other, workspace=ws, project=project, schedule=schedule, scheduled_for=day)


@pytest.mark.django_db
class TestEscalation:
    def test_steps_a_company_sets(self, desk):
        ws = desk["workspace"]
        manager = Level.objects.create(workspace=ws, name="Manager", rank=1)
        head = Role.objects.create(workspace=ws, department=desk["support"], level=manager, name="Head of Support")
        EscalationStep.objects.create(workspace=ws, position=1, after_working_days=1, escalate_to="team_lead")
        EscalationStep.objects.create(
            workspace=ws, position=2, after_working_days=3, escalate_to="role", role=head, set_priority="urgent"
        )
        # A type with its own steps.
        EscalationStep.objects.create(
            workspace=ws, task_type=desk["triage"], position=1, after_working_days=2, escalate_to="role_above"
        )
        assert EscalationStep.objects.filter(workspace=ws, task_type__isnull=True).count() == 2

    def test_positions_are_unique_for_the_workspace_and_for_each_type(self, desk):
        ws = desk["workspace"]
        EscalationStep.objects.create(workspace=ws, position=1, after_working_days=1, escalate_to="team_lead")
        with transaction.atomic(), refused(match="teamos_escalation_step_unique"):
            EscalationStep.objects.create(workspace=ws, position=1, after_working_days=2, escalate_to="role_above")

    def test_a_role_step_names_its_role(self, desk):
        with transaction.atomic(), refused(match="teamos_escalation_step_role_check"):
            EscalationStep.objects.create(
                workspace=desk["workspace"], position=1, after_working_days=1, escalate_to="role"
            )
