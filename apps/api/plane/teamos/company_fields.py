# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The fields a work item template, a task type or an intake template asks for: read from a request,
checked, and saved. A field is the workspace's own (models/fields.py), shared by everything that names it:
a label the workspace already has (in any case) uses that field, and a new label adds one. A choice field
gets the options it did not have yet; an option is never taken away here, since something else may use it.
"""

import re

from django.db.models.functions import Lower

from .errors import TeamosError
from .models import Field, FieldOption

# The field types offered so far (the model has more: person, checkbox).
FIELD_TYPES = {"text": "Text", "number": "Number", "date": "Date", "datetime": "Date and time", "choice": "Choice"}
FIELD_LABEL_LIMIT, OPTION_LIMIT = 60, 80
MAX_FIELDS, MAX_OPTIONS = 30, 50
RELOAD = "reload the page and choose again"


def invalid(message):
    return TeamosError(message, fields={"fields": message})


def key_for(label, taken):
    """A field key from its label: Policy number -> policy_number, unique in the workspace."""
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:36] or "field"
    if not base[0].isalpha():
        base = f"f_{base}"[:36]
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def clean_options(label, raw):
    if not isinstance(raw, list):
        raise invalid(f'The options of "{label}" must be a list.')
    out = []
    for option in raw:
        option = " ".join(str(option).split())
        if not option or option.lower() in (o.lower() for o in out):
            continue
        if len(option) > OPTION_LIMIT:
            raise invalid(f'An option of "{label}" is longer than {OPTION_LIMIT} characters.')
        out.append(option)
    if len(out) > MAX_OPTIONS:
        raise invalid(f'The choice field "{label}" has more than {MAX_OPTIONS} options.')
    return out


def clean_fields(workspace, value, what="template"):
    """[(field or None, key, label, type, options, required)]: an existing field of the workspace, or one to
    add. what names the thing that asks for them, in a refusal ("each field of a task type …")."""
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise invalid("fields must be a list.")
    if len(value) > MAX_FIELDS:
        raise invalid(f"A {what} has at most {MAX_FIELDS} fields.")
    active = Field.objects.filter(workspace=workspace, retired_at__isnull=True)
    by_id = {str(f.id): f for f in active}
    by_label = {f.label.lower(): f for f in by_id.values()}
    taken = {f.key for f in by_id.values()}
    out, seen = [], set()
    for n, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise invalid(f"Field {n} must be an object.")
        required = item.get("required", False)
        if not isinstance(required, bool):
            raise invalid(f"required of field {n} must be true or false.")
        field = None
        if item.get("field_id"):
            field = by_id.get(str(item["field_id"]).lower())
            if field is None:
                raise invalid(f"Field {n} is no longer one of this workspace's fields: {RELOAD}.")
            label, kind = field.label, field.type
        else:
            label = " ".join(str(item.get("label") or "").split())
            if not label:
                raise invalid(f"Field {n} has no name.")
            if len(label) > FIELD_LABEL_LIMIT:
                raise invalid(
                    f'The field name "{label[:FIELD_LABEL_LIMIT]}…" is longer than {FIELD_LABEL_LIMIT} characters.'
                )
            kind = item.get("type") or "text"
            if kind not in FIELD_TYPES:
                raise invalid(f'The field "{label}" has an unknown type: use {", ".join(FIELD_TYPES)}.')
            field = by_label.get(label.lower())
            if field is not None and field.type != kind:
                raise invalid(
                    f'This workspace already has a field called "{field.label}", of the type '
                    f"{FIELD_TYPES.get(field.type, field.type)}. Choose that one as it is, or give the new field "
                    "another name."
                )
        if kind not in FIELD_TYPES:
            raise invalid(f'The field "{label}" is of a type that is not offered yet.')
        if label.lower() in seen:
            raise invalid(f'Two fields are called "{label}": each field of a {what} needs its own name.')
        seen.add(label.lower())
        options = clean_options(label, item.get("options") or []) if kind == "choice" else []
        if kind == "choice" and not options and (field is None or not field.options.filter(retired_at__isnull=True)):
            raise invalid(f'The choice field "{label}" needs at least one option.')
        if field is None:
            # The key a new field will get, so a title may name it already.
            key = key_for(label, taken)
            taken.add(key)
        else:
            key = field.key
        out.append((field, key, label, kind, options, required))
    return out


def save_field_uses(workspace, fields, uses, make_use):
    """Save the fields as cleaned: uses is the queryset of the current use rows, deleted first; make_use(field,
    required, position) creates one. A new label adds a field to the workspace; a choice field gets the options
    it did not have yet."""
    uses.delete()
    for position, (field, key, label, kind, options, required) in enumerate(fields):
        if field is None:
            field = Field.objects.create(workspace=workspace, key=key, label=label, type=kind)
        if kind == "choice":
            have = {o.label.lower() for o in field.options.filter(retired_at__isnull=True)}
            last = field.options.count()
            for option in options:
                if option.lower() not in have:
                    FieldOption.objects.create(field=field, label=option, position=last)
                    have.add(option.lower())
                    last += 1
        make_use(field, required, position)


def field_dict(field, options=None):
    """A field as the pages show it: id, key, label, type and its options."""
    if options is None:
        options = field.options.filter(retired_at__isnull=True).order_by("position")
    return {
        "id": field.id,
        "key": field.key,
        "label": field.label,
        "type": field.type,
        "options": [{"id": o.id, "label": o.label} for o in options],
    }


def fields_of_workspace(workspace):
    """The workspace's fields of the types offered, by label."""
    fields = Field.objects.filter(workspace=workspace, retired_at__isnull=True, type__in=list(FIELD_TYPES))
    return [field_dict(f) for f in fields.order_by(Lower("label"))]


def uses_dict(uses):
    """[{field_id, key, label, type, options, required}] of use rows (with their field), in order."""
    return [
        {
            "field_id": use.field.id,
            "key": use.field.key,
            "label": use.field.label,
            "type": use.field.type,
            "options": field_dict(use.field)["options"],
            "required": use.required,
        }
        for use in uses
    ]
