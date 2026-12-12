# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Tasks. A task is a Plane work item of the project a company uses for tasks; these tables hold what
Plane has no field for. Rebuilt from test-plane's custom_task_type, custom_intake_template and
custom_task, and shaped for any company's process (ADR 0006): fields in fields.py, and what follows a
task, schedules and escalation in flow.py.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from ..plane import Issue, Label, Project
from .base import PLANE, Priority, TeamosModel, WorkspaceModel, one_of
from .fields import Field, FieldUse
from .org import Department


class TaskType(WorkspaceModel):
    """A kind of task: its default team and priority, how many working days it should take, and the
    fields a task of this type carries. What follows it is in its transitions (flow.py)."""

    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    default_department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    default_priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    turnaround_days = models.PositiveSmallIntegerField(null=True, blank=True)
    fields = models.ManyToManyField(Field, through="TaskTypeField", related_name="+", blank=True)
    # The Plane label that shows the type in Plane's own lists.
    label = models.ForeignKey(Label, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_task_type"
        constraints = [
            models.UniqueConstraint(
                F("workspace"),
                Lower("name"),
                condition=Q(retired_at__isnull=True),
                name="teamos_task_type_name_unique",
                violation_error_message="A task type with this name already exists.",
            ),
            one_of("default_priority", Priority, "teamos_task_type_priority_check"),
            models.CheckConstraint(
                condition=Q(turnaround_days__isnull=True) | Q(turnaround_days__lte=365),
                name="teamos_task_type_turnaround_check",
                violation_error_message="The turnaround is at most 365 days.",
            ),
        ]


class IntakeTemplate(WorkspaceModel):
    """A form, or another system, that opens a parent record and its first tasks.

    title_pattern names its fields by key, like "Claim {reference}: {customer}", and their values are
    stored on the parent record. Another system sends a key: only its SHA-256 (key_hash) and its last
    four characters (key_hint) are kept.
    """

    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    title_pattern = models.TextField()
    fields = models.ManyToManyField(Field, through="IntakeTemplateField", related_name="+", blank=True)
    first_types = models.ManyToManyField(TaskType, through="IntakeTemplateFirstType", related_name="+", blank=True)
    key_hash = models.CharField(max_length=64, null=True, blank=True)
    key_hint = models.CharField(max_length=8, null=True, blank=True)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_intake_template"
        constraints = [
            models.UniqueConstraint(
                F("workspace"),
                Lower("name"),
                condition=Q(retired_at__isnull=True),
                name="teamos_intake_template_name_unique",
                violation_error_message="An intake template with this name already exists.",
            ),
        ]


class TaskTypeField(FieldUse):
    task_type = models.ForeignKey(TaskType, on_delete=models.CASCADE, related_name="+")

    class Meta(FieldUse.Meta):
        db_table = "teamos_task_type_field"
        constraints = [
            models.UniqueConstraint(
                fields=["task_type", "field"],
                name="teamos_task_type_field_unique",
                violation_error_message="This task type already has this field.",
            )
        ]


class IntakeTemplateField(FieldUse):
    template = models.ForeignKey(IntakeTemplate, on_delete=models.CASCADE, related_name="+")

    class Meta(FieldUse.Meta):
        db_table = "teamos_intake_template_field"
        constraints = [
            models.UniqueConstraint(
                fields=["template", "field"],
                name="teamos_intake_template_field_unique",
                violation_error_message="This intake template already has this field.",
            )
        ]


class IntakeTemplateFirstType(TeamosModel):
    """The task types an intake starts with, in order (was the first_type_ids id list)."""

    template = models.ForeignKey(IntakeTemplate, on_delete=models.CASCADE, related_name="+")
    task_type = models.ForeignKey(TaskType, on_delete=models.CASCADE, related_name="+")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "teamos_intake_template_first_type"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "task_type"],
                name="teamos_intake_template_first_type_unique",
                violation_error_message="This intake template already starts this task type.",
            ),
        ]


class TaskOrigin(models.TextChoices):
    PERSON = "person"
    INTAKE = "intake"
    CHAIN = "chain"
    RECURRING = "recurring"
    SYSTEM = "system"
    PLANE = "plane"


class Task(WorkspaceModel):
    """What a task has beyond Plane's fields: its type, its team, where it came from, and the marker of
    an owner who moved. Its field values are FieldValue rows on its work item.

    previous_issue is the task it follows, and transition the rule that made it; the tasks that follow
    one are those whose previous_issue it is. A task made by a schedule names it and its date. Either
    way, a second copy of the same task is refused.
    """

    id = None
    issue = models.OneToOneField(Issue, on_delete=models.CASCADE, primary_key=True, related_name=PLANE)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name=PLANE)
    type = models.ForeignKey(TaskType, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # The team; it stays with the task.
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    origin = models.CharField(max_length=10, choices=TaskOrigin.choices, null=True, blank=True)
    # A parent record (a claim, a case), not a task to do.
    is_parent = models.BooleanField(default=False)
    template = models.ForeignKey(IntakeTemplate, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    previous_issue = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    transition = models.ForeignKey(
        "TaskTypeTransition", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    schedule = models.ForeignKey("TaskSchedule", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    scheduled_for = models.DateField(null=True, blank=True)
    # The owner moved to another department; the task waits for the old lead.
    moved_at = models.DateTimeField(null=True, blank=True)
    moved_from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    moved_to_department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    # The position of the last escalation step taken; 0 none.
    escalation_level = models.PositiveSmallIntegerField(default=0)
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_task"
        constraints = [
            one_of("origin", TaskOrigin, "teamos_task_origin_check", null=True),
            models.UniqueConstraint(
                fields=["previous_issue", "transition"],
                condition=Q(previous_issue__isnull=False, transition__isnull=False),
                name="teamos_task_once_per_transition",
                violation_error_message="This work item has already led to its next task.",
            ),
            models.UniqueConstraint(
                fields=["schedule", "scheduled_for"],
                condition=Q(schedule__isnull=False),
                name="teamos_task_once_per_date",
                violation_error_message="This schedule has already made its task for this date.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "department"], name="teamos_task_department_idx")]
