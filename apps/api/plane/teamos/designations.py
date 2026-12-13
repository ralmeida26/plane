# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Designations on Plane's Members settings page: each member's role in the org chart (their job title), and
giving a member one.

Every member of the workspace reads them. The super user (the instance admin) and the workspace's admins give a
member a role, or change it (AXX-92): a member who is not in the chart yet joins it today in that role, following
the role map; one who is moves to it today. Their own reporting line, start dates and planned moves stay the
instance admin's, on the People page. A deactivated role is given to nobody new. Each change writes the person's
history row (with who made it) and its audit row, as the People page does.
"""

from django.db import transaction
from rest_framework import status
from rest_framework.response import Response

from .logins import check_email, check_login, members_of, name_of
from .models import Person, Role
from .models.org import HistoryKind
from .people import PeopleEndpoint
from .permissions import workspace_today
from .rolemap import RoleMap
from .structure import body_of, id_in, invalid
from .views import WorkspaceEndpoint


def designations_of(access, rolemap):
    """{"can_assign", "assign_refusal", "roles", "members"} for the Members page. members: {user id: their
    role today}; a member who is not in the chart today is left out."""
    rank = {level_id: level["rank"] for level_id, level in rolemap.levels.items()}
    roles = sorted(
        rolemap.roles.values(),
        key=lambda r: (rolemap.departments[r["department_id"]]["name"].lower(), rank[r["level_id"]], r["name"].lower()),
    )
    members = {}
    for person in rolemap.active.values():
        if person["user_id"] is None:
            continue
        role = rolemap.roles[person["role_id"]]
        members[str(person["user_id"])] = {
            "person_id": person["id"],
            "role_id": role["id"],
            "role_name": role["name"],
            "department_name": rolemap.departments[role["department_id"]]["name"],
        }
    return {
        "can_assign": access.assigns_designations,
        "assign_refusal": access.designation_refusal(),
        "roles": [
            {
                "id": r["id"],
                "name": r["name"],
                "department_name": rolemap.departments[r["department_id"]]["name"],
                "is_active": not r.get("deactivated_at"),
                "member_count": len(rolemap.holders(r["id"])),
            }
            for r in roles
        ],
        "members": members,
    }


class Designations(WorkspaceEndpoint):
    """GET .../designations/: each member's role in the chart, and the roles that can be given."""

    def get(self, request, slug):
        return Response(designations_of(self.access, self.access.rolemap), status=status.HTTP_200_OK)


class MemberDesignation(PeopleEndpoint):
    """POST .../designations/members/<user id>/: give the member a role. Body: role_id."""

    @transaction.atomic
    def post(self, request, slug, user_id):
        workspace, rolemap = self.editing(assigning=True)
        role_id = id_in(body_of(request), "role_id", required=True)
        members = members_of(workspace)
        user = members.get(user_id)
        if user is None:
            raise invalid("user_id", "That account is not an active member of this workspace.", "not_found", 404)
        linked = next((p for p in rolemap.people.values() if p["user_id"] == user_id), None)
        if linked is not None and linked["id"] not in rolemap.active:
            raise invalid(
                "user_id",
                f"{linked['full_name']} is in the org chart but not today (due to start, or has left): ask the "
                "instance admin to change them on the People page.",
                "conflict",
                409,
            )
        if linked is None:
            check_login(rolemap, user_id, members=members)
            email, _ = check_email(workspace, rolemap, user.email, members=members)
            preview, _ = self.placing({}, rolemap, role_id, None)
            person = Person.objects.create(
                workspace=workspace,
                user=user,
                full_name=name_of(user),
                email=email,
                role_id=role_id,
                start_date=rolemap.today,
            )
            self.history(workspace, person.id, HistoryKind.JOIN, rolemap, role_id, None, rolemap.today)
            self.access.record(
                "chart",
                "person_added",
                "person",
                person.id,
                f'Gave {person.full_name} the role "{preview["role"]["name"]}" in "{preview["department"]["name"]}" '
                "from the Members page",
                after={"full_name": person.full_name, "role": preview["role"]["name"]},
            )
        elif role_id != linked["role_id"]:
            preview, _ = self.placing({}, rolemap, role_id, None, linked["id"], linked["role_id"])
            old = rolemap.roles[linked["role_id"]]["name"]
            Person.objects.filter(id=linked["id"]).update(role_id=role_id, reports_to_role_id=None)
            self.history(workspace, linked["id"], HistoryKind.MOVE, rolemap, role_id, None, rolemap.today)
            # Someone who now holds the role no longer stands in for it.
            Role.objects.filter(id=role_id, acting_person_id=linked["id"]).update(acting_person=None)
            self.access.record(
                "chart",
                "person_changed",
                "person",
                linked["id"],
                f'{linked["full_name"]}: role changed from "{old}" to "{preview["role"]["name"]}" '
                "from the Members page",
                before={"role_id": str(linked["role_id"])},
                after={"role_id": str(role_id)},
            )
        rolemap = RoleMap.load(workspace.id, workspace_today(workspace))
        return Response(designations_of(self.access, rolemap), status=status.HTTP_200_OK)
