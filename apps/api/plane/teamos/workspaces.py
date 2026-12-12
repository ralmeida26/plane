# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Workspaces are created in God mode only, and an installation holds so many: one unless the instance
admin sets another number. Rebuilt from test-plane's org/workspaces.py, which did it in the proxy.

- God mode only. Plane's own God mode setting "Prevent anyone else from creating a workspace"
  (DISABLE_WORKSPACE_CREATION) makes Plane's web create view (POST /api/workspaces/) refuse; a TeamOS
  installation has it on from its first start (teamos/deploy/docker-compose.teamos.yml). The refusal says
  why and what to do (GOD_MODE_ONLY, one marked line in that view).
- The limit. The God mode setting "workspace_limit" (InstanceSetting; DEFAULT_LIMIT when not set, 0 for no
  limit). Both of Plane's create views, the web app's and God mode's (POST /api/instances/workspaces/),
  call room() after their own checks, so a request Plane refuses anyway keeps Plane's reason. Workspaces
  already there stay, also when there are more of them than the limit.
- Nothing offers what would be refused. At the limit Plane's instance answer says workspace creation is
  disabled (is_workspace_creation_disabled, a marked line in InstanceEndpoint), so the web app shows no
  "Create workspace"; God mode hides its button and says why (apps/admin/teamos/workspace-limit.tsx).
- Each new workspace starts its audit trail with who created it (created()).
- God mode reads and sets the limit through instance.py.

Plane's views import this module, so it imports none of our views.

Two requests at the very same moment can both find room: the views of Plane that create the workspace
run outside one transaction, and only the instance admin creates workspaces.
"""

from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Workspace
from plane.utils.cache import invalidate_cache_directly

from . import audit
from .models import InstanceSetting

WORKSPACE_LIMIT = "workspace_limit"
DEFAULT_LIMIT = 1
HIGHEST_LIMIT = 1000
GOD_MODE_ONLY = (
    "Workspaces are created by the instance admin in God mode. "
    "To work in an existing one, ask the instance admin for an invitation."
)


def limit():
    """How many workspaces the installation may hold; 0 for no limit."""
    row = InstanceSetting.objects.filter(key=WORKSPACE_LIMIT).first()
    return int(row.value) if row else DEFAULT_LIMIT


def reason(most, count):
    allowed = "one workspace" if most == 1 else f"{most} workspaces"
    has = "it already exists" if most == 1 and count == 1 else f"it already has {count}"
    return (
        f"This installation is limited to {allowed} and {has}. Another workspace cannot be created. "
        "To work in an existing one, ask the instance admin for an invitation."
    )


def state():
    """The limit, how many workspaces there are, whether no more may be created, and why not."""
    most, count = limit(), Workspace.objects.count()
    full = bool(most) and count >= most
    return {
        "workspace_limit": most,
        "workspaces": count,
        "reached": full,
        "message": reason(most, count) if full else None,
    }


def full():
    return state()["reached"]


def room():
    """None while another workspace may be created; else the refusal, in Plane's own error shape, for
    Plane's create views to answer with."""
    now = state()
    if not now["reached"]:
        return None
    return Response(
        {"error": now["message"], "error_code": "WORKSPACE_LIMIT_REACHED"}, status=status.HTTP_403_FORBIDDEN
    )


def refresh_instance():
    """Plane keeps its instance answer (GET /api/instances/) for two hours; drop it, so that
    is_workspace_creation_disabled follows a new workspace or a new limit at once."""
    invalidate_cache_directly(path="/api/instances/", user=False)


def created(workspace_id, user, in_god_mode):
    """The first row of the new workspace's audit trail: who created it, and where."""
    refresh_instance()
    workspace = Workspace.objects.get(pk=workspace_id)
    where = " in God mode" if in_god_mode else ""
    audit.record(
        workspace,
        user,
        "workspace",
        "workspace_created",
        "workspace",
        workspace.id,
        f'Created the workspace "{workspace.name}"{where}',
        after={"name": workspace.name, "slug": workspace.slug},
    )
