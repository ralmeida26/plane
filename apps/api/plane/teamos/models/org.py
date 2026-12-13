# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The role map: levels, departments, roles, people, and each person's history.

A company defines its own ladder of levels, its departments and its roles; a role reports to one
other role on a higher level, and people hold roles. Nothing refers to a level, department or role
by name. Rebuilt from test-plane's custom_level, custom_department, custom_role, custom_person,
custom_person_history and custom_manager_snapshot.
"""

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone

from .base import PLANE, AssignScope, VisibilityScope, WorkspaceModel, one_of


class PermissionFields(models.Model):
    """Permissions and scopes of a level, or a role's overrides of them. Empty means automatic."""

    can_create_tickets = models.BooleanField(null=True)
    can_create_projects = models.BooleanField(null=True)
    can_assign = models.BooleanField(null=True)
    can_reassign = models.BooleanField(null=True)
    can_edit_chart = models.BooleanField(null=True)
    assign_scope = models.CharField(max_length=10, choices=AssignScope.choices, null=True, blank=True)
    visibility_scope = models.CharField(max_length=10, choices=VisibilityScope.choices, null=True, blank=True)

    class Meta:
        abstract = True
        constraints = [
            one_of("assign_scope", AssignScope, "teamos_%(class)s_assign_scope_check", null=True),
            one_of("visibility_scope", VisibilityScope, "teamos_%(class)s_visibility_scope_check", null=True),
        ]


class Level(WorkspaceModel, PermissionFields):
    """One rung of the company's ladder. Rank 1 is the top."""

    name = models.CharField(max_length=255)
    rank = models.IntegerField()
    # With assign_scope "named": the departments a holder may assign to (was the assign_departments id list).
    assign_departments = models.ManyToManyField(
        "Department", related_name="+", blank=True, db_table="teamos_level_assign_department"
    )
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_level"
        constraints = [
            *PermissionFields.Meta.constraints,
            models.UniqueConstraint(
                F("workspace"),
                Lower("name"),
                condition=Q(retired_at__isnull=True),
                name="teamos_level_name_unique",
                violation_error_message="A level with this name already exists.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "rank"], name="teamos_level_rank_idx")]


class Department(WorkspaceModel):
    """A named unit with one lead role. The department above it follows from the role map."""

    name = models.CharField(max_length=255)
    lead_role = models.ForeignKey("Role", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    merged_into = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_department"
        constraints = [
            models.UniqueConstraint(
                F("workspace"),
                Lower("name"),
                condition=Q(retired_at__isnull=True),
                name="teamos_department_name_unique",
                violation_error_message="A department with this name already exists.",
            ),
        ]


class Role(WorkspaceModel, PermissionFields):
    """A job title (a designation) in one department, on one level, reporting to one other role.

    Its name is unique in the company. deactivated_at: it can no longer be newly given to anyone, and those who
    hold it keep it; retired_at: it is gone (only once nobody holds it), and its name is free again.
    """

    department = models.ForeignKey(Department, on_delete=models.RESTRICT, related_name="roles")
    level = models.ForeignKey(Level, on_delete=models.RESTRICT, related_name="roles")
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    deactivated_at = models.DateTimeField(null=True, blank=True)
    reports_to_role = models.ForeignKey(
        "self", on_delete=models.RESTRICT, null=True, blank=True, related_name="reporting_roles"
    )
    acting_person = models.ForeignKey("Person", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    assign_departments = models.ManyToManyField(
        Department, related_name="+", blank=True, db_table="teamos_role_assign_department"
    )
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "teamos_role"
        constraints = [
            *PermissionFields.Meta.constraints,
            models.UniqueConstraint(
                F("workspace"),
                Lower("name"),
                condition=Q(retired_at__isnull=True),
                name="teamos_role_name_unique",
                violation_error_message="The company already has a role with this name.",
            ),
            models.CheckConstraint(
                condition=Q(reports_to_role__isnull=True) | ~Q(reports_to_role=F("id")),
                name="teamos_role_not_self",
                violation_error_message="A role cannot report to itself.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "reports_to_role"], name="teamos_role_reports_idx")]


class Person(WorkspaceModel):
    """An employee who holds one role, in the chart from start_date until the day before end_date.

    user is their Plane login, empty until it is linked. reports_to_role overrides the role map and is
    normally empty. link_by_email: a login that joins the workspace with this person's email is linked
    to them by itself; false once HR has unlinked a login by hand.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    full_name = models.CharField(max_length=255)
    email = models.EmailField(null=True, blank=True)
    role = models.ForeignKey(Role, on_delete=models.RESTRICT, related_name="people")
    reports_to_role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    start_date = models.DateField(default=timezone.localdate)
    end_date = models.DateField(null=True, blank=True)
    link_by_email = models.BooleanField(default=True)

    class Meta:
        db_table = "teamos_person"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=F("start_date")),
                name="teamos_person_dates",
                violation_error_message="A person's end date cannot be before their start date.",
            ),
            models.UniqueConstraint(
                fields=["workspace", "user"],
                condition=Q(user__isnull=False),
                name="teamos_person_user_unique",
                violation_error_message="This Plane account is already linked to another person in the chart.",
            ),
        ]
        indexes = [models.Index(fields=["workspace", "role"], name="teamos_person_role_idx")]


class HistoryKind(models.TextChoices):
    JOIN = "join"
    MOVE = "move"
    LEAVE = "leave"
    RETURN = "return"


class PersonHistory(WorkspaceModel):
    """Every role a person has held. A row not applied yet, with a date ahead, is a planned change."""

    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="history")
    kind = models.CharField(max_length=10, choices=HistoryKind.choices)
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    reports_to_role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    # The names at the time, so the history still reads right after a rename or a retirement.
    role_name = models.CharField(max_length=255, null=True, blank=True)
    department_name = models.CharField(max_length=255, null=True, blank=True)
    effective_date = models.DateField()
    applied_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )

    class Meta:
        db_table = "teamos_person_history"
        constraints = [one_of("kind", HistoryKind, "teamos_person_history_kind_check")]
        indexes = [
            models.Index(fields=["person", "effective_date"], name="teamos_history_person_idx"),
            models.Index(
                fields=["workspace", "effective_date"],
                condition=Q(applied_at__isnull=True, cancelled_at__isnull=True),
                name="teamos_history_due_idx",
            ),
        ]


class ManagerSnapshot(WorkspaceModel):
    """Who each person's manager was at the last look, to tell them when it changes."""

    person = models.OneToOneField(Person, on_delete=models.CASCADE, related_name="+")
    manager_person = models.ForeignKey(Person, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        db_table = "teamos_manager_snapshot"
