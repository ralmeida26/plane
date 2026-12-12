# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""How a company's tasks move: what follows a task, which tasks are made on a schedule, and what
happens to a task past its deadline. Each is rows a company sets, not one recipe in code (ADR 0006).
They replace test-plane's next_type and recurrence columns and its escalation_days setting.
"""

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from .base import Priority, WorkspaceModel, one_of
from .fields import FieldOption
from .org import Department, Role


class TransitionTrigger(models.TextChoices):
    # Plane's state groups.
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class TaskTypeTransition(WorkspaceModel):
    """When a task of from_type is completed (or cancelled), a task of to_type is made.

    A type can have several transitions, and every one that matches is made, so a flow can branch.
    when_option limits a transition to tasks whose value for that option's field is that option
    (an inspection that fails is followed by a repair). A type follows itself only on a condition.
    """

    from_type = models.ForeignKey("TaskType", on_delete=models.CASCADE, related_name="transitions")
    to_type = models.ForeignKey("TaskType", on_delete=models.CASCADE, related_name="+")
    trigger = models.CharField(max_length=10, choices=TransitionTrigger.choices, default=TransitionTrigger.COMPLETED)
    when_option = models.ForeignKey(FieldOption, on_delete=models.RESTRICT, null=True, blank=True, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "teamos_task_type_transition"
        ordering = ["position"]
        constraints = [
            one_of("trigger", TransitionTrigger, "teamos_task_type_transition_trigger_check"),
            models.CheckConstraint(
                condition=~Q(to_type=F("from_type")) | Q(when_option__isnull=False),
                name="teamos_task_type_transition_not_self",
                violation_error_message="A task type can lead to itself only for a chosen answer.",
            ),
            models.UniqueConstraint(
                fields=["from_type", "to_type", "trigger", "when_option"],
                nulls_distinct=False,
                name="teamos_task_type_transition_unique",
                violation_error_message="This task type already leads to that one on the same trigger and answer.",
            ),
        ]


class Frequency(models.TextChoices):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


WEEKDAYS = [0, 1, 2, 3, 4, 5, 6]  # Monday to Sunday, as Python's date.weekday()


class TaskSchedule(WorkspaceModel):
    """Makes a task of task_type on a schedule, one per date, for department (or the type's default team).

    Every `interval` days, weeks, months or years from starts_on: weekly on the weekdays listed,
    monthly on month_day (-1 is the last day of the month). title may name {date}; empty, the task
    is called after its type and date.
    """

    task_type = models.ForeignKey("TaskType", on_delete=models.CASCADE, related_name="schedules")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    title = models.CharField(max_length=255, null=True, blank=True)
    frequency = models.CharField(max_length=10, choices=Frequency.choices)
    interval = models.PositiveSmallIntegerField(default=1)
    weekdays = ArrayField(models.PositiveSmallIntegerField(), null=True, blank=True)
    month_day = models.SmallIntegerField(null=True, blank=True)
    starts_on = models.DateField(default=timezone.localdate)
    ends_on = models.DateField(null=True, blank=True)
    paused_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_task_schedule"
        constraints = [
            one_of("frequency", Frequency, "teamos_task_schedule_frequency_check"),
            models.CheckConstraint(
                condition=Q(interval__gte=1, interval__lte=365),
                name="teamos_task_schedule_interval_range",
                violation_error_message="A schedule repeats every 1 to 365 days, weeks, months or years.",
            ),
            # Each side names the column as set or empty: a check that comes out unknown (NULL) passes.
            models.CheckConstraint(
                condition=Q(
                    frequency=Frequency.WEEKLY,
                    weekdays__isnull=False,
                    weekdays__len__gte=1,
                    weekdays__contained_by=WEEKDAYS,
                )
                | (~Q(frequency=Frequency.WEEKLY) & Q(weekdays__isnull=True)),
                name="teamos_task_schedule_weekdays_check",
                violation_error_message=(
                    "A weekly schedule names at least one weekday, 0 (Monday) to 6 (Sunday); other schedules name none."
                ),
            ),
            models.CheckConstraint(
                condition=(
                    Q(frequency=Frequency.MONTHLY, month_day__isnull=False)
                    & (Q(month_day__gte=1, month_day__lte=31) | Q(month_day=-1))
                )
                | (~Q(frequency=Frequency.MONTHLY) & Q(month_day__isnull=True)),
                name="teamos_task_schedule_month_day_check",
                violation_error_message=(
                    "A monthly schedule names a day of the month, 1 to 31, or -1 for the last day; "
                    "other schedules name none."
                ),
            ),
            models.CheckConstraint(
                condition=Q(ends_on__isnull=True) | Q(ends_on__gte=F("starts_on")),
                name="teamos_task_schedule_dates",
                violation_error_message="A schedule cannot end before it starts.",
            ),
        ]


class EscalateTo(models.TextChoices):
    # The lead of the task's team.
    TEAM_LEAD = "team_lead"
    # The manager of whoever had the task at the step before (at the first step, of its owner).
    ROLE_ABOVE = "role_above"
    # The holder of a named role.
    ROLE = "role"


class EscalationStep(WorkspaceModel):
    """One step for an open task past its deadline, taken once it is after_working_days working days
    overdue. Steps run in the order of position. task_type empty: the workspace's own steps, for every
    type that has none of its own. A workspace with no steps escalates nothing."""

    task_type = models.ForeignKey(
        "TaskType", on_delete=models.CASCADE, null=True, blank=True, related_name="escalation_steps"
    )
    position = models.PositiveSmallIntegerField()
    after_working_days = models.PositiveSmallIntegerField()
    escalate_to = models.CharField(max_length=10, choices=EscalateTo.choices)
    role = models.ForeignKey(Role, on_delete=models.RESTRICT, null=True, blank=True, related_name="+")
    # Also raise the task to this priority.
    set_priority = models.CharField(max_length=10, choices=Priority.choices, null=True, blank=True)

    class Meta:
        db_table = "teamos_escalation_step"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "task_type", "position"],
                nulls_distinct=False,
                name="teamos_escalation_step_unique",
                violation_error_message="There is already an escalation step at this position.",
            ),
            one_of("escalate_to", EscalateTo, "teamos_escalation_step_to_check"),
            one_of("set_priority", Priority, "teamos_escalation_step_priority_check", null=True),
            models.CheckConstraint(
                condition=Q(escalate_to=EscalateTo.ROLE, role__isnull=False)
                | (~Q(escalate_to=EscalateTo.ROLE) & Q(role__isnull=True)),
                name="teamos_escalation_step_role_check",
                violation_error_message="Name a role when the step escalates to a role, and only then.",
            ),
            models.CheckConstraint(
                condition=Q(position__gte=1, after_working_days__gte=1, after_working_days__lte=365),
                name="teamos_escalation_step_days_check",
                violation_error_message=(
                    "An escalation step's position is 1 or more, and it waits 1 to 365 working days."
                ),
            ),
        ]
