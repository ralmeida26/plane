# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One shape for every TeamOS error, with the real reason.

    {"error": "<the reason, in words the person can act on>", "code": "<what kind of error>"}

An error about the input adds "fields" ({field: reason}). A refusal by a database rule adds "rule"
(the constraint's name), and its reason is the rule's own violation_error_message, written next to
the rule in the models. A page shows "error" as it is: the real reason, never a generic error (CONTRIBUTING.md, rule 6).
"""

import re
from functools import cache

from django.apps import apps
from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, models
from django.db.models.deletion import ProtectedError, RestrictedError
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import set_rollback

from .plane import log_exception

# Messages DRF gives when nobody wrote a better one.
SIGN_IN = "Sign in to Plane first."
NOT_FOUND = "There is nothing at this address, or it has been deleted."
NOT_ALLOWED = "You may not do this."

# Postgres error codes (SQLSTATE) of the integrity errors.
UNIQUE, CHECK, NOT_NULL, FOREIGN_KEY = "23505", "23514", "23502", "23503"
POSITIVE_FIELDS = (models.PositiveIntegerField, models.PositiveSmallIntegerField, models.PositiveBigIntegerField)


class TeamosError(exceptions.APIException):
    """A refusal with its reason. Raised from a view, it reaches the page as it is:
    raise TeamosError("This role still has people in it.", code="in_use", status=409)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid"

    def __init__(self, message, code=None, status=None, **extra):
        super().__init__(message, code or self.default_code)
        if status is not None:
            self.status_code = status
        self.extra = extra


@cache
def rules():
    """{constraint name: reason} for every database rule of ours. Postgres names the check on a
    positive number column <table>_<column>_check."""
    out = {}
    for model in apps.get_app_config("teamos").get_models():
        for constraint in model._meta.constraints:
            out[constraint.name] = constraint.get_violation_error_message()
        for field in model._meta.concrete_fields:
            if isinstance(field, POSITIVE_FIELDS):
                out[f"{model._meta.db_table}_{field.column}_check"] = (
                    f"{field.verbose_name.capitalize()} cannot be negative."
                )
    return out


def plural(count, model):
    name = model._meta.verbose_name if count == 1 else model._meta.verbose_name_plural
    return f"{count} {name}"


def in_list(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def first_message(detail):
    """The first message in a DRF or Django error detail, with the field it is about."""
    if isinstance(detail, dict):
        for field, inner in detail.items():
            message, _ = first_message(inner)
            return message, field
    if isinstance(detail, (list, tuple)):
        return first_message(detail[0]) if detail else ("The request is not valid.", None)
    return str(detail), None


def fields_of(detail):
    """{field: its first reason} from a DRF or Django error detail, or None."""
    if not isinstance(detail, dict):
        return None
    return {field: first_message(inner)[0] for field, inner in detail.items()}


def describe_integrity_error(exc):
    """(status, body) for an IntegrityError: the reason of the rule that refused the change."""
    cause = exc.__cause__
    diag = getattr(cause, "diag", None)
    sqlstate = getattr(cause, "sqlstate", None)
    name = getattr(diag, "constraint_name", None)
    if sqlstate == NOT_NULL:
        return status.HTTP_400_BAD_REQUEST, {"error": f"{diag.column_name} is required.", "code": "invalid"}
    if sqlstate == FOREIGN_KEY:
        detail = getattr(diag, "message_detail", "") or ""
        if "is still referenced" in detail:
            return status.HTTP_409_CONFLICT, {
                "error": "It cannot be deleted while other records still use it.",
                "code": "in_use",
            }
        table = re.search(r'is not present in table "(\w+)"', detail)
        thing = table.group(1).removeprefix("teamos_").replace("_", " ") if table else "record"
        return status.HTTP_400_BAD_REQUEST, {"error": f"It refers to a {thing} that does not exist.", "code": "invalid"}
    code, status_code = (
        ("conflict", status.HTTP_409_CONFLICT) if sqlstate == UNIQUE else ("invalid", status.HTTP_400_BAD_REQUEST)
    )
    reason = rules().get(name) or (f"This breaks the database rule {name}." if name else "This breaks a database rule.")
    body = {"error": reason, "code": code}
    if name:
        body["rule"] = name
    return status_code, body


def describe(exc, view=None):
    """(status, body, headers) for any exception a view raised."""
    headers = {}
    if isinstance(exc, Http404):
        exc = exceptions.NotFound(*exc.args)
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied(*exc.args)

    if isinstance(exc, TeamosError):
        return exc.status_code, {"error": str(exc.detail), "code": exc.get_codes(), **exc.extra}, headers
    if isinstance(exc, exceptions.ValidationError):
        message, field = first_message(exc.detail)
        body = {"error": f"{field}: {message}" if field and field != "non_field_errors" else message, "code": "invalid"}
        if fields_of(exc.detail):
            body["fields"] = fields_of(exc.detail)
        return exc.status_code, body, headers
    if isinstance(exc, exceptions.APIException):
        # As Plane's own handler (auth_exception_handler): signed out is always 401, which sends
        # Plane's web app to its sign-in page. A failed sign-in follows DRF: 401 with a challenge, else 403.
        if isinstance(exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)) and view is not None:
            auth_header = view.get_authenticate_header(view.request)
            if auth_header:
                headers["WWW-Authenticate"] = auth_header
            elif isinstance(exc, exceptions.AuthenticationFailed):
                exc.status_code = status.HTTP_403_FORBIDDEN
        if getattr(exc, "wait", None):
            headers["Retry-After"] = str(int(exc.wait))
        message = str(exc.detail)
        if isinstance(exc, exceptions.NotAuthenticated):
            message = SIGN_IN
        elif message == str(type(exc).default_detail):
            message = {exceptions.NotFound: NOT_FOUND, exceptions.PermissionDenied: NOT_ALLOWED}.get(type(exc), message)
        codes = exc.get_codes()
        return exc.status_code, {"error": message, "code": codes if isinstance(codes, str) else "error"}, headers
    if isinstance(exc, (ProtectedError, RestrictedError)):
        used = exc.protected_objects if isinstance(exc, ProtectedError) else exc.restricted_objects
        counts = {}
        for obj in used:
            counts[type(obj)] = counts.get(type(obj), 0) + 1
        users = in_list([plural(n, model) for model, n in counts.items()]) if counts else "other records"
        verb = "uses" if sum(counts.values()) == 1 else "use"
        return (
            status.HTTP_409_CONFLICT,
            {"error": f"It cannot be deleted while {users} still {verb} it.", "code": "in_use"},
            headers,
        )
    if isinstance(exc, ObjectDoesNotExist):
        model = next((m for m in apps.get_models() if type(exc) is m.DoesNotExist), None)
        name = model._meta.verbose_name if model else "record"
        return (
            status.HTTP_404_NOT_FOUND,
            {"error": f"This {name} does not exist, or it has been deleted.", "code": "not_found"},
            headers,
        )
    if isinstance(exc, IntegrityError):
        return (*describe_integrity_error(exc), headers)
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "error_dict") else exc.messages
        message, field = first_message(detail)
        body = {"error": f"{field}: {message}" if field and field != "__all__" else message, "code": "invalid"}
        if fields_of(detail):
            body["fields"] = fields_of(detail)
        return status.HTTP_400_BAD_REQUEST, body, headers
    log_exception(exc)
    return (
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        {
            "error": f"TeamOS could not finish this because of an unexpected error ({type(exc).__name__}). "
            "It has been logged.",
            "code": "server_error",
        },
        headers,
    )


def error_response(exc, view=None):
    """The response for an exception a view raised, in the one shape. Any open transaction is rolled back."""
    status_code, body, headers = describe(exc, view)
    set_rollback()
    return Response(body, status=status_code, headers=headers)
