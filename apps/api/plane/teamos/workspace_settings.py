# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""A workspace's own settings: the company's limits and words, one teamos_setting row per key, each
change written to the audit trail. Rebuilt from test-plane's org/settings.py (its custom_setting table).

A key with no row has its default, as has a stored value that no longer passes its checks. Reading is for
every member; changing them is for an admin of the workspace or a role that may manage the company set-up, as in
test-plane. Each change writes one audit row (area "settings") with the values before and after.
"""

from dataclasses import dataclass

from django.db import connection, transaction

from .errors import TeamosError
from .models import Setting

# The advisory lock of a change, with the workspace id (hashtext) as its second key: two changes at the
# same moment take turns, so each audit row has the values it really changed from.
CHANGE_LOCK = 7_770_102


@dataclass(frozen=True)
class Definition:
    default: object
    kind: str  # "int" or "text"
    low: int  # for "text": the shortest length
    high: int  # for "text": the longest length
    label: str
    help: str
    # Set: only an admin of the workspace changes it, and this is why (the refusal, for anyone else).
    admin_only: str | None = None


SETTINGS = {
    "level_term": Definition(
        "Level",
        "text",
        1,
        30,
        "What a step of the ladder is called",
        "Level, Band, Grade, or the company's own word. The Org structure page uses it in its labels.",
    ),
    "open_task_limit": Definition(
        10,
        "int",
        1,
        200,
        "Open tasks before a warning",
        "Assigning to someone who already has this many open tasks asks for a confirmation; taking a task "
        "from the queue is refused at this number.",
    ),
    "escalation_days": Definition(
        2,
        "int",
        0,
        60,
        "Working days overdue before a ticket escalates",
        "An open ticket this many working days past its deadline goes to the team lead, and after the same "
        "again to the role above. 0 switches escalation off.",
    ),
    "archive_days": Definition(
        30,
        "int",
        0,
        3650,
        "Days after Done before a ticket is archived",
        "Done and Cancelled tickets are archived this many days after they closed. 0 = never.",
    ),
    # How long TeamOS keeps what grows every day (retention.py).
    "notification_days": Definition(
        90,
        "int",
        0,
        3650,
        "Days a notification is kept",
        "Notifications, read or not, are removed this many days after they were sent; an overdue notice stays "
        "while its task is open. 0 = kept for ever.",
    ),
    "delivery_days": Definition(
        30,
        "int",
        0,
        3650,
        "Days a hook's delivery is kept",
        "Each intake hook's delivery log, with what was sent, keeps this many days. 0 = kept for ever.",
    ),
    "audit_days": Definition(
        0,
        "int",
        0,
        3650,
        "Days the audit trail keeps a change",
        "Changes older than this are removed from the audit trail, and one row says so. 0 = kept for ever.",
        admin_only="Only an admin of the workspace changes how long the audit trail keeps a change: it removes the "
        "company's record of who changed what.",
    ),
}

NOT_ALLOWED = (
    "You may not change this workspace's settings: only an admin of the workspace, or a role that may manage "
    "the company set-up, changes them."
)


def invalid(key, message):
    return TeamosError(message, code="invalid", fields={key: message})


def clean(key, value):
    """The value as it is stored, or TeamosError with the reason."""
    if key not in SETTINGS:
        raise invalid(key, f'There is no setting "{key}". The settings are: {", ".join(SETTINGS)}.')
    setting = SETTINGS[key]
    if setting.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise invalid(key, f"{setting.label}: type a whole number.")
        if not setting.low <= value <= setting.high:
            raise invalid(key, f"{setting.label}: type a number from {setting.low} to {setting.high}.")
        return value
    if not isinstance(value, str):
        raise invalid(key, f"{setting.label}: type a word.")
    value = " ".join(value.split())
    if not setting.low <= len(value) <= setting.high:
        raise invalid(key, f"{setting.label}: from {setting.low} to {setting.high} characters.")
    return value


def values_of(workspace):
    """{key: value} of every setting, its default where it has no usable row."""
    stored = dict(Setting.objects.filter(workspace=workspace, key__in=list(SETTINGS)).values_list("key", "value"))
    out = {}
    for key, setting in SETTINGS.items():
        out[key] = setting.default
        if key in stored:
            try:
                out[key] = clean(key, stored[key])
            except TeamosError:
                pass
    return out


def get(workspace, key):
    return values_of(workspace)[key]


def plural(word):
    """Band -> Bands, Class -> Classes, Category -> Categories."""
    low = word.lower()
    if low.endswith(("s", "x", "z", "ch", "sh")):
        return word + "es"
    if low.endswith("y") and len(low) > 1 and low[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + "s"


def terms(workspace, values=None):
    """The company's own word for a step of the ladder, for the pages: singular and plural."""
    term = (values or values_of(workspace))["level_term"]
    return {"level": term, "levels": plural(term)}


def listing(access, values=None):
    """What GET answers: every setting with its value, default, label, help and limits, and whether the reader may
    change it."""
    values = values or values_of(access.workspace)
    can_edit = access.can("can_edit_chart")
    return {
        "settings": [
            {
                "key": key,
                "value": values[key],
                "default": setting.default,
                "kind": setting.kind,
                "label": setting.label,
                "help": setting.help,
                "min": setting.low,
                "max": setting.high,
                "editable": can_edit and (setting.admin_only is None or access.is_admin),
                "admin_only": setting.admin_only,
            }
            for key, setting in SETTINGS.items()
        ],
        "can_edit": can_edit,
        "terms": terms(access.workspace, values),
    }


def in_words(value):
    return f'"{value}"' if isinstance(value, str) else str(value)


def change(access, body):
    """PATCH: {key: value, ...}. Saves those that differ, in one transaction with their audit row, and
    answers the listing with "changed", the keys it saved. Nothing is saved when any value is refused."""
    if not access.can("can_edit_chart"):
        raise TeamosError(NOT_ALLOWED, code="not_allowed", status=403)
    if not isinstance(body, dict):
        raise TeamosError("Send the settings to change as a JSON object: {key: value}.", code="invalid")
    wanted = {key: clean(key, value) for key, value in body.items()}
    workspace = access.workspace
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, hashtext(%s))", [CHANGE_LOCK, str(workspace.id)])
        before = values_of(workspace)
        changed = {key: value for key, value in wanted.items() if value != before[key]}
        for key in changed:
            if SETTINGS[key].admin_only and not access.is_admin:
                raise TeamosError(SETTINGS[key].admin_only, code="admin_only", status=403)
        for key, value in changed.items():
            Setting.objects.update_or_create(workspace=workspace, key=key, defaults={"value": value})
        if changed:
            access.record(
                "settings",
                "settings_changed",
                "setting",
                None,
                "Changed settings: "
                + "; ".join(
                    f"{SETTINGS[key].label}, {in_words(before[key])} → {in_words(value)}"
                    for key, value in changed.items()
                ),
                before={key: before[key] for key in changed},
                after=changed,
            )
        values = {**before, **changed}
    return {**listing(access, values), "changed": list(changed)}
