# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Survey jobs (surveys.py): the visits of a surveyor to a survey job, from the clock-in (a pick) to the
clock-out (a submit or a release)."""

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from ..plane import Issue, Project
from .base import PLANE, WorkspaceModel, one_of


class VisitEnd(models.TextChoices):
    SUBMITTED = "submitted"
    RELEASED = "released"


class SurveyVisit(WorkspaceModel):
    """A visit to a survey job: test-plane's pair of "Clocked in" / "Clocked out" comments (external_id
    "<KEY>:in:<n>" and "<KEY>:out:<n>", surveyor/survey.sh), kept as a row so the times can be counted. number is
    the visit's number on its job, from 1; a job has at most one open visit (ended_at empty). surveyor is whose
    visit it is (the person mentioned in the comments); was_assigned, that they were assigned before the pick, so
    a release leaves them assigned."""

    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name=PLANE)
    work_item = models.ForeignKey(Issue, on_delete=models.CASCADE, related_name=PLANE)
    surveyor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    number = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_how = models.CharField(max_length=10, null=True, blank=True)
    was_assigned = models.BooleanField(default=False)
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name=PLANE
    )

    class Meta:
        db_table = "teamos_survey_visit"
        constraints = [
            models.UniqueConstraint(
                F("work_item"),
                F("number"),
                name="teamos_survey_visit_number_unique",
                violation_error_message="This survey job already has a visit with this number.",
            ),
            models.UniqueConstraint(
                F("work_item"),
                condition=Q(ended_at__isnull=True),
                name="teamos_survey_visit_one_open",
                violation_error_message="This survey job already has an open visit: submit or release it first.",
            ),
            one_of("ended_how", VisitEnd, "teamos_survey_visit_ended_how_check", null=True),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True, ended_how__isnull=True)
                | Q(ended_at__isnull=False, ended_how__isnull=False),
                name="teamos_survey_visit_ended_check",
                violation_error_message="A visit that has ended says how: submitted or released.",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=F("started_at")),
                name="teamos_survey_visit_order_check",
                violation_error_message="A visit cannot end before it starts.",
            ),
        ]
        indexes = [
            models.Index(F("workspace"), F("started_at"), name="teamos_survey_visit_at_idx"),
            models.Index(F("surveyor"), F("started_at"), name="teamos_survey_visit_who_idx"),
        ]
