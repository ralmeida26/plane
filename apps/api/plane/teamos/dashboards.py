# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboards made of widgets (teamos_dashboard, teamos_widget).

Any member of a workspace makes dashboards of their own, as many as they need (MAX_DASHBOARDS), keeps one private
or shares it with the whole workspace, and arranges its widgets: their order, width and height. A shared dashboard
shows each person their own figures (widgets.py), so sharing one shares how it is laid out, never what the viewer
may not read.

A dashboard counts one project, picked first when it is made (and changed later in its settings), or all the
projects of whoever is looking: its widgets count that project and do not pick their own. A member picks a project
they are in.

A new dashboard starts empty, from a template (dashboard_templates.py) or as a copy of a dashboard the member
sees, whose widgets it copies; either way it is then theirs to change.

Who: a dashboard is seen by its owner, and by every member of the workspace when it is shared. Its owner changes
it; an admin of the workspace may change or delete a shared one too, so a dashboard whose owner has left can
still be kept. Dashboards are not in the audit trail: like saved filters, they are people's own views and change
none of the company's data.
"""

import uuid

from django.db import transaction
from django.db.models import Count, Max, Q
from rest_framework import status
from rest_framework.response import Response

from . import dashboard_templates, widgets
from .errors import TeamosError
from .field_values import person_name
from .models import Dashboard, Widget
from .models.dashboards import HEIGHTS, WIDTHS, Sharing
from .views import WorkspaceEndpoint
from .work_tasks import a_text, invalid

NAME_LIMIT, DESCRIPTION_LIMIT, TITLE_LIMIT = 120, 2000, 120
MAX_DASHBOARDS, MAX_WIDGETS = 50, 40
NOT_FOUND = "There is no such dashboard, or it is not shared with you: it may have been deleted or made private."
NOT_YOURS = (
    "You may not change this dashboard: only its owner changes it, or an admin of the workspace when it is shared."
)
SHARING_WORDS = {Sharing.PRIVATE: "Only me", Sharing.WORKSPACE: "Everyone in the workspace"}


# ---- who sees and changes what ----------------------------------------------------------------------
def seen_by(access):
    return (
        Dashboard.objects.select_related("project")
        .filter(workspace=access.workspace)
        .filter(Q(owner=access.user) | Q(sharing=Sharing.WORKSPACE))
    )


def may_edit(access, dashboard):
    return dashboard.owner_id == access.user.id or (dashboard.sharing == Sharing.WORKSPACE and access.is_admin)


def dashboard_of(access, dashboard_id, edit=False):
    dashboard = seen_by(access).select_related("owner").filter(id=dashboard_id).first()
    if dashboard is None:
        raise TeamosError(NOT_FOUND, code="not_found", status=404)
    if edit and not may_edit(access, dashboard):
        raise TeamosError(NOT_YOURS, code="not_allowed", status=403)
    return dashboard


def widget_of(dashboard, widget_id):
    widget = dashboard.widgets.filter(id=widget_id).first()
    if widget is None:
        raise TeamosError(
            "This dashboard has no such widget: it may have been removed. Reload the page.",
            code="not_found",
            status=404,
        )
    return widget


# ---- shapes -----------------------------------------------------------------------------------------
def widget_dict(widget):
    kind = widgets.KINDS.get(widget.kind)
    return {
        "id": widget.id,
        "kind": widget.kind,
        "kind_label": kind.label if kind else widget.kind,
        "title": widget.title,
        "config": widget.config,
        "position": widget.position,
        "width": widget.width,
        "height": widget.height,
        "updated_at": widget.updated_at,
    }


def project_dict(project):
    if project is None:
        return None
    return {"id": project.id, "name": project.name, "identifier": project.identifier}


def dashboard_dict(access, dashboard, with_widgets=False, widget_count=None):
    out = {
        "id": dashboard.id,
        "name": dashboard.name,
        "description": dashboard.description or "",
        "sharing": dashboard.sharing,
        "project": project_dict(dashboard.project),
        "owner": {"id": dashboard.owner_id, "name": person_name(dashboard.owner)} if dashboard.owner else None,
        "mine": dashboard.owner_id == access.user.id,
        "can_edit": may_edit(access, dashboard),
        "created_at": dashboard.created_at,
        "updated_at": dashboard.updated_at,
    }
    if with_widgets:
        rows = list(dashboard.widgets.order_by("position", "created_at"))
        out["widgets"] = [widget_dict(row) for row in rows]
        out["widget_count"] = len(rows)
    else:
        out["widget_count"] = widget_count if widget_count is not None else dashboard.widgets.count()
    return out


def editor_choices(access):
    """What the dashboard and widget editors offer: the kinds, sizes, sharing, the filters' choices, the projects
    the person looking is a member of, for the dashboard's project, and the workspace's Date and time fields, for
    a widget's start and end fields."""
    return {
        "kinds": widgets.kinds_list(),
        "widths": list(WIDTHS),
        "heights": list(HEIGHTS),
        "sharing": [{"id": key, "label": label} for key, label in SHARING_WORDS.items()],
        "projects": [
            {"id": p.id, "name": p.name, "identifier": p.identifier}
            for p in widgets.visible_projects(access.user, access.workspace)
        ],
        "datetime_fields": widgets.datetime_fields(access.workspace),
        **widgets.choices(),
    }


# ---- checks -----------------------------------------------------------------------------------------
def as_object(body, what="Send it as a JSON object."):
    if not isinstance(body, dict):
        raise invalid(None, what)
    return body


def dashboard_name(access, body, current=None):
    name = a_text(body, "name", "The dashboard's name", NAME_LIMIT, required=True)
    owner = current.owner if current is not None else access.user
    taken = Dashboard.objects.filter(workspace=access.workspace, owner=owner, name__iexact=name)
    if current is not None:
        taken = taken.exclude(id=current.id)
    if taken.exists():
        whose = "You already have" if owner == access.user else "Its owner already has"
        raise invalid("name", f'{whose} a dashboard called "{name}".', status=409, code="taken")
    return name


def project_of(access, body, current=None):
    """The dashboard's project, checked: one the person is a member of, or none (null): all the projects of
    whoever is looking. A dashboard's current project is kept as it is, even by an admin who is not in it."""
    value = body.get("project")
    if value in (None, ""):
        return None
    try:
        project_id = uuid.UUID(str(value))
    except ValueError:
        raise invalid("project", "Project: the id of a project you are a member of, or null for all of them.") from None
    if current is not None and current.project_id == project_id:
        return current.project
    project = widgets.visible_projects(access.user, access.workspace).filter(id=project_id).first()
    if project is None:
        raise invalid(
            "project",
            "Project: choose one of your projects. This one is not in the workspace, is archived, or you are not a "
            "member of it.",
        )
    return project


def sharing_of(body, default=Sharing.PRIVATE):
    value = body.get("sharing", default)
    if value not in Sharing.values:
        raise invalid("sharing", f"Sharing: choose {' or '.join(Sharing.values)}.")
    return value


def size_of(body, key, allowed, default, what):
    value = body.get(key, default)
    if isinstance(value, bool) or value not in allowed:
        raise invalid(key, f"{what}: choose {', '.join(str(v) for v in allowed)}.")
    return value


def widget_title(body, required=True):
    return a_text(body, "title", "The widget's title", TITLE_LIMIT, required=required)


def widget_config(access, kind, body):
    config = body.get("config")
    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise invalid("config", "A widget's settings are a JSON object.")
    return kind.clean(access.workspace, config)


# ---- dashboards -------------------------------------------------------------------------------------
def list_dashboards(access):
    rows = seen_by(access).select_related("owner").annotate(count=Count("widgets"))
    mine = [row for row in rows if row.owner_id == access.user.id]
    shared = [row for row in rows if row.owner_id != access.user.id]
    order = lambda row: row.name.lower()  # noqa: E731
    return {
        "dashboards": [
            dashboard_dict(access, row, widget_count=row.count)
            for row in sorted(mine, key=order) + sorted(shared, key=order)
        ],
        "templates": dashboard_templates.listed(access),
        **editor_choices(access),
    }


def starting_widgets(access, body):
    """The widgets a new dashboard starts with: a template's, a copy of another dashboard's, or none."""
    template, source = body.get("template"), body.get("copy_of")
    if template and source:
        raise invalid(None, "Start from a template or from a copy of a dashboard, not both.")
    if template:
        return dashboard_templates.widgets_of(access, template)
    if not source:
        return []
    try:
        source_id = uuid.UUID(str(source))
    except ValueError:
        raise invalid("copy_of", "Copy of: the id of a dashboard you see.") from None
    copied = dashboard_of(access, source_id)
    return [(w.kind, w.title, w.config, w.width, w.height) for w in copied.widgets.order_by("position", "created_at")]


def add_dashboard(access, body):
    as_object(body)
    if Dashboard.objects.filter(workspace=access.workspace, owner=access.user).count() >= MAX_DASHBOARDS:
        raise invalid(None, f"You have {MAX_DASHBOARDS} dashboards: delete one first.")
    name = dashboard_name(access, body)
    description = a_text(body, "description", "What the dashboard is for", DESCRIPTION_LIMIT)
    sharing = sharing_of(body)
    project = project_of(access, body)
    rows = starting_widgets(access, body)
    with transaction.atomic():
        dashboard = Dashboard.objects.create(
            workspace=access.workspace,
            owner=access.user,
            name=name,
            description=description,
            sharing=sharing,
            project=project,
        )
        Widget.objects.bulk_create(
            Widget(
                workspace=access.workspace,
                dashboard=dashboard,
                kind=kind,
                title=title,
                config=config,
                position=position,
                width=width,
                height=height,
            )
            for position, (kind, title, config, width, height) in enumerate(rows)
        )
    return {"dashboard": dashboard_dict(access, dashboard, with_widgets=True)}


def read_dashboard(access, dashboard_id):
    dashboard = dashboard_of(access, dashboard_id)
    return {"dashboard": dashboard_dict(access, dashboard, with_widgets=True), **editor_choices(access)}


def arrange(dashboard, layout):
    """The widgets in the order of the layout, each with its width and height. The layout lists each widget of
    the dashboard once, so an arrangement made on a page that missed a change is refused, not half applied."""
    if not isinstance(layout, list) or not all(isinstance(item, dict) for item in layout):
        raise invalid("layout", "The layout is a list of the widgets, each with its id, width and height.")
    rows = {str(row.id): row for row in dashboard.widgets.all()}
    ids = [str(item.get("id")) for item in layout]
    if sorted(ids) != sorted(rows) or len(set(ids)) != len(ids):
        raise invalid(
            "layout",
            "The dashboard has changed since the page was read (a widget was added or removed): reload the page.",
            status=409,
            code="stale",
        )
    for position, item in enumerate(layout):
        row = rows[str(item["id"])]
        row.position = position
        row.width = size_of(item, "width", WIDTHS, row.width, "Width")
        row.height = size_of(item, "height", HEIGHTS, row.height, "Height")
    Widget.objects.bulk_update(rows.values(), ["position", "width", "height"])


def change_dashboard(access, dashboard_id, body):
    as_object(body, "Send the changes as a JSON object.")
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        Dashboard.objects.select_for_update().filter(id=dashboard.id).first()
        if "name" in body:
            dashboard.name = dashboard_name(access, body, dashboard)
        if "description" in body:
            dashboard.description = a_text(body, "description", "What the dashboard is for", DESCRIPTION_LIMIT)
        if "sharing" in body:
            if dashboard.owner_id != access.user.id:
                raise TeamosError(
                    "Only the dashboard's owner shares it or makes it private.", code="not_allowed", status=403
                )
            dashboard.sharing = sharing_of(body)
        if "project" in body:
            dashboard.project = project_of(access, body, dashboard)
        if "layout" in body:
            arrange(dashboard, body["layout"])
        dashboard.save()
    return {"dashboard": dashboard_dict(access, dashboard, with_widgets=True)}


def delete_dashboard(access, dashboard_id):
    dashboard = dashboard_of(access, dashboard_id, edit=True)
    name = dashboard.name
    dashboard.delete()
    return {"deleted": True, "done": f'Deleted the dashboard "{name}".'}


# ---- widgets ----------------------------------------------------------------------------------------
def add_widget(access, dashboard_id, body):
    as_object(body)
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        Dashboard.objects.select_for_update().filter(id=dashboard.id).first()
        if dashboard.widgets.count() >= MAX_WIDGETS:
            raise invalid(None, f"A dashboard holds up to {MAX_WIDGETS} widgets: remove one first.")
        kind = widgets.kind_of(body.get("kind"))
        last = dashboard.widgets.aggregate(last=Max("position"))["last"]
        widget = Widget.objects.create(
            workspace=access.workspace,
            dashboard=dashboard,
            kind=kind.key,
            title=widget_title(body),
            config=widget_config(access, kind, body),
            position=0 if last is None else last + 1,
            width=size_of(body, "width", WIDTHS, kind.width, "Width"),
            height=size_of(body, "height", HEIGHTS, kind.height, "Height"),
        )
        dashboard.save(update_fields=["updated_at"])
    return {"widget": widget_dict(widget)}


def change_widget(access, dashboard_id, widget_id, body):
    as_object(body, "Send the changes as a JSON object.")
    if "kind" in body:
        raise invalid("kind", "A widget keeps its kind: add a widget of the other kind instead.")
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        widget = widget_of(dashboard, widget_id)
        if "title" in body:
            widget.title = widget_title(body)
        if "config" in body:
            widget.config = widget_config(access, widgets.kind_of(widget.kind), body)
        if "width" in body:
            widget.width = size_of(body, "width", WIDTHS, widget.width, "Width")
        if "height" in body:
            widget.height = size_of(body, "height", HEIGHTS, widget.height, "Height")
        widget.save()
        dashboard.save(update_fields=["updated_at"])
    return {"widget": widget_dict(widget)}


def remove_widget(access, dashboard_id, widget_id):
    with transaction.atomic():
        dashboard = dashboard_of(access, dashboard_id, edit=True)
        widget = widget_of(dashboard, widget_id)
        title = widget.title
        widget.delete()
        dashboard.save(update_fields=["updated_at"])
    return {"deleted": True, "done": f'Removed "{title}".'}


def widget_data(access, dashboard_id, widget_id):
    return widgets.data(access, widget_of(dashboard_of(access, dashboard_id), widget_id))


# ---- the endpoints ----------------------------------------------------------------------------------
class DashboardList(WorkspaceEndpoint):
    """GET, POST /api/teamos/workspaces/<slug>/dashboards/: the dashboards the caller sees (and the templates),
    and a new one, on a project ("project", null: all the viewer's): empty, from a template ("template") or a copy
    of one they see ("copy_of")."""

    def get(self, request, slug):
        return Response(list_dashboards(self.access), status=status.HTTP_200_OK)

    def post(self, request, slug):
        return Response(add_dashboard(self.access, request.data), status=status.HTTP_201_CREATED)


class DashboardDetail(WorkspaceEndpoint):
    """GET, PATCH, DELETE /api/teamos/workspaces/<slug>/dashboards/<id>/: one dashboard with its widgets."""

    def get(self, request, slug, dashboard_id):
        return Response(read_dashboard(self.access, dashboard_id), status=status.HTTP_200_OK)

    def patch(self, request, slug, dashboard_id):
        return Response(change_dashboard(self.access, dashboard_id, request.data), status=status.HTTP_200_OK)

    def delete(self, request, slug, dashboard_id):
        return Response(delete_dashboard(self.access, dashboard_id), status=status.HTTP_200_OK)


class WidgetList(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/dashboards/<id>/widgets/: a new widget, at the end."""

    def post(self, request, slug, dashboard_id):
        return Response(add_widget(self.access, dashboard_id, request.data), status=status.HTTP_201_CREATED)


class WidgetDetail(WorkspaceEndpoint):
    """PATCH, DELETE /api/teamos/workspaces/<slug>/dashboards/<id>/widgets/<widget_id>/."""

    def patch(self, request, slug, dashboard_id, widget_id):
        answer = change_widget(self.access, dashboard_id, widget_id, request.data)
        return Response(answer, status=status.HTTP_200_OK)

    def delete(self, request, slug, dashboard_id, widget_id):
        return Response(remove_widget(self.access, dashboard_id, widget_id), status=status.HTTP_200_OK)


class WidgetData(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/dashboards/<id>/widgets/<widget_id>/data/: its figures, for the caller."""

    def get(self, request, slug, dashboard_id, widget_id):
        return Response(widget_data(self.access, dashboard_id, widget_id), status=status.HTTP_200_OK)
