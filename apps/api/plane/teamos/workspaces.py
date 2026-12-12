# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Workspaces are created in God mode only, and an installation holds so many: one unless plane.env says
another number. Rebuilt from test-plane's org/workspaces.py, which did it in the proxy.

- God mode only. Plane's own God mode setting "Prevent anyone else from creating a workspace"
  (DISABLE_WORKSPACE_CREATION) makes Plane's web create view (POST /api/workspaces/) refuse; a TeamOS
  installation has it on from its first start (teamos/deploy/docker-compose.teamos.yml). The refusal says
  why and what to do (GOD_MODE_ONLY, one marked line in that view).
- The limit. TEAMOS_MAX_WORKSPACES in plane.env, passed to the api (teamos/deploy/docker-compose.teamos.yml):
  DEFAULT_LIMIT when not set, 0 for no limit, as test-plane's MAX_WORKSPACES. A value that is not a whole number
  from 0 keeps DEFAULT_LIMIT and is logged. A change takes recreating the api and running the migrator, which
  drops Plane's cached instance answer (refresh_instance(), after every migrate: apps.py). Both of Plane's
  create views, the web app's and God mode's (POST /api/instances/workspaces/), call room() after their own
  checks, so a request Plane refuses anyway keeps Plane's reason. Workspaces already there stay, also when
  there are more of them than the limit.
- Nothing offers what would be refused. At the limit Plane's instance answer says workspace creation is
  disabled (is_workspace_creation_disabled, a marked line in InstanceEndpoint), so the web app shows no
  "Create workspace"; God mode hides its button and says why (apps/admin/teamos/workspace-limit.tsx).
- Each new workspace starts its audit trail with who created it (created()).
- God mode reads where the installation stands through instance.py; it does not change the limit.

Plane's views import this module, so it imports none of our views.

Two requests at the very same moment can both find room: the views of Plane that create the workspace
run outside one transaction, and only the instance admin creates workspaces.
"""

import logging
import os

from rest_framework import status
from rest_framework.response import Response

from plane.db.models import Workspace
from plane.utils.cache import invalidate_cache_directly

from . import audit

VARIABLE = "TEAMOS_MAX_WORKSPACES"
DEFAULT_LIMIT = 1

log = logging.getLogger("plane.teamos")
GOD_MODE_ONLY = (
    "Workspaces are created by the instance admin in God mode. "
    "To work in an existing one, ask the instance admin for an invitation."
)


def limit():
    """How many workspaces the installation may hold; 0 for no limit."""
    text = os.environ.get(VARIABLE, "").strip()
    if not text:
        return DEFAULT_LIMIT
    if text.isdigit():
        return int(text)
    log.warning("%s is not a whole number from 0: the limit is %d workspace(s).", VARIABLE, DEFAULT_LIMIT)
    return DEFAULT_LIMIT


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


def refresh_instance(**signal):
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
