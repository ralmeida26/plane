# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The value of a company field on a work item: read from a request, checked, and shown.

A value is one teamos_field_value row (models/fields.py), in the column for its field's type, so values can
be searched and sorted; an empty value is a row with every column empty. This replaces the "Label: value"
lines test-plane kept at the top of a work item's description (ADR 0006).

What a request may send for each type: text, a string (up to 2000 characters); number, a number or a string
of one; date, "YYYY-MM-DD"; datetime, an ISO 8601 time ("2026-12-13T08:30:00+04:00"; without an offset it is
the workspace's own time zone); choice, an option's id or its label (any case); person, a member's id;
checkbox, true or false. An empty string or null leaves the field empty.
"""

import datetime
import uuid
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from django.utils.dateparse import parse_datetime

from .models import FieldOption
from .plane import WorkspaceMember

TEXT_LIMIT = 2000
# value_number holds 24 digits, 6 of them after the point.
LARGEST = Decimal("1e18")
COLUMNS = {
    "text": "value_text",
    "number": "value_number",
    "date": "value_date",
    "datetime": "value_datetime",
    "choice": "value_option",
    "person": "value_user",
    "checkbox": "value_bool",
}


def options_by_field(fields):
    """{field id: [options in order]} of the choice fields among fields, retired options left out."""
    out = {field.id: [] for field in fields if field.type == "choice"}
    for option in FieldOption.objects.filter(field_id__in=list(out), retired_at__isnull=True).order_by("position"):
        out[option.field_id].append(option)
    return out


def empty(raw):
    return raw is None or (isinstance(raw, str) and not raw.strip())


def parse(field, raw, options, workspace):
    """{column: value} for raw, the value a request gave the field; {} when it is empty. Raises ValueError
    with the reason the person reads."""
    if empty(raw):
        return {}
    label = field.label
    if field.type == "text":
        if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
            raise ValueError(f"{label}: type some text.")
        text = str(raw).strip()
        if len(text) > TEXT_LIMIT:
            raise ValueError(f"{label}: at most {TEXT_LIMIT} characters.")
        return {"value_text": text}
    if field.type == "number":
        if isinstance(raw, bool):
            raise ValueError(f"{label}: type a number.")
        try:
            number = Decimal(str(raw).strip().replace(" ", ""))
        except InvalidOperation:
            raise ValueError(f"{label}: type a number.") from None
        if not number.is_finite():
            raise ValueError(f"{label}: type a number.")
        if abs(number) >= LARGEST:
            raise ValueError(f"{label}: the number is too large.")
        return {"value_number": number.quantize(Decimal("0.000001")).normalize()}
    if field.type == "date":
        try:
            return {"value_date": datetime.date.fromisoformat(str(raw).strip())}
        except ValueError:
            raise ValueError(f"{label}: type a date as YYYY-MM-DD.") from None
    if field.type == "datetime":
        return {"value_datetime": a_moment(raw, workspace, label)}
    if field.type == "choice":
        text = str(raw).strip()
        for option in options:
            if str(option.id) == text or option.label.lower() == text.lower():
                return {"value_option": option}
        choices = ", ".join(option.label for option in options) or "none yet"
        raise ValueError(f"{label}: choose one of: {choices}.")
    if field.type == "person":
        try:
            user_id = uuid.UUID(str(raw))
        except ValueError:
            user_id = None
        member = (
            WorkspaceMember.objects.filter(workspace=workspace, member_id=user_id, is_active=True)
            .select_related("member")
            .first()
            if user_id
            else None
        )
        if member is None:
            raise ValueError(f"{label}: choose a member of the workspace.")
        return {"value_user": member.member}
    if field.type == "checkbox":
        if isinstance(raw, bool):
            return {"value_bool": raw}
        raise ValueError(f"{label}: true or false.")
    raise ValueError(f"{label}: this field has an unknown type.")


def zone_of(workspace):
    try:
        return ZoneInfo(getattr(workspace, "timezone", None) or "UTC")
    except Exception:  # an unknown zone name: UTC, as Plane's own default
        return ZoneInfo("UTC")


def a_moment(raw, workspace, label):
    """An aware datetime from ISO 8601 text (or a datetime); a time with no offset is the workspace's."""
    if isinstance(raw, datetime.datetime):
        moment = raw
    else:
        text = str(raw).strip().replace(" ", "T", 1)
        try:
            moment = parse_datetime(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
        except ValueError:
            moment = None
        if moment is None:
            raise ValueError(f"{label}: type a date and time as YYYY-MM-DDTHH:MM, with its offset or without.")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone_of(workspace))
    return moment


def local_moment(moment, workspace):
    """The moment in the workspace's own time zone, as a datetime-local input takes it: YYYY-MM-DDTHH:MM."""
    return moment.astimezone(zone_of(workspace)).strftime("%Y-%m-%dT%H:%M")


def number_text(number):
    text = format(number.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def person_name(user):
    return " ".join(part for part in (user.first_name, user.last_name) if part) or user.display_name


def shown(field, row, options):
    """{field_id, key, label, type, options, value, text}: the value as a form sends it back (value) and as a
    person reads it (text); both empty when the field has no value."""
    value, text = None, ""
    if row is not None:
        if row.value_text is not None:
            value = text = row.value_text
        elif row.value_number is not None:
            value = text = number_text(row.value_number)
        elif row.value_date is not None:
            value = text = row.value_date.isoformat()
        elif row.value_datetime is not None:
            value = local_moment(row.value_datetime, field.workspace)
            text = value.replace("T", " ")
        elif row.value_option_id is not None:
            value, text = str(row.value_option_id), row.value_option.label
        elif row.value_user_id is not None:
            value, text = str(row.value_user_id), person_name(row.value_user)
        elif row.value_bool is not None:
            value, text = row.value_bool, "Yes" if row.value_bool else "No"
    return {
        "field_id": str(field.id),
        "key": field.key,
        "label": field.label,
        "type": field.type,
        "options": [{"id": str(option.id), "label": option.label} for option in options],
        "value": value,
        "text": text,
    }
