# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Every error comes back in one shape with its real reason: {"error": ..., "code": ...}."""

import uuid

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models.deletion import RestrictedError
from rest_framework import exceptions
from rest_framework.test import APIClient

from plane.db.models import Workspace
from plane.teamos.errors import TeamosError, describe, rules
from plane.teamos.models import Department, Field, Level, Role, TaskType, TaskTypeField


def teamos_constraints():
    for model in apps.get_app_config("teamos").get_models():
        for constraint in model._meta.constraints:
            yield model, constraint


def test_every_database_rule_has_its_own_reason():
    missing = [
        f"{model.__name__}: {c.name}"
        for model, c in teamos_constraints()
        if c.violation_error_message in (None, c.default_violation_error_message)
    ]
    assert missing == []
    assert all("is violated" not in reason for reason in rules().values())


def refused(make):
    """What describe() says about the IntegrityError that make() raises. Foreign keys are checked at
    once, as they are when a request commits."""
    with pytest.raises(IntegrityError) as raised, transaction.atomic():
        connection.cursor().execute("SET CONSTRAINTS ALL IMMEDIATE")
        make()
    status_code, body, _ = describe(raised.value)
    return status_code, body


@pytest.fixture
def workspace(db, create_user):
    return Workspace.objects.create(name="Harbour", owner=create_user, slug="harbour")


@pytest.mark.django_db
class TestDatabaseRules:
    def test_a_duplicate_name_is_a_conflict_with_the_rule_reason(self, workspace):
        Level.objects.create(workspace=workspace, name="Staff", rank=1)
        status_code, body = refused(lambda: Level.objects.create(workspace=workspace, name="staff", rank=2))
        assert status_code == 409
        assert body == {
            "error": "A level with this name already exists.",
            "code": "conflict",
            "rule": "teamos_level_name_unique",
        }

    def test_a_check_gives_its_reason(self, workspace):
        level = Level.objects.create(workspace=workspace, name="Staff", rank=1)
        dept = Department.objects.create(workspace=workspace, name="Claims")
        role = Role.objects.create(workspace=workspace, department=dept, level=level, name="Handler")
        role.reports_to_role = role
        status_code, body = refused(role.save)
        assert (status_code, body["code"], body["error"]) == (400, "invalid", "A role cannot report to itself.")

    def test_a_choice_check_lists_the_choices(self, workspace):
        status_code, body = refused(
            lambda: Level.objects.create(workspace=workspace, name="Staff", rank=1, assign_scope="everyone")
        )
        assert status_code == 400
        assert body["error"] == "assign_scope must be one of: own, named, any."
        assert body["rule"] == "teamos_level_assign_scope_check"

    def test_a_negative_count_names_the_field(self, workspace):
        status_code, body = refused(
            lambda: TaskType.objects.create(workspace=workspace, name="Survey", turnaround_days=-1)
        )
        assert (status_code, body["error"]) == (400, "Turnaround days cannot be negative.")

    def test_a_missing_reference_names_the_table(self, workspace):
        status_code, body = refused(
            lambda: TaskType.objects.create(workspace=workspace, name="Survey", default_department_id=uuid.uuid4())
        )
        assert (status_code, body["error"]) == (400, "It refers to a department that does not exist.")

    def test_a_record_in_use_says_what_uses_it(self, workspace):
        field = Field.objects.create(workspace=workspace, key="policy", label="Policy", type="text")
        for name in ("Survey", "Repair"):
            task_type = TaskType.objects.create(workspace=workspace, name=name)
            TaskTypeField.objects.create(task_type=task_type, field=field)
        with pytest.raises(RestrictedError) as raised:
            field.delete()
        status_code, body, _ = describe(raised.value)
        assert status_code == 409
        assert body == {"error": "It cannot be deleted while 2 task type fields still use it.", "code": "in_use"}


class TestOtherErrors:
    def test_a_teamos_error_keeps_its_reason_code_and_extras(self):
        error = TeamosError("This role still has people in it.", code="in_use", status=409, people=3)
        assert describe(error) == (
            409,
            {"error": "This role still has people in it.", "code": "in_use", "people": 3},
            {},
        )

    def test_input_errors_name_each_field(self):
        error = exceptions.ValidationError(
            {"name": ["This field is required."], "rank": ["A valid integer is required."]}
        )
        status_code, body, _ = describe(error)
        assert status_code == 400
        assert body == {
            "error": "name: This field is required.",
            "code": "invalid",
            "fields": {"name": "This field is required.", "rank": "A valid integer is required."},
        }

    def test_a_model_validation_error(self):
        status_code, body, _ = describe(DjangoValidationError({"end_date": "The end date is before the start date."}))
        assert (status_code, body["error"]) == (400, "end_date: The end date is before the start date.")
        assert body["fields"] == {"end_date": "The end date is before the start date."}

    @pytest.mark.django_db
    def test_a_missing_record_names_its_kind(self):
        with pytest.raises(Role.DoesNotExist) as raised:
            Role.objects.get(name="Nobody")
        assert describe(raised.value)[:2] == (
            404,
            {"error": "This role does not exist, or it has been deleted.", "code": "not_found"},
        )

    def test_an_unexpected_error_is_logged_and_named(self, monkeypatch):
        logged = []
        monkeypatch.setattr("plane.teamos.errors.log_exception", logged.append)
        error = ZeroDivisionError("division by zero")
        status_code, body, _ = describe(error)
        assert status_code == 500 and body["code"] == "server_error"
        assert "(ZeroDivisionError)" in body["error"] and "division by zero" not in body["error"]
        assert logged == [error]

    def test_drf_defaults_get_plain_words(self):
        assert (
            describe(exceptions.NotFound())[1]["error"] == "There is nothing at this address, or it has been deleted."
        )
        assert describe(exceptions.PermissionDenied())[1]["error"] == "You may not do this."
        assert describe(exceptions.Throttled(wait=30))[2] == {"Retry-After": "30"}


@pytest.mark.django_db
class TestUnknownAddresses:
    @pytest.fixture
    def signed_in(self, session_client):
        return session_client

    @pytest.mark.contract
    def test_an_unknown_address_is_a_404_in_the_shape(self, signed_in):
        for method in ("get", "post", "delete"):
            response = getattr(signed_in, method)("/api/teamos/no-such-thing/")
            assert response.status_code == 404
            assert response.json() == {"error": "There is no TeamOS API at this address.", "code": "not_found"}

    @pytest.mark.contract
    def test_a_missing_slash_is_pointed_out(self, signed_in):
        response = signed_in.get("/api/teamos/workspaces/harbour/me")
        assert response.status_code == 404
        assert response.json()["error"] == "Add a slash at the end of the address: /api/teamos/workspaces/harbour/me/"

    @pytest.mark.contract
    def test_signed_out_gets_the_shape_too(self):
        response = APIClient().get("/api/teamos/no-such-thing/")
        assert response.status_code == 401
        assert response.json() == {"error": "Sign in to Plane first.", "code": "not_authenticated"}
