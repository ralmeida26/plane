# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fields a company adds to its work items, such as a policy number or a visit date.

A field is defined once per workspace and used by work item templates, intake templates and task
types (each through its own table, built on FieldUse). Its value on a work item is a FieldValue row,
in the column for its type, so values can be searched and sorted. This replaces test-plane's three
JSON field lists and the "Label: value" lines it kept in descriptions (ADR 0006).
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Func, IntegerField, Q
from django.db.models.functions import Lower
from django.db.models.lookups import LessThanOrEqual

from ..plane import Issue
from .base import PLANE, TeamosModel, WorkspaceModel, one_of


class FieldType(models.TextChoices):
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    # A moment: a date and a time of day, kept in UTC (a clock-in, a visit's start).
    DATETIME = "datetime"
    # One of the field's options.
    CHOICE = "choice"
    # A member of the workspace.
    PERSON = "person"
    CHECKBOX = "checkbox"


class Field(WorkspaceModel):
    """A field of the company's. key names it in title patterns ({key}) and in the API."""

    key = models.CharField(max_length=40)
    label = models.CharField(max_length=255)
    type = models.CharField(max_length=10, choices=FieldType.choices)
    help_text = models.TextField(null=True, blank=True)
    # A field with values is retired, never deleted, so its values stay readable.
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_field"
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "key"],
                condition=Q(retired_at__isnull=True),
                name="teamos_field_key_unique",
                violation_error_message="A field with this key already exists.",
            ),
            models.UniqueConstraint(
                F("workspace"),
                Lower("label"),
                condition=Q(retired_at__isnull=True),
                name="teamos_field_label_unique",
                violation_error_message="A field with this label already exists.",
            ),
            models.CheckConstraint(
                condition=Q(key__regex=r"^[a-z][a-z0-9_]*$"),
                name="teamos_field_key_check",
                violation_error_message=(
                    "A field key starts with a lowercase letter "
                    "and holds only lowercase letters, digits and underscores."
                ),
            ),
            one_of("type", FieldType, "teamos_field_type_check"),
        ]


class FieldOption(TeamosModel):
    """One answer of a choice field, in the order the picker shows."""

    field = models.ForeignKey(Field, on_delete=models.CASCADE, related_name="options")
    label = models.CharField(max_length=255)
    position = models.PositiveSmallIntegerField(default=0)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_field_option"
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                F("field"),
                Lower("label"),
                condition=Q(retired_at__isnull=True),
                name="teamos_field_option_unique",
                violation_error_message="This field already has an option with this label.",
            ),
        ]


class FieldUse(TeamosModel):
    """A field that a template or a task type asks for, in the order its form shows."""

    field = models.ForeignKey(Field, on_delete=models.RESTRICT, related_name="+")
    required = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        abstract = True
        ordering = ["position"]


VALUE_COLUMNS = [
    "value_text",
    "value_number",
    "value_date",
    "value_datetime",
    "value_option",
    "value_user",
    "value_bool",
]


class FieldValue(WorkspaceModel):
    """The value of one field on one Plane work item. Only the column for the field's type is set."""

    issue = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name=PLANE)
    field = models.ForeignKey(Field, on_delete=models.RESTRICT, related_name="+")
    value_text = models.TextField(null=True, blank=True)
    value_number = models.DecimalField(max_digits=24, decimal_places=6, null=True, blank=True)
    value_date = models.DateField(null=True, blank=True)
    value_datetime = models.DateTimeField(null=True, blank=True)
    value_option = models.ForeignKey(FieldOption, on_delete=models.RESTRICT, null=True, blank=True, related_name="+")
    value_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    value_bool = models.BooleanField(null=True, blank=True)

    class Meta:
        db_table = "teamos_field_value"
        constraints = [
            models.UniqueConstraint(
                fields=["issue", "field"],
                name="teamos_field_value_unique",
                violation_error_message="This work item already has a value for this field.",
            ),
            models.CheckConstraint(
                condition=LessThanOrEqual(
                    Func(*[F(c) for c in VALUE_COLUMNS], function="num_nonnulls", output_field=IntegerField()), 1
                ),
                name="teamos_field_value_one_column",
                violation_error_message=(
                    "A field value is one thing only: text, a number, a date, a date and time, an option, a person "
                    "or a checkbox."
                ),
            ),
        ]
        indexes = [
            models.Index(fields=["field", "value_number"], name="teamos_field_value_number_idx"),
            models.Index(fields=["field", "value_date"], name="teamos_field_value_date_idx"),
            models.Index(fields=["field", "value_option"], name="teamos_field_value_option_idx"),
            models.Index(fields=["field", "value_user"], name="teamos_field_value_user_idx"),
        ]
