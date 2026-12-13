# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Task types: the kinds of task a company has. Rebuilt from test-plane's org/tasks.py (its custom_task_type
table and the "Task types" tab of static/admin.html), and shaped for any company (ADR 0006).

A type has a name, what it is for, the department its tasks go to by default, a default priority, how many
working days a task of it should take (its turnaround), and the fields a task of it carries (the workspace's
own, as work item templates have them, company_fields.py). What follows a task of the type is its transitions:
when one is completed (or cancelled), a task of each matching transition's type is made, optionally only for
one answer of a choice field. Its schedules make a task of it every so many days, weeks, months or years.

Every member of the workspace reads the types (the Tasks page offers them); an admin of the workspace, or a
role that may manage the company set-up, adds, changes and retires them, each change in the audit trail (area
"settings"). Running the transitions and schedules comes with the task rules; the Plane label that shows a
type in Plane's own lists comes with the Tasks project.
"""

import datetime
import uuid

from django.db import transaction
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .company_fields import FIELD_TYPES, RELOAD, clean_fields, fields_of_workspace, save_field_uses, uses_dict
from .errors import TeamosError
from .models import (
    FieldOption,
    IntakeTemplateFirstType,
    Task,
    TaskSchedule,
    TaskType,
    TaskTypeField,
    TaskTypeTransition,
)
from .models.base import Priority
from .models.flow import WEEKDAYS, Frequency, TransitionTrigger
from .plane import Label
from .views import WorkspaceEndpoint

NAME_LIMIT, DESCRIPTION_LIMIT, TITLE_LIMIT = 120, 1000, 255
MAX_TRANSITIONS, MAX_SCHEDULES = 20, 20
GONE = "This task type no longer exists: it may have been retired. Reload the page."
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def invalid(field, message, status=400, code="invalid"):
    return TeamosError(message, code=code, status=status, fields={field: message} if field else None)


def can_edit(access):
    # An admin of the workspace has every permission of the chart.
    return access.can("can_edit_chart")


def require_edit(access, what="task types"):
    if not can_edit(access):
        raise TeamosError(
            f"You may not change {what}: only an admin of the workspace, or a role that may manage the company set-up, "
            "changes them.",
            code="not_allowed",
            status=403,
        )


def active_types(workspace):
    return TaskType.objects.filter(workspace=workspace, retired_at__isnull=True)


def department_name(access, department_id):
    row = access.rolemap.departments.get(department_id) if department_id else None
    return row["name"] if row else None


# ---- reading --------------------------------------------------------------------------------------
def transition_dict(t):
    when = None
    if t.when_option_id:
        when = f"{t.when_option.field.label}: {t.when_option.label}"
    return {
        "id": t.id,
        "to_type_id": t.to_type_id,
        "to_type": t.to_type.name,
        "trigger": t.trigger,
        "when_option_id": t.when_option_id,
        "when": when,
    }


def schedule_dict(access, s):
    return {
        "id": s.id,
        "department_id": s.department_id,
        "department": department_name(access, s.department_id),
        "title": s.title,
        "frequency": s.frequency,
        "interval": s.interval,
        "weekdays": s.weekdays,
        "month_day": s.month_day,
        "starts_on": s.starts_on,
        "ends_on": s.ends_on,
        "paused": s.paused_at is not None,
    }


def as_dict(access, task_type, counts=None):
    uses = TaskTypeField.objects.filter(task_type=task_type).select_related("field").order_by("position")
    transitions = (
        TaskTypeTransition.objects.filter(from_type=task_type)
        .select_related("to_type", "when_option__field")
        .order_by("position")
    )
    return {
        "id": task_type.id,
        "name": task_type.name,
        "description": task_type.description,
        "default_department_id": task_type.default_department_id,
        "default_department": department_name(access, task_type.default_department_id),
        "default_priority": task_type.default_priority,
        "turnaround_days": task_type.turnaround_days,
        "fields": uses_dict(uses),
        "transitions": [transition_dict(t) for t in transitions],
        "schedules": [schedule_dict(access, s) for s in task_type.schedules.order_by("created_at")],
        "task_count": counts.get(task_type.id, 0)
        if counts is not None
        else Task.objects.filter(type=task_type).count(),
        "updated_at": task_type.updated_at,
    }


def listing(access):
    types = list(active_types(access.workspace).order_by(Lower("name")))
    counts = {}
    for type_id in Task.objects.filter(type__in=types).values_list("type_id", flat=True):
        counts[type_id] = counts.get(type_id, 0) + 1
    departments = sorted(access.rolemap.departments.values(), key=lambda d: d["name"].lower())
    return {
        "can_edit": can_edit(access),
        "types": [as_dict(access, t, counts) for t in types],
        "options": {
            "departments": [{"id": d["id"], "name": d["name"]} for d in departments],
            "fields": fields_of_workspace(access.workspace),
            "priorities": list(Priority.values),
            "field_types": FIELD_TYPES,
            "triggers": list(TransitionTrigger.values),
            "frequencies": list(Frequency.values),
        },
    }


def type_of(access, type_id):
    task_type = active_types(access.workspace).filter(id=type_id).first()
    if task_type is None:
        raise TeamosError(GONE, code="not_found", status=404)
    return task_type


# ---- checking -------------------------------------------------------------------------------------
def text(body, key, what, limit, required=False):
    value = body.get(key)
    if value is None or (isinstance(value, str) and not value.strip()):  # empty
        if required:
            raise invalid(key, f"{what}: type it.")
        return None
    if not isinstance(value, str):
        raise invalid(key, f"{what} must be text.")
    value = value.strip() if key == "description" else " ".join(value.split())
    if len(value) > limit:
        raise invalid(key, f"{what} is longer than {limit} characters.")
    return value


def a_date(value, what, key):
    if value in (None, ""):
        return None
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise invalid(key, f"{what}: give a date as YYYY-MM-DD.") from None


def whole(value, what, key, low, high, empty=True):
    if value in (None, "") and empty:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise invalid(key, f"{what}: a whole number from {low} to {high}.")
    return value


def clean_transitions(access, raw, fields, current):
    """[(to_type, trigger, when_option)] from [{to_type_id, trigger, when_option_id}]."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_TRANSITIONS:
        raise invalid("transitions", f"transitions must be a list of at most {MAX_TRANSITIONS}.")
    types = {str(t.id): t for t in active_types(access.workspace)}
    choice_fields = {str(f.id) for f, _, _, kind, _, _ in fields if f is not None and kind == "choice"}
    out, seen = [], set()
    for n, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise invalid("transitions", f"What follows {n} must be an object.")
        to_id = str(item.get("to_type_id") or "")
        self_type = current is not None and to_id == str(current.id)
        to_type = current if self_type else types.get(to_id)
        if to_type is None:
            raise invalid("transitions", f"A task type chosen to follow no longer exists: {RELOAD}.")
        trigger = item.get("trigger") or TransitionTrigger.COMPLETED
        if trigger not in TransitionTrigger.values:
            raise invalid("transitions", "A task follows when one is completed or cancelled.")
        option = None
        if item.get("when_option_id"):
            option = FieldOption.objects.filter(id=item["when_option_id"], retired_at__isnull=True).first()
            if option is None or str(option.field_id) not in choice_fields:
                raise invalid("transitions", "The answer chosen is not an option of one of this type's choice fields.")
        if self_type and option is None:
            raise invalid("transitions", "A task type can lead to itself only for a chosen answer.")
        key = (str(to_type.id), trigger, str(option.id) if option else None)
        if key in seen:
            raise invalid("transitions", f'"{to_type.name}" follows twice on the same trigger and answer.')
        seen.add(key)
        if not self_type and to_type.default_department_id is None:
            raise invalid(
                "transitions",
                f'"{to_type.name}" has no default department, so it cannot follow another type: give it one first.',
            )
        out.append((to_type, trigger, option))
    return out


def clean_schedules(access, raw, department_id):
    """[(id or None, values)] from the request's schedules."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list) or len(raw) > MAX_SCHEDULES:
        raise invalid("schedules", f"schedules must be a list of at most {MAX_SCHEDULES}.")
    out = []
    for n, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise invalid("schedules", f"Schedule {n} must be an object.")
        what = f"Schedule {n}"
        frequency = item.get("frequency")
        if frequency not in Frequency.values:
            raise invalid("schedules", f"{what}: repeat daily, weekly, monthly or yearly.")
        values = {
            "frequency": frequency,
            "interval": whole(
                item.get("interval", 1), f"{what}, how often it repeats", "schedules", 1, 365, empty=False
            ),
            "title": text(item, "title", f"{what}, its title", TITLE_LIMIT),
            "starts_on": a_date(item.get("starts_on"), f"{what} starts", "schedules") or timezone.localdate(),
            "ends_on": a_date(item.get("ends_on"), f"{what} ends", "schedules"),
            "weekdays": None,
            "month_day": None,
        }
        if values["ends_on"] and values["ends_on"] < values["starts_on"]:
            raise invalid("schedules", f"{what} cannot end before it starts.")
        if frequency == Frequency.WEEKLY:
            days = item.get("weekdays")
            if not isinstance(days, list) or not days or any(d not in WEEKDAYS for d in days):
                raise invalid("schedules", f"{what}: choose the weekdays, 0 (Monday) to 6 (Sunday).")
            values["weekdays"] = sorted(set(days))
        if frequency == Frequency.MONTHLY:
            day = item.get("month_day")
            if isinstance(day, bool) or not isinstance(day, int) or not (1 <= day <= 31 or day == -1):
                raise invalid("schedules", f"{what}: choose the day of the month, 1 to 31, or -1 for the last day.")
            values["month_day"] = day
        dept = item.get("department_id") or None
        if dept is not None and department_name(access, uuid_of(dept)) is None:
            raise invalid("schedules", f"{what}: the department chosen is no longer in the org chart: {RELOAD}.")
        values["department_id"] = uuid_of(dept) if dept else None
        if values["department_id"] is None and department_id is None:
            raise invalid(
                "schedules", f"{what} needs a department: choose one, or give the task type a default department."
            )
        values["paused_at"] = timezone.now() if item.get("paused") is True else None
        out.append((item.get("id") or None, values))
    return out


def uuid_of(value):
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def clean(access, body, current=None):
    if not isinstance(body, dict):
        raise invalid(None, "Send the task type as a JSON object.")
    if current is not None:
        was = as_dict(access, current)
        was["fields"] = [{"field_id": str(f["field_id"]), "required": f["required"]} for f in was["fields"]]
        was["transitions"] = [
            {"to_type_id": str(t["to_type_id"]), "trigger": t["trigger"], "when_option_id": t["when_option_id"]}
            for t in was["transitions"]
        ]
        was["schedules"] = [
            {**s, "starts_on": s["starts_on"].isoformat(), "ends_on": s["ends_on"] and s["ends_on"].isoformat()}
            for s in was["schedules"]
        ]
        body = {**was, **body}
    name = text(body, "name", "The task type's name", NAME_LIMIT, required=True)
    taken = active_types(access.workspace).filter(name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        raise invalid("name", f'There is already a task type called "{name}".', status=409, code="taken")
    department_id = body.get("default_department_id") or None
    if department_id is not None:
        department_id = uuid_of(department_id)
        if department_name(access, department_id) is None:
            raise invalid("default_department_id", f"The department chosen is no longer in the org chart: {RELOAD}.")
    priority = body.get("default_priority") or Priority.MEDIUM
    if priority not in Priority.values:
        raise invalid("default_priority", "The priority must be one of: urgent, high, medium, low, none.")
    fields = clean_fields(access.workspace, body.get("fields"), what="task type")
    values = {
        "name": name,
        "description": text(body, "description", "What it is for", DESCRIPTION_LIMIT),
        "default_department_id": department_id,
        "default_priority": priority,
        "turnaround_days": whole(
            body.get("turnaround_days"), "The turnaround, in working days", "turnaround_days", 0, 365
        ),
        "fields": fields,
        "transitions": clean_transitions(access, body.get("transitions"), fields, current),
        "schedules": clean_schedules(access, body.get("schedules"), department_id),
    }
    if department_id is None and current is not None:
        before = TaskTypeTransition.objects.filter(to_type=current, from_type__retired_at__isnull=True).exclude(
            from_type=current
        )
        if before.exists():
            name_before = before.select_related("from_type").first().from_type.name
            raise invalid(
                "default_department_id",
                f'"{name_before}" leads to this type, so it needs a default department: its tasks are made for it.',
            )
        first = IntakeTemplateFirstType.objects.filter(task_type=current, template__retired_at__isnull=True)
        if first.exists():
            raise invalid(
                "default_department_id",
                f'The intake template "{first.select_related("template").first().template.name}" starts with this '
                "type, so it needs a default department.",
            )
    return values


# ---- writing --------------------------------------------------------------------------------------
def rename_label(task_type, name):
    """A type's Plane label is renamed with it, unless its project has another label of that name."""
    label = task_type.label
    if label is None or label.name == name:
        return
    if Label.objects.filter(project_id=label.project_id, name__iexact=name).exclude(id=label.id).exists():
        task_type.label = None
        return
    label.name = name
    label.save(update_fields=["name", "updated_at"])


def save(access, task_type, values):
    if task_type.pk is not None:
        rename_label(task_type, values["name"])
    for key in ("name", "description", "default_department_id", "default_priority", "turnaround_days"):
        setattr(task_type, key, values[key])
    task_type.save()
    save_field_uses(
        access.workspace,
        values["fields"],
        TaskTypeField.objects.filter(task_type=task_type),
        lambda field, required, position: TaskTypeField.objects.create(
            task_type=task_type, field=field, required=required, position=position
        ),
    )
    TaskTypeTransition.objects.filter(from_type=task_type).delete()
    for position, (to_type, trigger, option) in enumerate(values["transitions"]):
        TaskTypeTransition.objects.create(
            workspace=access.workspace,
            from_type=task_type,
            to_type=task_type if to_type.id == task_type.id else to_type,
            trigger=trigger,
            when_option=option,
            position=position,
        )
    kept = []
    for schedule_id, fields in values["schedules"]:
        schedule = task_type.schedules.filter(id=uuid_of(schedule_id)).first() if schedule_id else None
        if schedule is None:
            schedule = TaskSchedule(workspace=access.workspace, task_type=task_type)
        if fields["paused_at"] and schedule.paused_at:
            fields["paused_at"] = schedule.paused_at
        for key, value in fields.items():
            setattr(schedule, key, value)
        schedule.save()
        kept.append(schedule.id)
    task_type.schedules.exclude(id__in=kept).delete()


def trail(access, task_type):
    """The type as the audit trail keeps it."""
    out = as_dict(access, task_type)
    return {
        "name": out["name"],
        "default_department": out["default_department"],
        "default_priority": out["default_priority"],
        "turnaround_days": out["turnaround_days"],
        "fields": [{"label": f["label"], "type": f["type"], "required": f["required"]} for f in out["fields"]],
        "followed_by": [t["to_type"] + (f" ({t['when']})" if t["when"] else "") for t in out["transitions"]],
        "schedules": len(out["schedules"]),
    }


WORDS = {
    "name": "name",
    "default_department": "default department",
    "default_priority": "default priority",
    "turnaround_days": "turnaround",
    "fields": "fields",
    "followed_by": "what follows",
    "schedules": "schedules",
}


def add(access, body):
    require_edit(access)
    values = clean(access, body)
    with transaction.atomic():
        task_type = TaskType(workspace=access.workspace)
        save(access, task_type, values)
        access.record(
            "settings",
            "task_type_added",
            "task_type",
            task_type.id,
            f'Added the task type "{task_type.name}"',
            after=trail(access, task_type),
        )
    return as_dict(access, task_type)


def change(access, type_id, body):
    require_edit(access)
    with transaction.atomic():
        task_type = type_of(access, type_id)
        task_type = TaskType.objects.select_for_update().get(id=task_type.id)
        before = trail(access, task_type)
        values = clean(access, body, task_type)
        name = task_type.name
        save(access, task_type, values)
        after = trail(access, task_type)
        changed = [WORDS[k] for k in WORDS if before[k] != after[k]]
        if changed:
            access.record(
                "settings",
                "task_type_changed",
                "task_type",
                task_type.id,
                f'Changed the task type "{name}": {", ".join(changed)}',
                before=before,
                after=after,
            )
    return as_dict(access, task_type)


def retire(access, type_id):
    require_edit(access)
    with transaction.atomic():
        task_type = type_of(access, type_id)
        first = IntakeTemplateFirstType.objects.filter(task_type=task_type, template__retired_at__isnull=True)
        if first.exists():
            name = first.select_related("template").first().template.name
            raise TeamosError(
                f'The intake template "{name}" starts with this type: change the template first.',
                code="in_use",
                status=409,
            )
        before = trail(access, task_type)
        TaskTypeTransition.objects.filter(to_type=task_type).exclude(from_type=task_type).delete()
        task_type.retired_at = timezone.now()
        task_type.save(update_fields=["retired_at", "updated_at"])
        access.record(
            "settings",
            "task_type_retired",
            "task_type",
            task_type.id,
            f'Retired the task type "{task_type.name}"',
            before=before,
        )
    return {
        "retired": True,
        "message": f'Retired "{task_type.name}". Its tasks keep it; new tasks can no longer be of this type.',
    }


class TaskTypeList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/task-types/."""

    def get(self, request, slug):
        return Response(listing(self.access), status=status.HTTP_200_OK)

    def post(self, request, slug):
        return Response(add(self.access, request.data), status=status.HTTP_201_CREATED)


class TaskTypeDetail(WorkspaceEndpoint):
    """PATCH, DELETE /api/teamos/workspaces/<slug>/task-types/<id>/ (DELETE retires it)."""

    def patch(self, request, slug, type_id):
        return Response(change(self.access, type_id, request.data), status=status.HTTP_200_OK)

    def delete(self, request, slug, type_id):
        return Response(retire(self.access, type_id), status=status.HTTP_200_OK)
