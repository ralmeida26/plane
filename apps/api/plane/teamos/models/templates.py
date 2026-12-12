# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Work item templates of a project (Plane Community Edition has none). Rebuilt from test-plane's
custom_work_item_template.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from ..plane import Label, Project, State
from .base import PLANE, Priority, WorkspaceModel, one_of
from .fields import Field, FieldUse
from .org import Role


class WorkItemTemplate(WorkspaceModel):
    """What a new work item of the project starts with, and the fields it must carry.

    title may name a field by key ({key}). The fields are the workspace's own (fields.py), and their
    values are stored on the work item. A template is removed by setting deleted_at, and its name is
    free again.
    """

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name=PLANE)
    name = models.CharField(max_length=255)
    # What it is for, shown in the picker.
    about = models.TextField(null=True, blank=True)
    # Picked for every new work item of the project.
    is_default = models.BooleanField(default=False)
    title = models.TextField(null=True, blank=True)
    description_html = models.TextField(null=True, blank=True)
    state = models.ForeignKey(State, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE)
    priority = models.CharField(max_length=10, choices=Priority.choices, null=True, blank=True)
    # These three were id lists (label_ids, assignee_ids, assignee_role_ids).
    labels = models.ManyToManyField(Label, related_name=PLANE, blank=True, db_table="teamos_work_item_template_label")
    assignees = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name=PLANE, blank=True, db_table="teamos_work_item_template_assignee"
    )
    # Only holders of these roles may be assigned; none means anyone.
    assignee_roles = models.ManyToManyField(
        Role, related_name="+", blank=True, db_table="teamos_work_item_template_assignee_role"
    )
    # A new work item must have an assignee.
    assignee_required = models.BooleanField(default=False)
    fields = models.ManyToManyField(Field, through="WorkItemTemplateField", related_name="+", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_work_item_template"
        constraints = [
            models.UniqueConstraint(
                F("project"),
                Lower("name"),
                condition=Q(deleted_at__isnull=True),
                name="teamos_work_item_template_name_unique",
                violation_error_message="This project already has a work item template with this name.",
            ),
            models.UniqueConstraint(
                fields=["project"],
                condition=Q(is_default=True, deleted_at__isnull=True),
                name="teamos_work_item_template_one_default",
                violation_error_message="This project already has a default work item template.",
            ),
            one_of("priority", Priority, "teamos_work_item_template_priority_check", null=True),
        ]


class WorkItemTemplateField(FieldUse):
    template = models.ForeignKey(WorkItemTemplate, on_delete=models.CASCADE, related_name="+")

    class Meta(FieldUse.Meta):
        db_table = "teamos_work_item_template_field"
        constraints = [
            models.UniqueConstraint(
                fields=["template", "field"],
                name="teamos_work_item_template_field_unique",
                violation_error_message="This template already has this field.",
            )
        ]
