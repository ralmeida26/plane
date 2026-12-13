# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The Admin page's own reads. Rebuilt from test-plane's static/admin.html (its "Set up" tab, which put together
GET /tasks/meta) and org/home.py (its audit log viewer, here audit.py's plane_entries()).

  GET /api/teamos/workspaces/<slug>/admin/setup/   is the workspace ready for tasks: the Tasks project, its states,
                                                   who of the org chart is a member of it, and the jobs "Run the
                                                   rules now" runs

The other tabs use the endpoints that already serve them: task types, intake templates, settings, the audit trail.
Whoever may manage the company set-up (an admin of the workspace has every permission) uses the page.
test-plane's set-up also checked its system user, made by a command; TeamOS makes its own when it first
needs it (system.py), so there is nothing to check.
"""

from rest_framework import status
from rest_framework.response import Response

from . import tasks_project
from .errors import TeamosError
from .plane import ProjectMember
from .task_rules import RULE_JOBS
from .views import WorkspaceEndpoint

NOT_ALLOWED = (
    "You may not use the Admin page: only an admin of the workspace, or a role that may manage the company set-up, "
    "uses it."
)


def require_admin_page(access):
    if not access.can("can_edit_chart"):
        raise TeamosError(NOT_ALLOWED, code="not_allowed", status=403)


def names(people):
    return sorted((p["full_name"] for p in people), key=str.lower)


def setup(access):
    require_admin_page(access)
    workspace, rolemap = access.workspace, access.rolemap
    project = tasks_project.project_of(workspace)
    states = tasks_project.states_of(project) if project else {}
    missing = tasks_project.missing_groups(states) if project else list(tasks_project.GROUPS.values())
    people = list(rolemap.active.values())
    with_login = [p for p in people if p["user_id"]]
    members = set()
    if project:
        members = set(
            ProjectMember.objects.filter(
                project=project, member_id__in=[p["user_id"] for p in with_login], is_active=True
            ).values_list("member_id", flat=True)
        )
    return {
        "project": tasks_project.project_dict(project, states) if project else None,
        "can_pick": access.is_admin,
        "states": {"ready": bool(project) and not missing, "missing": missing},
        "people": {
            "in_chart": len(people),
            "members": len(members),
            "not_members": names(p for p in with_login if p["user_id"] not in members) if project else [],
            "without_login": names(p for p in people if not p["user_id"]),
        },
        "rules": list(RULE_JOBS),
    }


class AdminSetup(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/admin/setup/."""

    def get(self, request, slug):
        return Response(setup(self.access), status=status.HTTP_200_OK)
