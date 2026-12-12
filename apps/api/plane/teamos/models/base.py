# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What every TeamOS table has, and the value lists its columns are checked against."""

import uuid

from django.db import models
from django.db.models import Q

from ..plane import Workspace

# A link from one of our tables to one of Plane's uses related_name="+": Plane's models get no new
# attribute, and Plane's soft delete (plane/bgtasks/deletion_task.py) leaves our rows alone. Only a
# real delete of the Plane row reaches ours, through on_delete, as in test-plane's foreign keys.
PLANE = "+"


class TeamosModel(models.Model):
    """A row with a random id, and the times it was made and last saved (set by Django on save)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class WorkspaceModel(TeamosModel):
    """A row of one workspace (one company). It goes when the workspace is deleted for good."""

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name=PLANE)

    class Meta:
        abstract = True


def one_of(field, choices, name, null=False):
    """A database check that a column holds one of the choices (Django checks choices only in forms)."""
    condition = Q(**{f"{field}__in": choices.values})
    if null:
        condition |= Q(**{f"{field}__isnull": True})
    return models.CheckConstraint(
        condition=condition,
        name=name,
        violation_error_message=f"{field} must be one of: {', '.join(choices.values)}.",
    )


class AssignScope(models.TextChoices):
    OWN = "own"
    NAMED = "named"
    ANY = "any"


class VisibilityScope(models.TextChoices):
    SELF = "self"
    OWN = "own"
    BELOW = "below"
    ALL = "all"


class Priority(models.TextChoices):
    # Plane's own priorities.
    URGENT = "urgent"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"
