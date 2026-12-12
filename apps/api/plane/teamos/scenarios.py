# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""What one end-to-end scenario needs, made in the database: a workspace, its people, and its company's
org chart. The scenario runner (teamos/e2e/) calls it through `manage.py teamos_scenario setup`, once per
company setup it tests, and then opens the pages as those people.

It runs only on an installation made for the end-to-end tests: TEAMOS_E2E=1 in the api container
(teamos/e2e/stack.sh sets it), and only for workspaces whose slug starts with "e2e-" and people whose
address ends with "@e2e.teamos.invalid". A workspace is made as God mode makes one; a person who is the
instance admin is made one as God mode's first setup does. Nobody can sign in with a password: each
person gets a fresh session instead, whose key the runner puts in the browser as Plane's own sign-in
would. A run's workspace and people stay behind; the installation is thrown away after the tests.
"""

import os

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone

from .models import Department, Level, Person, Role
from .permissions import workspace_today
from .plane import (
    ROLE,
    Instance,
    InstanceAdmin,
    Profile,
    SessionStore,
    User,
    Workspace,
    WorkspaceMember,
    invalidate_cache_directly,
)
from .rolemap import PERMISSIONS, SCOPES

SLUG_PREFIX = "e2e-"
EMAIL_DOMAIN = "@e2e.teamos.invalid"
PLANE_ROLES = {"admin": ROLE.ADMIN.value, "member": ROLE.MEMBER.value, "guest": ROLE.GUEST.value}
# What a level or a role may set, besides its name; assign_departments names departments.
SETTINGS = PERMISSIONS + tuple(key for key in SCOPES if key != "assign_departments")


class ScenarioError(Exception):
    """Why a scenario could not be set up, in words the runner shows as they are."""


def allowed():
    return os.environ.get("TEAMOS_E2E") == "1"


def _by_name(rows, name, what):
    if name not in rows:
        raise ScenarioError(f'The company names {what} "{name}", which it does not define.')
    return rows[name]


def _settings(row):
    return {key: row[key] for key in SETTINGS if row.get(key) is not None}


def _session(user, admin=False):
    """A new signed-in session for the user, as Plane's user_login() leaves one. Returns its key."""
    session = SessionStore()
    session["_auth_user_id"] = str(user.pk)
    session["_auth_user_backend"] = settings.AUTHENTICATION_BACKENDS[0]
    session["_auth_user_hash"] = user.get_session_auth_hash()
    session["device_info"] = {"user_agent": "TeamOS end-to-end tests", "ip_address": "", "domain": ""}
    if admin:
        session.set_expiry(settings.ADMIN_SESSION_COOKIE_AGE)
    session.create()
    return session.session_key


def _user(person):
    email = person["email"]
    if not email.endswith(EMAIL_DOMAIN):
        raise ScenarioError(f'"{email}" is not a test address: it must end with "{EMAIL_DOMAIN}".')
    if User.objects.filter(email=email).exists():
        raise ScenarioError(f'"{email}" is already a user here: each run needs addresses of its own.')
    user = User.objects.create(
        email=email,
        username=email.split("@")[0],
        first_name=person["first_name"],
        last_name=person.get("last_name", ""),
        display_name=email.split("@")[0],
        password=make_password(None),
        is_password_autoset=True,
        is_email_verified=True,
        is_active=True,
        last_active=timezone.now(),
    )
    Profile.objects.create(
        user=user,
        is_onboarded=True,
        is_tour_completed=True,
        onboarding_step={key: True for key in Profile._meta.get_field("onboarding_step").default()},
    )
    return user


def _chart(workspace, company):
    """Levels, departments, roles and their named departments, from the company's lists, by name."""
    levels = {
        row["name"]: Level.objects.create(workspace=workspace, name=row["name"], rank=row["rank"], **_settings(row))
        for row in company.get("levels", [])
    }
    departments = {
        row["name"]: Department.objects.create(workspace=workspace, name=row["name"])
        for row in company.get("departments", [])
    }
    roles = {}
    for row in company.get("roles", []):
        roles[row["name"]] = Role.objects.create(
            workspace=workspace,
            name=row["name"],
            department=_by_name(departments, row["department"], "the department"),
            level=_by_name(levels, row["level"], "the level"),
            **_settings(row),
        )
    for row in company.get("roles", []):
        if row.get("reports_to"):
            role = roles[row["name"]]
            role.reports_to_role = _by_name(roles, row["reports_to"], "the role")
            role.save(update_fields=["reports_to_role"])
    for source, rows in ((levels, company.get("levels", [])), (roles, company.get("roles", []))):
        for row in rows:
            named = [_by_name(departments, name, "the department") for name in row.get("assign_departments", [])]
            if named:
                source[row["name"]].assign_departments.set(named)
    for row in company.get("departments", []):
        if row.get("lead_role"):
            department = departments[row["name"]]
            department.lead_role = _by_name(roles, row["lead_role"], "the role")
            department.save(update_fields=["lead_role"])
    return roles


@transaction.atomic
def setup(document):
    """Makes the scenario's workspace, people and chart from the runner's document (see
    teamos/e2e/README.md) and returns what the runner needs: the workspace, and each person's session
    keys by the person's key. All or nothing: a refusal leaves no row behind."""
    if not allowed():
        raise ScenarioError(
            "This installation is not one for the end-to-end tests: TEAMOS_E2E is not 1 in the api container."
        )
    slug = document.get("slug", "")
    if not slug.startswith(SLUG_PREFIX):
        raise ScenarioError(f'"{slug}" is not a test workspace: its slug must start with "{SLUG_PREFIX}".')
    if Workspace.all_objects.filter(slug=slug).exists():
        raise ScenarioError(f'A workspace "{slug}" already exists: each run needs a slug of its own.')
    people = document.get("people", [])
    owners = [p for p in people if p.get("plane_role") == "admin"]
    if not owners:
        raise ScenarioError("The company has no workspace admin: one person needs the Plane role admin.")
    for person in people:
        if person.get("plane_role") not in PLANE_ROLES:
            raise ScenarioError(f"{person.get('key')}: the Plane role must be admin, member or guest.")

    users = {person["key"]: _user(person) for person in people}
    workspace = Workspace.objects.create(
        name=document.get("name") or slug, slug=slug, owner=users[owners[0]["key"]], timezone="UTC"
    )
    for person in people:
        user = users[person["key"]]
        WorkspaceMember.objects.create(workspace=workspace, member=user, role=PLANE_ROLES[person["plane_role"]])
    # The web app opens this workspace after sign-in.
    Profile.objects.filter(user__in=users.values()).update(last_workspace_id=workspace.id)

    roles = _chart(workspace, document.get("company", {}))
    today = workspace_today(workspace)
    for person in people:
        if person.get("role"):
            Person.objects.create(
                workspace=workspace,
                user=users[person["key"]],
                full_name=f"{person['first_name']} {person.get('last_name', '')}".strip(),
                email=person["email"],
                role=_by_name(roles, person["role"], "the role"),
                start_date=today,
            )

    instance_admins = [p for p in people if p.get("instance_admin")]
    if instance_admins:
        instance = Instance.objects.first()
        if instance is None:
            raise ScenarioError("The instance is not registered yet: Plane's migrator registers it when it starts.")
        for person in instance_admins:
            InstanceAdmin.objects.create(user=users[person["key"]], instance=instance, role=ROLE.ADMIN.value)
        if not instance.is_setup_done:
            # As God mode's first setup does.
            instance.is_setup_done = True
            instance.instance_name = instance.instance_name or "TeamOS end-to-end tests"
            instance.save(update_fields=["is_setup_done", "instance_name"])
            # Plane keeps GET /api/instances/ for two hours; the web app reads is_setup_done there and
            # shows its "Set up your instance" page until the answer changes. God mode's setup clears it.
            transaction.on_commit(lambda: invalidate_cache_directly(path="/api/instances/", user=False))

    sessions = {}
    for person in people:
        user = users[person["key"]]
        sessions[person["key"]] = {
            "app": _session(user),
            "admin": _session(user, admin=True) if person.get("instance_admin") else None,
        }
    return {"workspace": {"id": str(workspace.id), "slug": workspace.slug}, "sessions": sessions}
