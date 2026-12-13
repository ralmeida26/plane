# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What a dashboard's widgets show, counted from Plane's own tables when they are shown, for the person looking.

test-plane's Dashboard page (static/dashboard.html) fetched every work item of the viewer's projects through
Plane's API, in the browser, and counted them there: what it counted was what Plane let that person read. Here the
counting is a query on Plane's tables, with no copy of them, and the same rule as Plane's own work item list
(IssueViewSet.list): visible_work_items() is what the viewer could open in Plane. A dashboard shared with the
workspace therefore shows each person their own figures, and a widget that names a project the viewer is not in
counts nothing there, and says so, without naming it.

A widget's kind (KINDS) says which settings it takes (its options, each a list of choices the editor offers),
checks them (Kind.clean) and counts (data). Every kind that counts work items takes the same filters
(clean_filters, filtered). The kinds are those test-plane's two pages drew, chosen from what they computed: the
Number (its tiles), the Bar chart (shares by state and priority, workload by assignee), the Line chart (created and
completed, completed by project, per day, week or month), the Table (by project), the Work item list (the work
items behind a tile) and the Leaderboard (who has the most, or the fewest).

A figure is a measure of the work items (MEASURES): how many there are, how many were completed, and the time they
spent in progress, read from Plane's own record of state changes. So a KPI, test-plane's Survey KPI among them, is
an ordinary dashboard of these widgets pointed at a project, with no widget, page or table of its own: the Number
compares its measure with the period before, the Leaderboard ranks people by it, the Table puts the measures in
columns and the Line chart draws them over time. A widget's title, and the label of each figure it shows (Kind.
figures: a table's columns, a chart's lines), are what its readers read, in the company's own words.
Another module may add its own kinds with register().
"""

from collections import defaultdict

import datetime
import uuid
from dataclasses import dataclass, field
from typing import Callable
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from django.db.models import Case, Count, F, IntegerField, Min, Q, Value, When
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek
from django.utils import timezone

from .errors import TeamosError
from .permissions import workspace_today
from .field_values import person_name
from .plane import ROLE, Issue, IssueActivity, IssueAssignee, Project, ProjectMember, State, User

GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled")
OPEN_GROUPS = ("backlog", "unstarted", "started")
PRIORITIES = ("urgent", "high", "medium", "low", "none")
GROUP_WORDS = {"backlog": "Backlog", "unstarted": "Todo", "started": "In progress", "completed": "Done"}
GROUP_WORDS["cancelled"] = "Cancelled"
PRIORITY_WORDS = {"urgent": "Urgent", "high": "High", "medium": "Medium", "low": "Low", "none": "None"}
# id: (label, days, months), counted back from now on when a work item was created, as test-plane's periods.
PERIODS = {
    "all": ("All time", None, None),
    "7d": ("Last 7 days", 7, None),
    "30d": ("Last 30 days", 30, None),
    "90d": ("Last 90 days", 90, None),
    "6m": ("Last 6 months", None, 6),
    "12m": ("Last 12 months", None, 12),
}
ASSIGNEES = {"anyone": "Anyone", "me": "Assigned to the person looking", "nobody": "Nobody"}
MAX_PROJECTS = 50
NO_PROJECTS = "You are not a member of any project in this workspace, so there are no work items to count."


def invalid(field, message):
    return TeamosError(message, code="invalid", status=400, fields={field: message})


# ---- what the viewer may see ------------------------------------------------------------------------
def memberships(user, workspace):
    """The user's active project memberships in the workspace, of projects that are not archived."""
    return ProjectMember.objects.filter(
        workspace=workspace, member=user, is_active=True, project__archived_at__isnull=True
    )


def visible_projects(user, workspace):
    """The projects whose work items the user may read, by name: those they are an active member of."""
    return Project.objects.filter(id__in=memberships(user, workspace).values("project_id")).order_by("name")


def visible_work_items(user, workspace):
    """The work items the user could open in Plane, by Plane's own list rule (IssueViewSet.list): those of the
    projects they are an active member of, as Plane lists them (Issue.issue_objects: not archived, not drafts,
    not in triage); in a project where they are a guest and guests do not see everything
    (guest_view_all_features off), only those they created."""
    member = memberships(user, workspace)
    limited = member.filter(role=ROLE.GUEST.value, project__guest_view_all_features=False)
    full = member.exclude(id__in=limited.values("id"))
    return Issue.issue_objects.filter(workspace=workspace, project__deleted_at__isnull=True).filter(
        Q(project_id__in=full.values("project_id")) | Q(project_id__in=limited.values("project_id"), created_by=user)
    )


# ---- the filters every counting kind takes ----------------------------------------------------------
def a_list(config, key, allowed, what):
    value = config.get(key) or []
    if not isinstance(value, list) or any(item not in allowed for item in value):
        raise invalid(key, f"{what}: choose from {', '.join(allowed)}.")
    return [item for item in allowed if item in value]


def clean_filters(workspace, config, strict=True):
    """The filters of a widget that counts work items, checked: projects (none: all of the viewer's), state
    groups and priorities (none: all), period, assignee and overdue. Saving one is strict; showing one
    (strict=False) keeps a project deleted since, which then counts as one the viewer is not in."""
    projects = config.get("projects") or []
    if not isinstance(projects, list) or len(projects) > MAX_PROJECTS:
        raise invalid("projects", f"Projects: a list of up to {MAX_PROJECTS} project ids.")
    try:
        ids = list(dict.fromkeys(str(uuid.UUID(str(item))) for item in projects))
    except ValueError:
        raise invalid("projects", "Projects: a list of project ids.") from None
    known = {str(i) for i in Project.objects.filter(workspace=workspace, id__in=ids).values_list("id", flat=True)}
    if strict and len(known) < len(ids):
        raise invalid("projects", "One of the projects is not in this workspace any more: choose them again.")
    period = config.get("period") or "all"
    if period not in PERIODS:
        raise invalid("period", f"Period: choose one of {', '.join(PERIODS)}.")
    assignee = config.get("assignee") or "anyone"
    if assignee not in ASSIGNEES:
        raise invalid("assignee", f"Assignee: choose one of {', '.join(ASSIGNEES)}.")
    overdue = config.get("overdue", False)
    if not isinstance(overdue, bool):
        raise invalid("overdue", "Overdue only must be true or false.")
    return {
        "projects": ids,
        "state_groups": a_list(config, "state_groups", GROUPS, "State groups"),
        "priorities": a_list(config, "priorities", PRIORITIES, "Priorities"),
        "period": period,
        "assignee": assignee,
        "overdue": overdue,
    }


def period_start(period, now=None):
    _, days, months = PERIODS[period]
    now = now or timezone.now()
    if days:
        return now - datetime.timedelta(days=days)
    if months:
        return now - relativedelta(months=months)
    return None


def filtered(access, config):
    """(the work items the widget counts for this viewer, how many of its projects the viewer is not in)."""
    items = visible_work_items(access.user, access.workspace)
    hidden = 0
    if config["projects"]:
        mine = {str(i) for i in visible_projects(access.user, access.workspace).values_list("id", flat=True)}
        hidden = sum(1 for project in config["projects"] if project not in mine)
        items = items.filter(project_id__in=config["projects"])
    if config["state_groups"]:
        items = items.filter(state__group__in=config["state_groups"])
    if config["priorities"]:
        items = items.filter(priority__in=config["priorities"])
    start = period_start(config["period"])
    if start:
        items = items.filter(created_at__gte=start)
    assigned = IssueAssignee.objects.filter(workspace=access.workspace, deleted_at__isnull=True)
    if config["assignee"] == "me":
        items = items.filter(id__in=assigned.filter(assignee=access.user).values("issue_id"))
    elif config["assignee"] == "nobody":
        items = items.exclude(id__in=assigned.values("issue_id"))
    if config["overdue"]:
        items = items.filter(target_date__lt=workspace_today(access.workspace), state__group__in=OPEN_GROUPS)
    return items, hidden


def scoped(access, config):
    """(the work items, and what the answer says besides its figures: how many of its projects the viewer is not
    in, and a note when the viewer is in no project at all)."""
    items, hidden = filtered(access, config)
    no_projects = not memberships(access.user, access.workspace).exists()
    return items, {"hidden_projects": hidden, "note": NO_PROJECTS if no_projects else None}


def projects_in_scope(access, config):
    """The viewer's projects the widget counts: those it names that are theirs, or all of theirs."""
    projects = visible_projects(access.user, access.workspace)
    return projects.filter(id__in=config["projects"]) if config["projects"] else projects


def assignments(items):
    """The live assignee rows of these work items."""
    return IssueAssignee.objects.filter(issue_id__in=items.values("id"), deleted_at__isnull=True)


def unassigned(items):
    return items.exclude(id__in=IssueAssignee.objects.filter(deleted_at__isnull=True).values("issue_id"))


def names_of(user_ids):
    return {user.id: person_name(user) for user in User.objects.filter(id__in=user_ids)}


def by_group(rows, key, group="state__group"):
    """{key: {state group: n}} from rows of (key, group, n)."""
    out = {}
    for row in rows:
        if row[group] in GROUPS:
            out.setdefault(row[key], dict.fromkeys(GROUPS, 0))[row[group]] = row["n"]
    return out


def group_counts(items):
    """{state group: how many of these work items are in it}, every group named."""
    out = dict.fromkeys(GROUPS, 0)
    for group, n in items.values_list("state__group").annotate(n=Count("id")).order_by():
        if group in out:
            out[group] = n
    return out


def assignee_groups(items):
    """{assignee: {state group: n}} of these work items."""
    rows = (
        assignments(items)
        .values("assignee_id", "issue__state__group")
        .annotate(n=Count("issue_id", distinct=True))
        .order_by()
    )
    return by_group(rows, "assignee_id", "issue__state__group")


def ranked(rows, limit):
    """Rows by their total, most first, then by label; (the first `limit`, how many more there are)."""
    rows = sorted(rows, key=lambda row: (-row["total"], row["label"].lower()))
    return rows[:limit], max(0, len(rows) - limit)


# ---- the options a kind takes, offered as choices -----------------------------------------------------
@dataclass(frozen=True)
class Option:
    key: str
    label: str
    choices: tuple  # ((id, words), ...)
    default: object
    hint: str = ""

    def clean(self, config):
        value = config.get(self.key)
        if value is None:
            return self.default
        ids = [choice for choice, _ in self.choices]
        if isinstance(value, bool) != isinstance(self.default, bool) or value not in ids:
            raise invalid(self.key, f"{self.label}: choose one of {', '.join(str(i).lower() for i in ids)}.")
        return value

    def as_dict(self):
        return {
            "key": self.key,
            "label": self.label,
            "hint": self.hint,
            "default": self.default,
            "choices": [{"id": choice, "label": words} for choice, words in self.choices],
        }


def yes_no(key, label, hint=""):
    return Option(key, label, ((False, "No"), (True, "Yes")), False, hint)


@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    description: str
    width: int
    height: int
    data: Callable
    options: tuple = field(default=())
    filters: bool = True  # whether it counts work items, with the filters every such kind takes
    figures: tuple = field(default=())  # Figure: what it shows, each with a label its readers may rename

    def clean(self, workspace, config, strict=True):
        out = clean_filters(workspace, config, strict) if self.filters else {}
        for option in self.options:
            out[option.key] = option.clean(config)
        if out.get("compare") and out.get("period") == "all":
            raise invalid("compare", "Compare with the period before: choose a period; All time has none before it.")
        if self.figures:
            out["labels"] = clean_labels(config, self.figures)
        return out


@dataclass(frozen=True)
class Figure:
    """A figure a widget shows (a table's column, a chart's line), its label, and when it is shown: only while
    the option `when` names (key, value) has that value."""

    id: str
    label: str
    when: tuple = ()

    def as_dict(self):
        return {
            "id": self.id,
            "label": self.label,
            "when": {"key": self.when[0], "value": self.when[1]} if self.when else None,
        }


MAX_LABEL = 40


def clean_labels(config, figures):
    """{figure id: its readers' name for it}: the labels given, each trimmed; an empty one keeps the usual name."""
    labels = config.get("labels") or {}
    if not isinstance(labels, dict):
        raise invalid("labels", "Labels: a JSON object, a label for each figure by its id.")
    ids = [f.id for f in figures]
    out = {}
    for key, text in labels.items():
        if key not in ids:
            raise invalid("labels", f'Labels: there is no figure "{key}". The figures are: {", ".join(ids)}.')
        if not isinstance(text, str) or len(text.strip()) > MAX_LABEL:
            raise invalid("labels", f"Labels: each is a text of up to {MAX_LABEL} characters.")
        if text.strip():
            out[key] = text.strip()
    return out


def labelled(config, figure_id, usual):
    return config.get("labels", {}).get(figure_id) or usual


# ---- Measures: what a figure is --------------------------------------------------------------------------
# items         how many work items, created in the period (what every counting widget counted before).
# completed     how many were completed in the period.
# average_time  of the work items completed in the period, the mean time each spent in progress.
# total_time    the time its work items spent in progress during the period, a stretch still open up to now.
# In progress is a state of the started group. Its stretches come from Plane's own record of state changes
# (IssueActivity, field "state"), so the work items of any project have them: a survey job goes in progress when a
# surveyor clocks in and out of it on Submit or Release (surveys.py). Times are whole minutes.
MEASURES = {
    "items": "Work items",
    "completed": "Completed",
    "average_time": "Average time in progress",
    "total_time": "Total time in progress",
}
TIMES = ("average_time", "total_time")
MEASURE = Option(
    "measure",
    "Measure",
    tuple(MEASURES.items()),
    "items",
    "Work items: created in the period. Completed, and the average time in progress of those completed: completed "
    "in it. Total time in progress: spent in it.",
)
COMPARE = yes_no("compare", "Compare with the period before", "The same length of time just before the period.")


def whole(minutes):
    return None if minutes is None else int(round(minutes))


def window(period, now):
    """(start, end) of the period: start None for all time."""
    return period_start(period, now), now


def window_before(period, now):
    """(start, end) of the same length of time just before the period, or None for all time."""
    start = period_start(period, now)
    return None if start is None else (period_start(period, start), start)


def within(items, at, start, end):
    items = items.filter(**{f"{at}__lt": end})
    return items.filter(**{f"{at}__gte": start}) if start else items


def completed_within(items, start, end):
    return within(items.filter(state__group="completed", completed_at__isnull=False), "completed_at", start, end)


def stretches(items, now):
    """{work item id: [(start, end)]}: the stretches these work items spent in a state of the started group, from
    their creation and Plane's record of their state changes; one still open ends now."""
    changes = defaultdict(list)
    rows = IssueActivity.objects.filter(issue_id__in=items.values("id"), field="state", deleted_at__isnull=True)
    for issue_id, old, new, at in rows.order_by("created_at").values_list(
        "issue_id", "old_identifier", "new_identifier", "created_at"
    ):
        changes[issue_id].append((old, new, at))
    first = list(items.values_list("id", "created_at", "state_id"))
    states = {old for found in changes.values() for old, _, _ in found[:1]} | {row[2] for row in first}
    states |= {new for found in changes.values() for _, new, _ in found}
    started = set(
        State.all_state_objects.filter(id__in=[s for s in states if s], group="started").values_list("id", flat=True)
    )
    out = {}
    for issue_id, created, current in first:
        found = changes.get(issue_id, [])
        state, since, spans = (found[0][0] if found else current), created, []
        for _old, new, at in found:
            if state in started:
                spans.append((since, at))
            state, since = new, at
        if state in started:
            spans.append((since, now))
        if spans:
            out[issue_id] = spans
    return out


def minutes_in(spans, start=None, end=None):
    """The minutes of these stretches between start and end (either None: no bound)."""
    total = 0.0
    for begun, ended in spans:
        begun, ended = max(begun, start) if start else begun, min(ended, end) if end else ended
        total += max(0.0, (ended - begun).total_seconds())
    return total / 60


def per_item(items, measure, start, end):
    """{work item id: its value}: 1 for each counted work item, minutes for a time; only those the measure counts."""
    if measure == "items":
        return dict.fromkeys(within(items, "created_at", start, end).values_list("id", flat=True), 1)
    if measure == "completed":
        return dict.fromkeys(completed_within(items, start, end).values_list("id", flat=True), 1)
    if measure == "average_time":
        spans = stretches(completed_within(items, start, end), end)
        return {key: minutes_in(found) for key, found in spans.items() if minutes_in(found) > 0}
    if start:
        moved = IssueActivity.objects.filter(field="state", created_at__gte=start).values("issue_id")
        items = items.filter(Q(state__group="started") | Q(id__in=moved))
    spans = stretches(items, end)
    times = {key: minutes_in(found, start, end) for key, found in spans.items()}
    return {key: value for key, value in times.items() if value > 0}


def combined(values, measure):
    """The measure of a set of work items, from their values: a count, a total, or a mean (None without any)."""
    values = list(values)
    if measure == "average_time":
        return whole(sum(values) / len(values)) if values else None
    return whole(sum(values)) if measure == "total_time" else len(values)


def measured(items, measure, start, end):
    if measure == "items":
        return within(items, "created_at", start, end).count()
    if measure == "completed":
        return completed_within(items, start, end).count()
    return combined(per_item(items, measure, start, end).values(), measure)


def by_assignee(items, values):
    """{assignee: [the values of their work items]}, from per_item's values."""
    out = defaultdict(list)
    for issue_id, assignee_id in assignments(items).values_list("issue_id", "assignee_id"):
        if issue_id in values:
            out[assignee_id].append(values[issue_id])
    return out


# ---- Number -------------------------------------------------------------------------------------------
def count_data(access, config):
    """The measure over the period; with compare, also over the same length of time just before it."""
    items, extra = scoped(access, {**config, "period": "all"})
    now, measure = timezone.now(), config["measure"]
    out = {"measure": measure, "value": measured(items, measure, *window(config["period"], now)), "before": None}
    earlier = window_before(config["period"], now) if config["compare"] else None
    if earlier:
        out["before"] = measured(items, measure, *earlier)
    return {**out, "compared": earlier is not None, **extra}


# ---- Bar chart: work items counted by state, priority, assignee or project -----------------------------
BAR_BY = Option(
    "by",
    "Count by",
    (("state_group", "State"), ("priority", "Priority"), ("assignee", "Assignee"), ("project", "Project")),
    "state_group",
)
BAR_STACK = yes_no("stack", "Split each bar by state", "For bars by assignee or project.")
BAR_LIMIT = Option("limit", "Bars at most", ((5, "5"), (10, "10"), (15, "15"), (20, "20")), 10)
TWICE = "A work item with two assignees counts for both."


def bar_data(access, config):
    items, extra = scoped(access, config)
    by, limit = config["by"], config["limit"]
    stack = config["stack"] and by in ("assignee", "project")
    more, notes = 0, []
    if by == "state_group":
        counts = group_counts(items)
        bars = [{"id": g, "label": GROUP_WORDS[g], "total": counts[g]} for g in GROUPS]
    elif by == "priority":
        counts = dict(items.values_list("priority").annotate(n=Count("id")).order_by())
        bars = [{"id": p, "label": PRIORITY_WORDS[p], "total": counts.get(p, 0)} for p in PRIORITIES]
    elif by == "project":
        rows = by_group(items.values("project_id", "state__group").annotate(n=Count("id")).order_by(), "project_id")
        names = dict(Project.objects.filter(id__in=rows).values_list("id", "name"))
        bars = [
            {"id": key, "label": names.get(key, "A project"), "total": sum(c.values()), "counts": c}
            for key, c in rows.items()
        ]
        bars, more = ranked(bars, limit)
    else:
        rows = assignee_groups(items)
        names = names_of(rows)
        bars = [
            {"id": key, "label": names.get(key, "Former member"), "total": sum(c.values()), "counts": c}
            for key, c in rows.items()
        ]
        bars, more = ranked(bars, limit)
        nobody = group_counts(unassigned(items))
        if sum(nobody.values()):
            bars.append({"id": None, "label": "Unassigned", "total": sum(nobody.values()), "counts": nobody})
        notes.append(TWICE)
    for bar in bars:
        counts = bar.pop("counts", None)
        if stack:
            bar["counts"] = counts
    return {
        "by": by,
        "stack": stack,
        "groups": [{"id": g, "label": GROUP_WORDS[g]} for g in GROUPS] if stack else [],
        "bars": bars,
        "more": more,
        "total": items.count(),
        "notes": notes,
        **extra,
    }


# ---- Line chart: per day, week or month over the period --------------------------------------------------
LINE_SERIES = Option(
    "series",
    "Lines",
    (
        ("flow", "Created and completed"),
        ("completed_by_project", "Completed, one line per project"),
        ("average_time", "Average time in progress, of those completed"),
        ("total_time", "Total time in progress"),
    ),
    "flow",
)
MAX_LINES = 6  # beyond it, the projects with the fewest completed are one line, "Other projects"
TRUNC = {"day": TruncDate, "week": TruncWeek, "month": TruncMonth}


def floor(day, unit):
    if unit == "week":
        return day - datetime.timedelta(days=day.weekday())
    if unit == "month":
        return day.replace(day=1)
    return day


def step(day, unit):
    if unit == "week":
        return day + datetime.timedelta(days=7)
    if unit == "month":
        return day + relativedelta(months=1)
    return day + datetime.timedelta(days=1)


def buckets(access, items, period):
    """test-plane's time buckets: from the start of the period (or the first work item, for all time), at least
    a week, to today where the workspace is; per day up to 45 days, per week (from Monday) up to 30 weeks, per
    month beyond. (unit, the first day of each bucket, its time zone)."""
    zone = ZoneInfo(access.workspace.timezone or "UTC")
    today = timezone.now().astimezone(zone).date()
    start = period_start(period)
    if start is None:
        first = items.aggregate(first=Min("created_at"))["first"]
        start = first or timezone.now()
    first = min(start.astimezone(zone).date(), today - datetime.timedelta(days=6))
    span = (today - first).days + 1
    unit = "day" if span <= 45 else "week" if span <= 210 else "month"
    days, day = [], floor(first, unit)
    while day <= today:
        days.append(day)
        day = step(day, unit)
    return unit, days, zone


def per_bucket(rows, days, key=None):
    """{key: [n per bucket]} (or the one list, without a key) from rows of (b, [key,] n)."""
    at = {day: k for k, day in enumerate(days)}
    out = {}
    for row in rows:
        b = row["b"].date() if isinstance(row["b"], datetime.datetime) else row["b"]
        k = at.get(b)
        if k is not None:
            out.setdefault(row[key] if key else None, [0] * len(days))[k] += row["n"]
    return out if key else out.get(None, [0] * len(days))


def time_line(access, config):
    """One line: the time measure per bucket of the period (each bucket from its first day to the next's)."""
    items, extra = scoped(access, {**config, "period": "all"})
    unit, days, zone = buckets(access, items, config["period"])
    now, measure = timezone.now(), config["series"]
    starts = [datetime.datetime.combine(day, datetime.time.min, tzinfo=zone) for day in days]
    values = [
        measured(items, measure, start, min(now, starts[k + 1]) if k + 1 < len(starts) else now)
        for k, start in enumerate(starts)
    ]
    line = {"id": measure, "label": labelled(config, measure, MEASURES[measure]), "values": values}
    return {
        "unit": unit,
        "points": [day.isoformat() for day in days],
        "series": [line],
        "more": 0,
        "minutes": True,
        **extra,
    }


def line_data(access, config):
    if config["series"] in TIMES:
        return time_line(access, config)
    items, extra = scoped(access, config)
    unit, days, zone = buckets(access, items, config["period"])
    trunc = TRUNC[unit]
    completed = items.filter(state__group="completed", completed_at__isnull=False).annotate(
        b=trunc("completed_at", tzinfo=zone)
    )
    more = 0
    if config["series"] == "flow":
        created = items.annotate(b=trunc("created_at", tzinfo=zone)).values("b").annotate(n=Count("id")).order_by()
        series = [
            {"id": "created", "label": labelled(config, "created", "Created"), "values": per_bucket(created, days)},
            {
                "id": "completed",
                "label": labelled(config, "completed", "Completed"),
                "values": per_bucket(completed.values("b").annotate(n=Count("id")).order_by(), days),
            },
        ]
    else:
        lines = per_bucket(completed.values("b", "project_id").annotate(n=Count("id")).order_by(), days, "project_id")
        names = dict(
            projects_in_scope(access, config).filter(id__in=items.values("project_id")).values_list("id", "name")
        )
        rows = [{"id": key, "label": name, "values": lines.get(key, [0] * len(days))} for key, name in names.items()]
        rows.sort(key=lambda row: (-sum(row["values"]), row["label"].lower()))
        if len(rows) > MAX_LINES:
            kept, rest = rows[: MAX_LINES - 1], rows[MAX_LINES - 1 :]
            other = [sum(values) for values in zip(*(row["values"] for row in rest))]
            rows, more = [*kept, {"id": "other", "label": "Other projects", "values": other}], len(rest)
        series = rows
    return {
        "unit": unit,
        "points": [day.isoformat() for day in days],
        "series": series,
        "more": more,
        "minutes": False,
        **extra,
    }


# ---- Table: by project or by assignee, with the work items in each state and the overdue ones -----------
TABLE_ROWS = Option("rows", "A row per", (("project", "Project"), ("assignee", "Assignee")), "project")
COLUMNS = (
    ("total", "Total"),
    ("pending", "Pending"),
    ("started", "In progress"),
    ("completed", "Completed"),
    ("cancelled", "Cancelled"),
    ("overdue", "Overdue"),
)
TIME_COLUMNS = (
    ("completed", "Completed"),
    ("average_time", "Average time in progress"),
    ("total_time", "Total time in progress"),
)
TABLE_COLUMNS = Option(
    "columns",
    "Columns",
    (("states", "Work items by state"), ("measures", "Completed and time in progress")),
    "states",
    "By state: its work items created in the period, by their state now. Completed and time in progress: as the "
    "measures count them.",
)
MAX_ROWS = 50


def table_values(groups, overdue):
    groups = groups or dict.fromkeys(GROUPS, 0)
    return {
        "total": sum(groups.values()),
        "pending": groups["backlog"] + groups["unstarted"],
        "started": groups["started"],
        "completed": groups["completed"],
        "cancelled": groups["cancelled"],
        "overdue": overdue,
    }


def measure_rows(access, config):
    """The table with a column per measure (TIME_COLUMNS): each row's work items completed in the period, their
    average time in progress, and the time its work items spent in progress during the period."""
    items, extra = scoped(access, {**config, "period": "all"})
    start, end = window(config["period"], timezone.now())
    values = {key: per_item(items, key, start, end) for key, _ in TIME_COLUMNS}

    def row(chosen):
        return {key: combined([values[key][i] for i in chosen if i in values[key]], key) for key, _ in TIME_COLUMNS}

    if config["rows"] == "project":
        mine = defaultdict(set)
        counted = set().union(*values.values())
        for issue_id, project_id in items.filter(id__in=counted).values_list("id", "project_id"):
            mine[project_id].add(issue_id)
        rows = [
            {"id": p.id, "label": p.name, "identifier": p.identifier, **row(mine.get(p.id, set()))}
            for p in projects_in_scope(access, config)
        ]
        tail = []
    else:
        mine = defaultdict(set)
        for issue_id, assignee_id in assignments(items).values_list("issue_id", "assignee_id"):
            if any(issue_id in v for v in values.values()):
                mine[assignee_id].add(issue_id)
        names = names_of(mine)
        rows = [{"id": key, "label": names.get(key, "Former member"), **row(found)} for key, found in mine.items()]
        alone = set().union(*values.values()) - set(assignments(items).values_list("issue_id", flat=True))
        tail = [{"id": None, "label": "Unassigned", **row(alone)}] if alone else []
    rows = sorted(rows, key=lambda r: (-(r["completed"] or 0), -(r["total_time"] or 0), r["label"].lower()))
    rows, more = rows[:MAX_ROWS], max(0, len(rows) - MAX_ROWS)
    rows += tail
    every = set().union(*values.values())
    return {
        "rows_by": config["rows"],
        "columns": [{"id": key, "label": labelled(config, key, label)} for key, label in TIME_COLUMNS],
        "rows": rows,
        "totals": row(every) if len(rows) > 1 else None,
        "more": more,
        "notes": [TWICE] if config["rows"] == "assignee" else [],
        **extra,
    }


def table_data(access, config):
    if config["columns"] == "measures":
        return measure_rows(access, config)
    items, extra = scoped(access, config)
    late = items.filter(target_date__lt=workspace_today(access.workspace), state__group__in=OPEN_GROUPS)
    if config["rows"] == "project":
        groups = by_group(items.values("project_id", "state__group").annotate(n=Count("id")).order_by(), "project_id")
        overdue = dict(late.values_list("project_id").annotate(n=Count("id")).order_by())
        rows = [
            {
                "id": p.id,
                "label": p.name,
                "identifier": p.identifier,
                **table_values(groups.get(p.id), overdue.get(p.id, 0)),
            }
            for p in projects_in_scope(access, config)
        ]
        tail = []
    else:
        groups = assignee_groups(items)
        overdue = dict(
            assignments(late).values_list("assignee_id").annotate(n=Count("issue_id", distinct=True)).order_by()
        )
        names = names_of(groups)
        rows = [
            {"id": key, "label": names.get(key, "Former member"), **table_values(g, overdue.get(key, 0))}
            for key, g in groups.items()
        ]
        left = group_counts(unassigned(items))
        tail = [{"id": None, "label": "Unassigned", **table_values(left, unassigned(late).count())}]
        tail = tail if sum(left.values()) else []
    rows, more = ranked(rows, MAX_ROWS)
    rows += tail
    totals = None
    if len(rows) > 1:
        totals = table_values(group_counts(items), late.count())
    return {
        "rows_by": config["rows"],
        "columns": [{"id": key, "label": labelled(config, key, label)} for key, label in COLUMNS],
        "rows": rows,
        "totals": totals,
        "more": more,
        "notes": [TWICE] if config["rows"] == "assignee" else [],
        **extra,
    }


# ---- Work item list: the work items behind the figures ---------------------------------------------------
LIST_SORT = Option(
    "sort",
    "Order",
    (
        ("due", "Due date, soonest first"),
        ("priority", "Priority, most urgent first"),
        ("updated", "Last updated first"),
        ("created", "Newest first"),
    ),
    "due",
)
LIST_SIZE = Option("limit", "Work items at most", ((5, "5"), (10, "10"), (20, "20"), (50, "50")), 10)
URGENCY = Case(
    *(When(priority=p, then=Value(n)) for n, p in enumerate(PRIORITIES)), default=Value(9), output_field=IntegerField()
)
ORDERS = {
    "due": (F("target_date").asc(nulls_last=True), URGENCY, "sequence_id"),
    "priority": (URGENCY, F("target_date").asc(nulls_last=True), "sequence_id"),
    "updated": ("-updated_at",),
    "created": ("-created_at",),
}


def list_data(access, config):
    items, extra = scoped(access, config)
    today = workspace_today(access.workspace)
    rows = list(items.select_related("project", "state").order_by(*ORDERS[config["sort"]])[: config["limit"]])
    people = {}
    for row in IssueAssignee.objects.filter(issue_id__in=[r.id for r in rows], deleted_at__isnull=True).select_related(
        "assignee"
    ):
        people.setdefault(row.issue_id, []).append(person_name(row.assignee))
    return {
        "items": [
            {
                "id": row.id,
                "key": f"{row.project.identifier}-{row.sequence_id}",
                "name": row.name,
                "project": {"id": row.project_id, "identifier": row.project.identifier},
                "state": {"name": row.state.name, "group": row.state.group} if row.state else None,
                "priority": row.priority,
                "assignees": sorted(people.get(row.id, []), key=str.lower),
                "target_date": row.target_date,
                "overdue": bool(
                    row.target_date and row.target_date < today and row.state and row.state.group in OPEN_GROUPS
                ),
            }
            for row in rows
        ],
        "total": items.count(),
        **extra,
    }


# ---- Leaderboard: the people with the most, or fewest, work items ---------------------------------------
LEADER_ORDER = Option("order", "Show", (("most", "The most first"), ("least", "The fewest first")), "most")
LEADER_SIZE = Option("limit", "People", ((3, "3"), (5, "5"), (10, "10")), 3)


def leaderboard_data(access, config):
    """The members (not guests) of the projects it counts, each with the measure of the work items assigned to
    them; someone with none counts 0, so the fewest first shows who has the least on their plate. For the average
    time, someone with no work item completed has no figure and is left out."""
    items, extra = scoped(access, {**config, "period": "all"})
    measure = config["measure"]
    people = (
        ProjectMember.objects.filter(
            project_id__in=projects_in_scope(access, config).values("id"),
            is_active=True,
            role__gte=ROLE.MEMBER.value,
            member__is_bot=False,
        )
        .values_list("member_id", flat=True)
        .distinct()
    )
    values = by_assignee(items, per_item(items, measure, *window(config["period"], timezone.now())))
    names = names_of(set(people))
    rows = [{"id": key, "name": name, "value": combined(values.get(key, []), measure)} for key, name in names.items()]
    rows = [row for row in rows if row["value"] is not None]
    sign = -1 if config["order"] == "most" else 1
    rows.sort(key=lambda row: (sign * row["value"], row["name"].lower()))
    return {
        "order": config["order"],
        "measure": measure,
        "people": rows[: config["limit"]],
        "population": len(rows),
        **extra,
    }


KINDS = {}


def register(kind):
    """Add a widget kind; a module that turns on adds its own (the surveyor's, for the Survey KPI)."""
    KINDS[kind.key] = kind
    return kind


for _kind in (
    Kind(
        key="count",
        label="Number",
        description="One figure of the work items that match its filters, for whoever is looking: how many, how "
        "many were completed, or their time in progress; against the period before if you like.",
        width=3,
        height=1,
        data=count_data,
        options=(MEASURE, COMPARE),
    ),
    Kind(
        key="bar",
        label="Bar chart",
        description="Its work items counted by state, priority, assignee or project, a bar each.",
        width=6,
        height=2,
        data=bar_data,
        options=(BAR_BY, BAR_STACK, BAR_LIMIT),
    ),
    Kind(
        key="line",
        label="Line chart",
        description="Its work items created and completed, or their time in progress, per day, week or month over "
        "its period.",
        width=6,
        height=2,
        data=line_data,
        options=(LINE_SERIES,),
        figures=(
            Figure("created", "Created", ("series", "flow")),
            Figure("completed", "Completed", ("series", "flow")),
            Figure("average_time", MEASURES["average_time"], ("series", "average_time")),
            Figure("total_time", MEASURES["total_time"], ("series", "total_time")),
        ),
    ),
    Kind(
        key="table",
        label="Table",
        description="A row per project or per assignee: its work items pending, in progress, completed, "
        "cancelled and overdue, or completed with their time in progress. Each column's label can be renamed.",
        width=12,
        height=2,
        data=table_data,
        options=(TABLE_ROWS, TABLE_COLUMNS),
        # "completed" is a column of both, so its label is one for both.
        figures=tuple(Figure(key, label, () if key == "completed" else ("columns", "states")) for key, label in COLUMNS)
        + tuple(Figure(key, label, ("columns", "measures")) for key, label in TIME_COLUMNS if key != "completed"),
    ),
    Kind(
        key="list",
        label="Work item list",
        description="The work items themselves, in the order chosen, each a link to it in Plane.",
        width=6,
        height=2,
        data=list_data,
        options=(LIST_SORT, LIST_SIZE),
    ),
    Kind(
        key="leaderboard",
        label="Leaderboard",
        description="The members of its projects ranked by a measure of the work items assigned to them: the "
        "most, or the fewest, work items, completed, or time in progress.",
        width=4,
        height=2,
        data=leaderboard_data,
        options=(MEASURE, LEADER_ORDER, LEADER_SIZE),
    ),
):
    register(_kind)


def kind_of(key):
    kind = KINDS.get(key)
    if kind is None:
        raise invalid("kind", f'There is no widget kind "{key}". The kinds are: {", ".join(KINDS)}.')
    return kind


def kinds_list():
    return [
        {
            "kind": k.key,
            "label": k.label,
            "description": k.description,
            "width": k.width,
            "height": k.height,
            "filters": k.filters,
            "options": [option.as_dict() for option in k.options],
            "figures": [figure.as_dict() for figure in k.figures],
        }
        for k in KINDS.values()
    ]


def choices():
    """The filters' choices in words, for the widget editor."""
    return {
        "periods": [{"id": key, "label": value[0]} for key, value in PERIODS.items()],
        "assignees": [{"id": key, "label": label} for key, label in ASSIGNEES.items()],
        "state_groups": list(GROUPS),
        "priorities": list(PRIORITIES),
    }


def data(access, widget):
    """The widget's figures for this viewer."""
    kind = KINDS.get(widget.kind)
    if kind is None:
        raise TeamosError(
            f'This widget is of a kind TeamOS no longer has ("{widget.kind}"): remove it.',
            code="unknown_kind",
            status=409,
        )
    config = kind.clean(access.workspace, widget.config or {}, strict=False)
    return {"widget": widget.id, "kind": kind.key, **kind.data(access, config)}
