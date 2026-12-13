# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""What a dashboard's widgets show, counted from Plane's own tables when they are shown, for the person looking.

test-plane's Dashboard page (static/dashboard.html) fetched every work item of the viewer's projects through
Plane's API, in the browser, and counted them there: what it counted was what Plane let that person read. Here the
counting is a query on Plane's tables, with no copy of them, and the same rule as Plane's own work item list
(IssueViewSet.list): visible_work_items() is what the viewer could open in Plane. A dashboard shared with the
workspace therefore shows each person their own figures, and a widget that names a project the viewer is not in
counts nothing there, and says so, without naming it.

A widget's kind (KINDS) says which settings it takes, checks them (clean) and counts (data). Every kind that counts
work items takes the same filters (clean_filters, filtered).
"""

import datetime
import uuid
from dataclasses import dataclass
from typing import Callable

from dateutil.relativedelta import relativedelta
from django.db.models import Q
from django.utils import timezone

from .errors import TeamosError
from .permissions import workspace_today
from .plane import ROLE, Issue, IssueAssignee, Project, ProjectMember

GROUPS = ("backlog", "unstarted", "started", "completed", "cancelled")
OPEN_GROUPS = ("backlog", "unstarted", "started")
PRIORITIES = ("urgent", "high", "medium", "low", "none")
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


# ---- the kinds --------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Kind:
    key: str
    label: str
    description: str
    width: int
    height: int
    clean: Callable
    data: Callable


def count_data(access, config):
    items, hidden = filtered(access, config)
    no_projects = not memberships(access.user, access.workspace).exists()
    return {
        "value": items.count(),
        "hidden_projects": hidden,
        "note": NO_PROJECTS if no_projects else None,
    }


KINDS = {
    kind.key: kind
    for kind in (
        Kind(
            key="count",
            label="Number",
            description="How many work items match its filters, counted for whoever is looking.",
            width=3,
            height=1,
            clean=clean_filters,
            data=count_data,
        ),
    )
}


def kind_of(key):
    kind = KINDS.get(key)
    if kind is None:
        raise invalid("kind", f'There is no widget kind "{key}". The kinds are: {", ".join(KINDS)}.')
    return kind


def kinds_list():
    return [
        {"kind": k.key, "label": k.label, "description": k.description, "width": k.width, "height": k.height}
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
