# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The audit trail: one teamos_audit row per change made through TeamOS, with who made it, what it
was, and the values before and after. Ported from test-plane's org/audit.py.

Write the row inside the change's own transaction.atomic(), so it is saved only if the change is.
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
from .system import NAME

SYSTEM = NAME  # the name of an audit row TeamOS wrote by itself
SUMMARY_LIMIT = 1000
PAGE_SIZE, MAX_PAGE_SIZE = 100, 300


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


def entries(workspace, query):
    """One page of the trail, newest first, filtered by the request's query: area, entity, from and
    to (dates in the workspace's time zone), q (words in the summary or the actor's name), before
    (the next_before of the page above) and limit. Returns (rows, next_before)."""
    rows = Audit.objects.filter(workspace=workspace)
    area = query.get("area")
    if area:
        if area not in AuditArea.values:
            raise bad_input("area", f"area must be one of: {', '.join(AuditArea.values)}.")
        rows = rows.filter(area=area)
    if query.get("entity"):
        try:
            rows = rows.filter(entity_id=uuid.UUID(query["entity"]))
        except ValueError:
            raise bad_input("entity", "entity must be an id (a UUID).") from None
    zone = ZoneInfo(workspace.timezone or "UTC")
    start, end = parse_date(query, "from"), parse_date(query, "to")
    if start and end and end < start:
        raise bad_input("to", "to cannot be before from.")
    if start:
        rows = rows.filter(created_at__gte=datetime.datetime.combine(start, datetime.time.min, tzinfo=zone))
    if end:
        next_day = end + datetime.timedelta(days=1)
        rows = rows.filter(created_at__lt=datetime.datetime.combine(next_day, datetime.time.min, tzinfo=zone))
    for word in (query.get("q") or "").split():
        rows = rows.filter(Q(summary__icontains=word) | Q(actor_name__icontains=word))
    if query.get("before"):
        try:
            before = datetime.datetime.fromisoformat(query["before"])
        except ValueError:
            raise bad_input("before", "before must be a time, as next_before gives it.") from None
        if before.tzinfo is None:
            raise bad_input("before", "before must name its time zone, as next_before does.")
        rows = rows.filter(created_at__lt=before)
    try:
        limit = int(query.get("limit") or PAGE_SIZE)
    except ValueError:
        raise bad_input("limit", "limit must be a whole number.") from None
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise bad_input("limit", f"limit must be between 1 and {MAX_PAGE_SIZE}.")
    page = list(rows.order_by("-created_at")[: limit + 1])
    more = len(page) > limit
    page = page[:limit]
    return page, (stamp(page[-1].created_at) if more else None)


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
