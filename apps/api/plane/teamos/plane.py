# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Every use of Plane's own models, and of the few helpers we take from Plane, goes through this module.

When a Plane release renames or moves one of these, this file and its tests break, not every file of
ours that uses it. Users are referred to with settings.AUTH_USER_MODEL, as Plane's own models do.
"""

from plane.app.permissions import ROLE
from plane.db.models import (
    Issue,
    IssueActivity,
    Label,
    Profile,
    Project,
    State,
    User,
    UserNotificationPreference,
    Workspace,
    WorkspaceMember,
    WorkspaceMemberInvite,
)
from plane.db.models.session import SessionStore
from plane.license.models import Instance, InstanceAdmin
from plane.utils.cache import invalidate_cache_directly
from plane.utils.exception_logger import log_exception

__all__ = [
    "ROLE",
    "Issue",
    "Instance",
    "InstanceAdmin",
    "IssueActivity",
    "Label",
    "Profile",
    "Project",
    "SessionStore",
    "State",
    "User",
    "UserNotificationPreference",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceMemberInvite",
    "invalidate_cache_directly",
    "log_exception",
]


