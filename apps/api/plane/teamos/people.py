# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""People: who is in the company's org chart, in which role, and who their manager is.

Every member of the workspace reads the people in the chart and their profiles; whoever may edit the
org chart adds people and changes them. Adding or moving someone has a review step: the same request
with ?review=1 checks everything the save would check and answers where the person lands and who their
manager will be, and saves nothing. A save writes its audit row and the person's history row in one
transaction, and answers with the person's profile.

A person is added from the members of the workspace who are not in the chart yet: their Plane login is
linked to them at once, and their picture is that login's own profile picture in Plane.

Rebuilt from test-plane's org/orgchart.py (the people endpoints) and rolemap.py (preview_person).
"""

import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .models import Person, PersonHistory, Role
from .models.org import HistoryKind
from .permissions import workspace_today
from .plane import WorkspaceMember
from .rolemap import RoleMap
from .structure import body_of, id_in, invalid, name_in, rule
from .views import WorkspaceEndpoint

PERSON_NAME_LIMIT = 200


# ---- Plane's members ----------------------------------------------------------------------------
def name_of(user):
    """A member's name as Plane shows it: first and last name, else their display name."""
    return f"{user.first_name or ''} {user.last_name or ''}".strip() or user.display_name or user.email


def members_of(workspace):
    """{user id: the user} of the workspace's active human members (not the System user)."""
    rows = WorkspaceMember.objects.filter(
        workspace=workspace, is_active=True, member__is_active=True, member__is_bot=False
    ).select_related("member", "member__avatar_asset")
    return {row.member_id: row.member for row in rows}


# ---- reading the request ------------------------------------------------------------------------
def date_in(body, field):
    value = body.get(field)
    if value in (None, ""):
        return None
    try:
        return datetime.date.fromisoformat(str(value))
    except ValueError:
        raise invalid(field, f"{field} must be a date (YYYY-MM-DD), not {value!r}.") from None


def is_review(request):
    return request.query_params.get("review") == "1"


# ---- the answers --------------------------------------------------------------------------------
class People:
    """The chart of one workspace as the people pages show it, for one reader."""

    def __init__(self, access, rolemap=None):
        workspace = access.workspace
        self.access = access
        self.today = workspace_today(workspace)
        self.rolemap = rolemap or RoleMap.load(workspace.id, self.today)
        self.members = members_of(workspace)
        self.can_edit = access.can("can_edit_chart")
        me = next((p for p in self.rolemap.people.values() if p["user_id"] == access.user.id), None)
        self.me_id = me["id"] if me else None

    def status(self, person):
        if person["id"] in self.rolemap.active:
            return "active"
        return "upcoming" if self.rolemap.is_upcoming(person) else "left"

    def visible(self, person):
        """Everyone reads who is in the chart today; who is due to start, or has left, only those who
        may edit the chart (and the person themself)."""
        return self.status(person) == "active" or self.can_edit or person["id"] == self.me_id

    def manager_of(self, person):
        """Who they report to: today, or on the day they start."""
        if person["role_id"] not in self.rolemap.roles:
            return None
        return self.rolemap.resolve_holder(self.rolemap.reporting_role_id(person), exclude_id=person["id"])

    def view(self, person, full=True):
        rm = self.rolemap
        role = rm.roles.get(person["role_id"])
        department = rm.departments.get(role["department_id"]) if role else None
        user = self.members.get(person["user_id"])
        out = {
            "id": person["id"],
            "full_name": person["full_name"],
            "status": self.status(person),
            "role": {"id": role["id"], "name": role["name"]} if role else None,
            "department": {"id": department["id"], "name": department["name"]} if department else None,
            "image_url": user.avatar_url if user else None,
        }
        if not full:
            return out
        manager = self.manager_of(person)
        reporting = rm.reporting_role_id(person) if role else None
        own_view = self.can_edit or person["id"] == self.me_id
        return {
            **out,
            "level": {"id": role["level_id"], "name": rm.level_name(role["level_id"])} if role else None,
            "reporting_role": {"id": reporting, "name": rm.roles[reporting]["name"]} if reporting else None,
            "reports_to_role_id": person["reports_to_role_id"] if person["reports_to_role_id"] in rm.roles else None,
            "manager": self.view(manager, full=False) if manager else None,
            "start_date": person["start_date"],
            "end_date": person["end_date"],
            # Plane shows a member's email to workspace admins; we show it to whoever may edit the chart,
            # and to the person themself.
            "email": person["email"] if own_view else None,
            "login": name_of(user) if user else None,
        }

    def listing(self):
        rm = self.rolemap
        people = sorted(
            (p for p in rm.people.values() if self.visible(p)), key=lambda p: (p["full_name"] or "").lower()
        )
        out = {
            "can_edit": self.can_edit,
            "edit_refusal": self.access.refusal("can_edit_chart"),
            "today": self.today,
            "people": [self.view(p) for p in people],
        }
        if self.can_edit:
            rank = {level_id: level["rank"] for level_id, level in rm.levels.items()}
            roles = sorted(
                rm.roles.values(),
                key=lambda r: (
                    rm.departments[r["department_id"]]["name"].lower(),
                    rank[r["level_id"]],
                    r["name"].lower(),
                ),
            )
            out["roles"] = [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "department": {"id": r["department_id"], "name": rm.departments[r["department_id"]]["name"]},
                    "level": {"id": r["level_id"], "name": rm.level_name(r["level_id"]), "rank": rank[r["level_id"]]},
                    "reports_to_role_id": r["reports_to_role_id"] if r["reports_to_role_id"] in rm.roles else None,
                }
                for r in roles
            ]
            linked = {p["user_id"] for p in rm.people.values() if p["user_id"]}
            out["can_be_added"] = sorted(
                (
                    {"user_id": user.id, "name": name_of(user), "email": user.email, "image_url": user.avatar_url}
                    for user_id, user in self.members.items()
                    if user_id not in linked
                ),
                key=lambda m: m["name"].lower(),
            )
        return out

    def profile(self, person):
        rm = self.rolemap
        view = self.view(person)
        department_id = view["department"]["id"] if view["department"] else None
        team = rm.department_members(department_id) if department_id else []
        return {
            "can_edit": self.can_edit,
            "person": view,
            "department_path": rm.department_path(department_id) if department_id else [],
            "reports": [self.view(p, full=False) for p in sorted(rm.reports_of(person["id"]), key=by_name)],
            "team": [self.view(p, full=False) for p in sorted(team, key=by_name) if p["id"] != person["id"]],
        }


def by_name(person):
    return (person["full_name"] or "").lower()


# ---- the views ----------------------------------------------------------------------------------
class PeopleEndpoint(WorkspaceEndpoint):
    def editing(self):
        self.access.require("can_edit_chart")
        workspace = self.access.workspace
        return workspace, RoleMap.load(workspace.id, workspace_today(workspace))

    def person(self, rolemap, person_id):
        person = rolemap.people.get(person_id)
        if not person:
            raise invalid(None, "There is no such person in this workspace's chart.", "not_found", 404)
        return person

    def placing(self, body, rolemap, role_id, reports_to, person_id=None):
        """The review of where a person lands; a reporting role that says what the role map says is
        stored as none, so the person keeps following the role map."""
        preview = rule(rolemap.preview_person, role_id, reports_to, person_id)
        if reports_to == preview["default_reports_to_role_id"]:
            reports_to = None
        return preview, reports_to

    def history(self, workspace, person_id, kind, rolemap, role_id, reports_to, effective):
        role = rolemap.roles.get(role_id)
        department = rolemap.departments.get(role["department_id"]) if role else None
        PersonHistory.objects.create(
            workspace=workspace,
            person_id=person_id,
            kind=kind,
            role_id=role_id,
            reports_to_role_id=reports_to,
            role_name=role["name"] if role else None,
            department_name=department["name"] if department else None,
            effective_date=effective,
            applied_at=timezone.now(),
            changed_by=self.access.user,
        )

    def answer(self, person_id, status_code=status.HTTP_200_OK):
        people = People(self.access)
        return Response(people.profile(people.rolemap.people[person_id]), status=status_code)


class PeopleList(PeopleEndpoint):
    """GET .../people/: the people in the chart, and for an editor the roles and the members who can be
    added. POST .../people/: add a person. Body: user_id (a member not in the chart), full_name (their
    name in Plane when left out), role_id, reports_to_role_id (only to differ from the role map),
    start_date (today when left out). ?review=1 checks it and answers {"review": …}."""

    def get(self, request, slug):
        return Response(People(self.access).listing(), status=status.HTTP_200_OK)

    @transaction.atomic
    def post(self, request, slug):
        workspace, rolemap = self.editing()
        body = body_of(request)
        user_id = id_in(body, "user_id")
        if user_id is None:
            raise invalid("user_id", "Choose who to add: a member of the workspace who is not in the chart yet.")
        user = members_of(workspace).get(user_id)
        if user is None:
            raise invalid(
                "user_id",
                "That account is not a member of this workspace: invite them in Plane's workspace settings "
                "(Members) first, and add them once they have joined.",
            )
        already = next((p for p in rolemap.people.values() if p["user_id"] == user_id), None)
        if already:
            raise invalid(
                "user_id", f"{name_of(user)} is already in the chart, as {already['full_name']}.", "conflict", 409
            )
        name = name_in(body, "full_name", PERSON_NAME_LIMIT, "person") if body.get("full_name") else name_of(user)
        role_id = id_in(body, "role_id")
        if role_id is None:
            raise invalid("role_id", "Choose the person's role.")
        preview, reports_to = self.placing(body, rolemap, role_id, id_in(body, "reports_to_role_id"))
        start = date_in(body, "start_date") or rolemap.today
        if is_review(request):
            return Response({"review": {**preview, "starts_on": start if start > rolemap.today else None}})

        person = Person.objects.create(
            workspace=workspace,
            user_id=user_id,
            full_name=name,
            email=user.email,
            role_id=role_id,
            reports_to_role_id=reports_to,
            start_date=start,
        )
        self.history(workspace, person.id, HistoryKind.JOIN, rolemap, role_id, reports_to, start)
        manager = preview["manager"]
        self.access.record(
            "chart",
            "person_added",
            "person",
            person.id,
            f'Added {name} as "{preview["role"]["name"]}" in "{preview["department"]["name"]}", '
            + (f"manager {manager['full_name']}" if manager else "reporting to no one")
            + (f", starting on {start.isoformat()}" if start > rolemap.today else ""),
            after={"full_name": name, "role": preview["role"]["name"], "start_date": start.isoformat()},
        )
        return self.answer(person.id, status.HTTP_201_CREATED)


class PersonDetail(PeopleEndpoint):
    """GET .../people/<id>/: a person's profile. PATCH: change their name, role, reporting role or start
    date; a new role or reporting role is a move, and applies today. ?review=1 checks it and answers
    {"review": …}."""

    def get(self, request, slug, person_id):
        people = People(self.access)
        person = people.rolemap.people.get(person_id)
        if not person or not people.visible(person):
            raise invalid(None, "There is no such person in this workspace's chart.", "not_found", 404)
        return Response(people.profile(person), status=status.HTTP_200_OK)

    @transaction.atomic
    def patch(self, request, slug, person_id):
        workspace, rolemap = self.editing()
        person = self.person(rolemap, person_id)
        body = body_of(request)
        fields, notes = {}, []
        if "full_name" in body:
            fields["full_name"] = name_in(body, "full_name", PERSON_NAME_LIMIT, "person")
        if "start_date" in body:
            start = date_in(body, "start_date")
            if start is None:
                raise invalid("start_date", "Choose the person's start date.")
            if person["end_date"] and start > person["end_date"]:
                raise invalid("start_date", "The start date cannot be after the end date.")
            fields["start_date"] = start

        placing = "role_id" in body or "reports_to_role_id" in body
        role_id = id_in(body, "role_id") if "role_id" in body else person["role_id"]
        if role_id is None:
            raise invalid("role_id", "Choose the person's role.")
        if "reports_to_role_id" in body:
            reports_to = id_in(body, "reports_to_role_id")
        elif "role_id" in body:
            reports_to = None  # a new role follows the role map unless told otherwise
        else:
            reports_to = person["reports_to_role_id"]
        old_reports_to = person["reports_to_role_id"]
        old_role = rolemap.roles.get(person["role_id"])
        if old_role and old_reports_to == old_role["reports_to_role_id"]:
            old_reports_to = None
        preview = None
        if placing or is_review(request):
            preview, reports_to = self.placing(body, rolemap, role_id, reports_to, person["id"])
        moving = placing and (role_id != person["role_id"] or reports_to != old_reports_to)
        if is_review(request):
            return Response({"review": {**preview, "moving": moving}})

        if moving:
            fields["role_id"], fields["reports_to_role_id"] = role_id, reports_to
            self.history(workspace, person["id"], HistoryKind.MOVE, rolemap, role_id, reports_to, rolemap.today)
            moved = f'moved to "{preview["role"]["name"]}" in "{preview["department"]["name"]}"'
            if preview["manager"]:
                moved += f", manager {preview['manager']['full_name']}"
            notes.append(moved)
            # Someone who now holds the role no longer stands in for it.
            Role.objects.filter(id=role_id, acting_person_id=person["id"]).update(acting_person=None)
        if fields.get("full_name") not in (None, person["full_name"]):
            notes.append(f'renamed from "{person["full_name"]}"')
        if fields.get("start_date") not in (None, person["start_date"]):
            notes.append(f"start date changed to {fields['start_date'].isoformat()}")
        changed = {key: value for key, value in fields.items() if person.get(key) != value}
        if changed:
            Person.objects.filter(id=person["id"]).update(**changed, updated_at=timezone.now())
        if notes:
            text = {key: str(value) if value is not None else None for key, value in changed.items()}
            self.access.record(
                "chart",
                "person_changed",
                "person",
                person["id"],
                f"{fields.get('full_name', person['full_name'])}: " + "; ".join(notes),
                before={key: str(person[key]) if person[key] is not None else None for key in changed},
                after=text,
            )
        return self.answer(person["id"])
