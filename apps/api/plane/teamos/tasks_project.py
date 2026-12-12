# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's Tasks project: the Plane project its tasks are work items of. Rebuilt from test-plane's
org/tasks.py (board(), setup()), where it was the project with the identifier TSK; each company picks its
own here (ADR 0006), and the pick is a teamos_setting row (key "tasks_project").

Tasks work by Plane's state groups, not by state names, so a company keeps its own words: a task without an
owner waits in the project's first Backlog state, one with an owner starts in its first Todo (unstarted)
state, and the task rules read Started, Completed and Cancelled. The project needs a state in each group.

An admin of the workspace picks it, as test-plane's "Set up tasks" did: every active member of the workspace
(Member or Admin) who is not in the project yet is added to it, so they can own tasks, and so is the system
user, which makes the tasks the rules call for. The pick is in the audit trail (area "settings").
"""

from django.db import transaction
from django.db.models.functions import Lower
from rest_framework import status
from rest_framework.response import Response

from .errors import TeamosError
from .models import Setting
from .plane import ROLE, Label, Project, ProjectMember, State, WorkspaceMember, add_project_member
from .views import WorkspaceEndpoint

KEY = "tasks_project"
# Plane's state groups a Tasks project needs, with the names Plane gives them.
GROUPS = {
    "backlog": "Backlog",
    "unstarted": "Todo",
    "started": "In Progress",
    "completed": "Done",
    "cancelled": "Cancelled",
}
LABEL_COLOUR = "#2a78d6"
NOT_SET_UP = "Tasks are not set up in this workspace yet: an admin of the workspace picks the Tasks project first."
ONLY_ADMINS = "Only an admin of the workspace picks the Tasks project."


def project_of(workspace):
    """The Tasks project, or None when none is picked (or it was archived or deleted since)."""
    row = Setting.objects.filter(workspace=workspace, key=KEY).first()
    project_id = row.value.get("project_id") if row and isinstance(row.value, dict) else None
    if not project_id:
        return None
    return Project.objects.filter(id=project_id, workspace=workspace, archived_at__isnull=True).first()


def states_of(project):
    """{group: the project's first state of that group}, triage left out."""
    out = {}
    for state in State.objects.filter(project=project).exclude(group="triage").order_by("sequence"):
        out.setdefault(state.group, state)
    return out


def missing_groups(states):
    return [name for group, name in GROUPS.items() if group not in states]


def require(workspace):
    """(project, states) of the Tasks project, or 409 with what is missing."""
    project = project_of(workspace)
    if project is None:
        raise TeamosError(NOT_SET_UP, code="not_set_up", status=409)
    states = states_of(project)
    missing = missing_groups(states)
    if missing:
        raise TeamosError(
            f"The Tasks project, {project.name}, has no state in Plane's "
            + ", ".join(f'"{name}"' for name in missing)
            + " group: add one in the project's settings, under States, and tasks can be made again.",
            code="not_set_up",
            status=409,
        )
    return project, states


def label_of(task_type, project):
    """The Plane label that shows a task type in Plane's own lists: the project's label of the same name
    (in any case), made when there is none. Kept on the type, and renamed with it (task_types.py)."""
    label = None
    if task_type.label_id:
        label = Label.objects.filter(id=task_type.label_id, project=project).first()
    if label is None:
        label = Label.objects.filter(project=project, name__iexact=task_type.name).first()
    if label is None:
        label = Label.objects.create(
            project=project, workspace_id=project.workspace_id, name=task_type.name, color=LABEL_COLOUR
        )
    if task_type.label_id != label.id:
        task_type.label = label
        task_type.save(update_fields=["label", "updated_at"])
    return label


def plane_role_of(workspace, user):
    member = WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True).first()
    return member.role if member else None


def make_member(project, user):
    """Make someone a member of the Tasks project, as an admin of the workspace would: Plane assigns a work
    item only to its project's members, and asks a project role no lower than the workspace role. False,
    and nothing changed, for a guest of the workspace or of the project: the company decided that."""
    role = plane_role_of(project.workspace, user)
    if role is None or role < ROLE.MEMBER.value:
        return False
    now = ProjectMember.objects.filter(project=project, member=user, is_active=True).first()
    if now is not None:
        return now.role >= ROLE.MEMBER.value
    add_project_member(project, user, ROLE.ADMIN.value if role >= ROLE.ADMIN.value else ROLE.MEMBER.value)
    return True


def project_dict(project, states=None):
    if project is None:
        return None
    states = states if states is not None else states_of(project)
    return {
        "id": project.id,
        "name": project.name,
        "identifier": project.identifier,
        "missing": missing_groups(states),
    }


def listing(access):
    out = {"project": project_dict(project_of(access.workspace)), "can_set_up": access.is_admin}
    if access.is_admin:
        out["projects"] = [
            {"id": p.id, "name": p.name, "identifier": p.identifier}
            for p in Project.objects.filter(workspace=access.workspace, archived_at__isnull=True).order_by(
                Lower("name")
            )
        ]
    return out


def pick(access, body):
    from .system import system_user

    if not access.is_admin:
        raise TeamosError(ONLY_ADMINS, code="not_allowed", status=403)
    project_id = body.get("project_id") if isinstance(body, dict) else None
    project = Project.objects.filter(id=project_id, workspace=access.workspace, archived_at__isnull=True).first()
    if project is None:
        raise TeamosError(
            "The project chosen is not one of this workspace's (or it was archived): reload the page and choose again.",
            code="invalid",
            status=400,
            fields={"project_id": "Choose a project."},
        )
    with transaction.atomic():
        was = project_of(access.workspace)
        Setting.objects.update_or_create(
            workspace=access.workspace, key=KEY, defaults={"value": {"project_id": str(project.id)}}
        )
        have = set(ProjectMember.objects.filter(project=project, is_active=True).values_list("member_id", flat=True))
        added = 0
        for member in WorkspaceMember.objects.filter(
            workspace=access.workspace, is_active=True, role__gte=ROLE.MEMBER.value, member__is_bot=False
        ).select_related("member"):
            if member.member_id not in have and make_member(project, member.member):
                added += 1
        robot = system_user(access.workspace)
        if robot.id not in have:
            add_project_member(project, robot, ROLE.MEMBER.value)
        done = [f"added {added} member{'s' if added != 1 else ''} of the workspace to it"] if added else []
        if was is not None and was.id != project.id:
            done.insert(0, f"it was the {was.name} project, whose tasks stay there")
        access.record(
            "settings",
            "tasks_project_picked",
            "project",
            project.id,
            f"Made {project.name} the Tasks project" + (f": {'; '.join(done)}" if done else ""),
            before={"project": was.name} if was else None,
            after={"project": project.name, "members_added": added},
        )
    out = listing(access)
    out["done"] = done
    return out


class TasksProjectEndpoint(WorkspaceEndpoint):
    """GET, PUT /api/teamos/workspaces/<slug>/tasks/project/: which project the tasks are work items of."""

    def get(self, request, slug):
        return Response(listing(self.access), status=status.HTTP_200_OK)

    def put(self, request, slug):
        return Response(pick(self.access, request.data), status=status.HTTP_200_OK)
