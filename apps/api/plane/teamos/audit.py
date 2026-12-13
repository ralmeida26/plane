# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The audit trail: one teamos_audit row per change made through TeamOS, with who made it, what it
was, and the values before and after. Ported from test-plane's org/audit.py.

Write the row inside the change's own transaction.atomic(), so it is saved only if the change is.

What the trail shows (trail()) also has Plane's own history of the Tasks project's work items, as test-plane's
audit log viewer had it (org/home.py): who made, moved, gave, archived or deleted a task, in Plane's screens or
ours, with the "tickets" area.
"""

import datetime
import json
import uuid
from zoneinfo import ZoneInfo

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Q

from .errors import TeamosError
from .models import Audit
from .models.activity import AuditArea
from .plane import IssueActivity
from .system import NAME

SYSTEM = NAME  # the name of an audit row TeamOS wrote by itself
SUMMARY_LIMIT = 1000
PAGE_SIZE, MAX_PAGE_SIZE = 100, 300
# Plane's history rows the trail shows, and how many it reads to search words in them.
PLANE_FIELDS = (
    "state",
    "assignees",
    "target_date",
    "start_date",
    "priority",
    "name",
    "description",
    "archived_at",
    "labels",
    "parent",
)
PLANE_SEARCHED = 2000


def actor_name(user):
    """The name the trail keeps for a Plane user, as Plane shows it."""
    return user.display_name or " ".join(x for x in (user.first_name, user.last_name) if x) or str(user.id)


def as_json(value):
    """The value as JSON can hold it: ids, dates and decimals become text."""
    return None if value is None else json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def snapshot(obj, *fields):
    """{field: value} of a model row, a foreign key as its id, for before and after."""
    out = {}
    for name in fields:
        field = obj._meta.get_field(name)
        out[name] = getattr(obj, field.attname)
    return as_json(out)


def record(workspace, actor, area, action, entity_type, entity_id, summary, before=None, after=None):
    """Write one audit row. actor is the Plane user who made the change, or None for TeamOS itself
    (the scheduler), which the trail names "System"."""
    if area not in AuditArea.values:
        raise ValueError(f"Unknown audit area {area!r}")
    return Audit.objects.create(
        workspace=workspace,
        actor_user=actor,
        actor_name=actor_name(actor) if actor else SYSTEM,
        area=area,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary[:SUMMARY_LIMIT],
        before=as_json(before),
        after=as_json(after),
    )


def bad_input(field, message):
    return TeamosError(message, code="invalid", fields={field: message})


def parse_date(query, field):
    text = (query.get(field) or "").strip()
    if not text:
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        raise bad_input(field, f"{field} must be a date (YYYY-MM-DD).") from None


def a_limit(query):
    try:
        limit = int(query.get("limit") or PAGE_SIZE)
    except ValueError:
        raise bad_input("limit", "limit must be a whole number.") from None
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise bad_input("limit", f"limit must be between 1 and {MAX_PAGE_SIZE}.")
    return limit


def window(rows, workspace, query, at="created_at"):
    """The rows within the request's from, to (dates in the workspace's time zone) and before."""
    zone = ZoneInfo(workspace.timezone or "UTC")
    start, end = parse_date(query, "from"), parse_date(query, "to")
    if start and end and end < start:
        raise bad_input("to", "to cannot be before from.")
    if start:
        rows = rows.filter(**{f"{at}__gte": datetime.datetime.combine(start, datetime.time.min, tzinfo=zone)})
    if end:
        next_day = end + datetime.timedelta(days=1)
        rows = rows.filter(**{f"{at}__lt": datetime.datetime.combine(next_day, datetime.time.min, tzinfo=zone)})
    if query.get("before"):
        try:
            before = datetime.datetime.fromisoformat(query["before"])
        except ValueError:
            raise bad_input("before", "before must be a time, as next_before gives it.") from None
        if before.tzinfo is None:
            raise bad_input("before", "before must name its time zone, as next_before does.")
        rows = rows.filter(**{f"{at}__lt": before})
    return rows


def an_entity(query):
    if not query.get("entity"):
        return None
    try:
        return uuid.UUID(query["entity"])
    except ValueError:
        raise bad_input("entity", "entity must be an id (a UUID).") from None


def own_rows(workspace, query):
    """Our audit rows the request's query asks for: area, entity, from, to, q (words in the summary or the
    actor's name) and before, newest first."""
    rows = Audit.objects.filter(workspace=workspace)
    area = query.get("area")
    if area:
        if area not in AuditArea.values:
            raise bad_input("area", f"area must be one of: {', '.join(AuditArea.values)}.")
        rows = rows.filter(area=area)
    entity = an_entity(query)
    if entity:
        rows = rows.filter(entity_id=entity)
    rows = window(rows, workspace, query)
    for word in (query.get("q") or "").split():
        rows = rows.filter(Q(summary__icontains=word) | Q(actor_name__icontains=word))
    return rows.order_by("-created_at")


def entries(workspace, query):
    """One page of our own rows, newest first, and the next_before of the page below (or None)."""
    limit = a_limit(query)
    page = list(own_rows(workspace, query)[: limit + 1])
    more = len(page) > limit
    page = page[:limit]
    return page, (stamp(page[-1].created_at) if more else None)


def plane_phrase(row):
    """One row of Plane's history as what someone did, or None for a row the trail does not show."""
    field, old, new = row.field, row.old_value, row.new_value
    if field == "assignees":
        return f"made {new or 'someone'} the owner" if row.new_identifier else f"removed {old or 'the owner'} as owner"
    if field == "state":
        return f"changed the state from {old} to {new}"
    if field == "target_date":
        return f"changed the deadline from {old or 'none'} to {new or 'none'}"
    if field == "start_date":
        return f"set the start date to {new or 'none'}"
    if field == "priority":
        return f"changed the priority from {old or 'none'} to {new or 'none'}"
    if field == "name":
        return "renamed the task"
    if field == "description":
        return "edited the description"
    if field == "archived_at":
        return "restored the task from the archive" if new == "restore" else "archived the task"
    if field in ("labels", "parent"):
        return f"changed the {field}"
    if field is None and row.verb == "created":
        return "created the task"
    if row.verb == "deleted" and field in (None, "issue"):
        return "deleted the task"
    return None


def plane_entries(workspace, query, limit):
    """Plane's history of the Tasks project's work items as trail entries (area "tickets"), newest first: at most
    limit, or, with words to find, those among the PLANE_SEARCHED newest that have them."""
    from . import tasks_project

    area = query.get("area")
    project = tasks_project.project_of(workspace) if area in (None, "", AuditArea.TICKETS) else None
    if project is None:
        return []
    rows = IssueActivity.objects.filter(project=project).filter(
        Q(field__in=PLANE_FIELDS) | Q(field__isnull=True, verb="created") | Q(verb="deleted", field="issue")
    )
    entity = an_entity(query)
    if entity:
        rows = rows.filter(issue_id=entity)
    rows = window(rows, workspace, query).select_related("actor", "issue").order_by("-created_at")
    words = [word.lower() for word in (query.get("q") or "").split()]
    out = []
    for row in rows[: PLANE_SEARCHED if words else limit * 2 + 1]:
        phrase = plane_phrase(row)
        if phrase is None:
            continue
        issue = row.issue
        key = f"{project.identifier}-{issue.sequence_id}" if issue else None
        who = actor_name(row.actor) if row.actor else "Plane"
        title = f" ({issue.name})" if issue else ""
        summary = f"{key or 'A work item'}{title}: {who} {phrase}"
        if words and not all(w in summary.lower() or w in who.lower() for w in words):
            continue
        out.append(
            {
                "id": row.id,
                "at": row.created_at,
                "actor": {"id": row.actor_id, "name": who},
                "area": AuditArea.TICKETS,
                "action": row.field or row.verb,
                "entity_type": "work_item",
                "entity_id": row.issue_id,
                "summary": summary,
                "before": None,
                "after": None,
                "source": "plane",
                "key": key,
            }
        )
        if len(out) > limit:
            break
    return out


def trail(workspace, query):
    """What the trail shows: one page of our rows and Plane's history of the Tasks project, newest first, and the
    next_before of the page below (or None)."""
    limit = a_limit(query)
    own = [{**as_dict(row), "source": "teamos", "key": None} for row in own_rows(workspace, query)[: limit + 1]]
    merged = sorted(own + plane_entries(workspace, query, limit), key=lambda e: e["at"], reverse=True)
    page = merged[:limit]
    return page, (stamp(page[-1]["at"]) if len(merged) > limit else None)


def stamp(moment):
    """A time as next_before gives it: UTC, ending in Z, so it needs no escaping in an address."""
    return moment.astimezone(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def as_dict(row):
    return {
        "id": row.id,
        "at": row.created_at,
        "actor": {"id": row.actor_user_id, "name": row.actor_name},
        "area": row.area,
        "action": row.action,
        "entity_type": row.entity_type,
        "entity_id": row.entity_id,
        "summary": row.summary,
        "before": row.before,
        "after": row.after,
    }
