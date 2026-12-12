# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Tasks. A task is a Plane work item of the Tasks project (identifier TSK); these tables hold what
Plane has no field for. Rebuilt from test-plane's custom_task_type, custom_intake_template and
custom_task.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from ..plane import Issue, Label, Project
from .base import PLANE, Priority, TeamosModel, WorkspaceModel, one_of
from .org import Department


class Recurrence(models.TextChoices):
    NONE = "none"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class TaskType(WorkspaceModel):
    """A kind of task: its default team and priority, how many working days it should take, and the
    type that follows it (the next task is made when one of this type is done)."""

    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    default_department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    default_priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    turnaround_days = models.PositiveSmallIntegerField(null=True, blank=True)
    next_type = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    recurrence = models.CharField(max_length=10, choices=Recurrence.choices, default=Recurrence.NONE)
    # The Plane label that shows the type in Plane's own lists.
    label = models.ForeignKey(Label, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_task_type"
        constraints = [
            models.UniqueConstraint(
                F("workspace"), Lower("name"), condition=Q(retired_at__isnull=True), name="teamos_task_type_name_unique"
            ),
            one_of("default_priority", Priority, "teamos_task_type_priority_check"),
            one_of("recurrence", Recurrence, "teamos_task_type_recurrence_check"),
            models.CheckConstraint(
                condition=Q(turnaround_days__isnull=True) | Q(turnaround_days__lte=365),
                name="teamos_task_type_turnaround_check",
            ),
            models.CheckConstraint(
                condition=Q(next_type__isnull=True) | ~Q(next_type=F("id")), name="teamos_task_type_not_self"
            ),
        ]


class IntakeTemplate(WorkspaceModel):
    """A form, or another system, that opens a parent record and its first tasks.

    title_pattern is like "Claim {reference}: {customer}"; fields is [{key, label, required}]. Another
    system sends a key: only its SHA-256 (key_hash) and its last four characters (key_hint) are kept.
    """

    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    title_pattern = models.TextField()
    fields = models.JSONField(default=list)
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
            ),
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
            models.UniqueConstraint(fields=["template", "task_type"], name="teamos_intake_template_first_type_unique"),
        ]


class TaskOrigin(models.TextChoices):
    PERSON = "person"
    INTAKE = "intake"
    CHAIN = "chain"
    RECURRING = "recurring"
    SYSTEM = "system"
    PLANE = "plane"


class Task(WorkspaceModel):
    """What a work item of the Tasks project has beyond Plane's fields: its type, its team, where it
    came from, the tasks before and after it in a chain, and the marker of an owner who moved."""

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
    intake_data = models.JSONField(null=True, blank=True)
    previous_issue = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    next_issue = models.ForeignKey(Issue, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    # The owner moved to another department; the task waits for the old lead.
    moved_at = models.DateTimeField(null=True, blank=True)
    moved_from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    moved_to_department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    escalation_level = models.PositiveSmallIntegerField(default=0)
    escalated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_task"
        constraints = [one_of("origin", TaskOrigin, "teamos_task_origin_check", null=True)]
        indexes = [models.Index(fields=["workspace", "department"], name="teamos_task_department_idx")]
