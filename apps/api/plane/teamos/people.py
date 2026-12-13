# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""People: who is in the company's org chart, in which role, and who their manager is.

Every member of the workspace reads the people in the chart and their profiles; only the instance
admin (who alone edits the org chart) adds people and changes them. Adding or moving someone has a review
step: the same request with ?review=1 checks everything the save would check and answers where the person
lands and who their manager will be, and saves nothing. A save writes its audit row and the person's history row in one
transaction, and answers with the person's profile.

A move dated after today is kept as a planned move, and the scheduled job "apply planned moves" (jobs.py)
makes it on its day; an end date takes someone out of the chart from that day on, and clearing it brings
them back. Each is a row of the person's history, which their profile shows to them, to whoever is above
them in the chart, and to whoever may edit it.

A person is added from the members of the workspace who are not in the chart yet (parked logins), whose
login is linked to them at once, or with the email of someone invited to the workspace, whose login is
linked when they join (logins.py). Someone new is invited and placed in one save, from God mode's People
page (instance.py, which sends the same request with invite_role): the save sends them Plane's invitation
(invitations.send_new). Their picture is their login's own profile picture in Plane.

Rebuilt from test-plane's org/orgchart.py (the people endpoints, apply_due_changes and cancel-pending)
and rolemap.py (preview_person).
"""

import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import audit, invitations, jobs
from .logins import check_email, check_login, login_state, lower, members_of, name_of, waiting
from .models import Person, PersonHistory, Role
from .models.org import HistoryKind
from .permissions import workspace_today
from .plane import WorkspaceMember
from .rolemap import RoleMap, RuleError
from .structure import body_of, id_in, invalid, name_in, rule
from .views import WorkspaceEndpoint

PERSON_NAME_LIMIT = 200
HISTORY_KINDS = {"join": "Joined", "move": "Role change", "leave": "Leaves", "return": "Returned"}
# The review of someone whose role has been retired since they left: there is no place to show.
UNPLACED = {
    "role": None,
    "level": None,
    "department": None,
    "reports_to_role": None,
    "default_reports_to_role_id": None,
    "manager": None,
    "notes": ["Their role has been retired since they left, so they have no place in the chart."],
}


# ---- what a person can be given -----------------------------------------------------------------
def role_options(rm):
    """The roles a person can be given, by department, then level, then name."""
    rank = {level_id: level["rank"] for level_id, level in rm.levels.items()}
    roles = sorted(
        rm.roles.values(),
        key=lambda r: (rm.departments[r["department_id"]]["name"].lower(), rank[r["level_id"]], r["name"].lower()),
    )
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "department": {"id": r["department_id"], "name": rm.departments[r["department_id"]]["name"]},
            "level": {"id": r["level_id"], "name": rm.level_name(r["level_id"]), "rank": rank[r["level_id"]]},
            "reports_to_role_id": r["reports_to_role_id"] if r["reports_to_role_id"] in rm.roles else None,
            "is_active": not r.get("deactivated_at"),
        }
        for r in roles
    ]


def level_options(rm):
    """The levels, top first."""
    levels = sorted(rm.levels.values(), key=lambda level: level["rank"])
    return [{"id": level["id"], "name": level["name"], "rank": level["rank"]} for level in levels]


def department_options(rm):
    """The departments, each with its path from the top ("Operations › Claims"), in the order of their paths."""
    out = [{"id": d_id, "name": d["name"], "path": rm.department_path(d_id)} for d_id, d in rm.departments.items()]
    return sorted(out, key=lambda d: [part.lower() for part in d["path"]])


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
        self.can_edit = access.edits_chart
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

    def sees_history(self, person):
        """A person's history and planned move: for them, for whoever is above them in the chart, and
        for whoever may edit it."""
        if self.can_edit or person["id"] == self.me_id:
            return True
        seen, above = set(), self.manager_of(person)
        while above and above["id"] not in seen:
            if above["id"] == self.me_id:
                return True
            seen.add(above["id"])
            above = self.manager_of(above)
        return False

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
            "login_state": login_state(person, self.members),
            # For the Login field of the change dialog.
            "user_id": person["user_id"] if self.can_edit else None,
            "link_by_email": person["link_by_email"] if self.can_edit else None,
        }

    def listing(self):
        rm = self.rolemap
        people = sorted(
            (p for p in rm.people.values() if self.visible(p)), key=lambda p: (p["full_name"] or "").lower()
        )
        out = {
            "can_edit": self.can_edit,
            "edit_refusal": self.access.chart_refusal(),
            "today": self.today,
            # Who reads it, in the chart or not (a parked login, or a workspace admin outside the chart).
            "me_id": self.me_id,
            "people": [self.view(p) for p in people],
        }
        if self.can_edit:
            out["roles"] = role_options(rm)
            linked = {p["user_id"] for p in rm.people.values() if p["user_id"]}
            people_by_id = rm.people
            out["planned_moves"] = [
                {**move_view(row), "full_name": people_by_id[row.person_id]["full_name"]}
                for row in pending_moves(self.access.workspace)
                if row.person_id in people_by_id
            ]
            out["can_be_added"] = sorted(
                (
                    {"user_id": user.id, "name": name_of(user), "email": user.email, "image_url": user.avatar_url}
                    for user_id, user in self.members.items()
                    if user_id not in linked
                ),
                key=lambda m: m["name"].lower(),
            )
            out["invited"] = waiting(self.access.workspace, rm, self.members)
        return out

    def chart(self):
        """My chart: everyone in the chart today with their manager and level, the departments with their
        path and who leads them, and the reader's own place (me_id: null when they are not in it today)."""
        rm = self.rolemap
        managers = rm.managers()
        rank = {level_id: level["rank"] for level_id, level in rm.levels.items()}
        people = []
        for person in sorted(rm.active.values(), key=by_name):
            level_id = rm.roles[person["role_id"]]["level_id"]
            people.append(
                {
                    **self.view(person, full=False),
                    "level": {"id": level_id, "name": rm.level_name(level_id), "rank": rank.get(level_id)},
                    "manager_id": managers.get(person["id"]),
                }
            )
        return {
            "today": self.today,
            "can_edit": self.can_edit,
            "me_id": self.me_id if self.me_id in rm.active else None,
            "people": people,
            "departments": [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "path": rm.department_path(d["id"]),
                    "lead_person_id": (rm.department_lead(d["id"]) or {}).get("id"),
                }
                for d in sorted(rm.departments.values(), key=lambda d: d["name"].lower())
            ],
        }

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
            **self.history_part(person),
        }

    def line(self, person):
        """A person's reporting line: the roles above them, nearest first up to the top, each with who
        holds it today (chain), and the people who report to them directly (direct_reports). The chain
        starts at the role they report to: their own reporting role when they have one, else their role's."""
        rm = self.rolemap
        reporting = rm.reporting_role_id(person) if person["role_id"] in rm.roles else None
        chain = []
        for role in rm.line_from(reporting):
            department = rm.departments[role["department_id"]]
            acting = rm.active.get(role["acting_person_id"])
            chain.append(
                {
                    "role": {"id": role["id"], "name": role["name"]},
                    "level": {
                        "id": role["level_id"],
                        "name": rm.level_name(role["level_id"]),
                        "rank": rm.rank(role["id"]),
                    },
                    "department": {"id": department["id"], "name": department["name"]},
                    "holders": [self.view(p, full=False) for p in rm.holders(role["id"])],
                    "acting_person": self.view(acting, full=False) if acting else None,
                }
            )
        manager = self.manager_of(person)
        return {
            "person": self.view(person, full=False),
            "manager": self.view(manager, full=False) if manager else None,
            "chain": chain,
            "direct_reports": [self.view(p, full=False) for p in sorted(rm.reports_of(person["id"]), key=by_name)],
        }

    def history_part(self, person):
        if not self.sees_history(person):
            return {"history": None, "planned_move": None}
        planned = pending_moves(self.access.workspace).filter(person_id=person["id"]).last()
        return {
            "history": history_of(person["id"], self.today),
            "planned_move": move_view(planned) if planned else None,
        }


def by_name(person):
    return (person["full_name"] or "").lower()


def current_place(rolemap, person):
    """The review of where someone is now, or None when their role has been retired. A reporting role of
    their own that the chart no longer allows is left out, rather than refusing a change that does not
    touch it."""
    if person["role_id"] not in rolemap.roles:
        return None
    try:
        return rolemap.preview_person(person["role_id"], person["reports_to_role_id"], person["id"])
    except RuleError:
        return rolemap.preview_person(person["role_id"], None, person["id"])


def pending_moves(workspace):
    """The planned moves of a workspace that have not been made or cancelled, by date."""
    return PersonHistory.objects.filter(
        workspace=workspace, kind=HistoryKind.MOVE, applied_at__isnull=True, cancelled_at__isnull=True
    ).order_by("effective_date", "created_at")


def move_view(row):
    return {
        "id": row.id,
        "person_id": row.person_id,
        "role_name": row.role_name,
        "department_name": row.department_name,
        "effective_date": row.effective_date,
    }


def history_state(row, today):
    """cancelled; planned (a move not made yet, or a leaving date still to come); or done."""
    if row.cancelled_at:
        return "cancelled"
    return "planned" if row.applied_at is None or row.effective_date > today else "done"


def history_of(person_id, today):
    rows = PersonHistory.objects.filter(person_id=person_id).select_related("changed_by")
    return [
        {
            "id": row.id,
            "kind": row.kind,
            "change": HISTORY_KINDS.get(row.kind, row.kind),
            "role_name": row.role_name,
            "department_name": row.department_name,
            "effective_date": row.effective_date,
            "state": history_state(row, today),
            "changed_by": name_of(row.changed_by) if row.changed_by else audit.SYSTEM,
        }
        for row in rows.order_by("-effective_date", "-created_at")
    ]


@jobs.job("apply planned moves")
def apply_planned_moves(workspace, today):
    """Make the planned moves whose day has come, oldest first. A move to a role that has been retired
    since, or of someone who has left by then, is cancelled instead, with the reason in the audit trail.
    Returns how many were made."""
    made = 0
    for row in pending_moves(workspace).filter(effective_date__lte=today).select_related("person", "role"):
        person = row.person
        reason = None
        if row.role is None or row.role.retired_at is not None:
            reason = f'the role "{row.role_name}" has been retired'
        elif person.end_date is not None and person.end_date <= row.effective_date:
            reason = f"they left on {person.end_date.isoformat()}"
        if reason:
            PersonHistory.objects.filter(id=row.id).update(cancelled_at=timezone.now())
            audit.record(
                workspace,
                None,
                "chart",
                "move_cancelled",
                "person",
                person.id,
                f"Cancelled the planned role change of {person.full_name}: {reason}",
            )
            continue
        before = {"role_id": person.role_id, "reports_to_role_id": person.reports_to_role_id}
        Person.objects.filter(id=person.id).update(
            role_id=row.role_id, reports_to_role_id=row.reports_to_role_id, updated_at=timezone.now()
        )
        PersonHistory.objects.filter(id=row.id).update(applied_at=timezone.now())
        Role.objects.filter(id=row.role_id, acting_person_id=person.id).update(acting_person=None)
        audit.record(
            workspace,
            None,
            "chart",
            "move_applied",
            "person",
            person.id,
            f'Planned role change of {person.full_name} took effect: "{row.role_name}" in "{row.department_name}"',
            before=before,
            after={"role_id": row.role_id, "reports_to_role_id": row.reports_to_role_id},
        )
        made += 1
    return made


# ---- the views ----------------------------------------------------------------------------------
# What a workspace admin may send when they only give someone a role (AXX-92): no reporting line of their own and
# no start date, which change the chart and stay the instance admin's.
ASSIGNING_FIELDS = {"user_id", "email", "full_name", "role_id", "invite_role", "reports_to_role_id"}


def only_assigning(body, allowed=ASSIGNING_FIELDS):
    """The body gives a role and nothing an editor of the chart alone may change."""
    return set(body) <= allowed and body.get("reports_to_role_id") in (None, "")


class PeopleEndpoint(WorkspaceEndpoint):
    def editing(self, assigning=False):
        """The workspace and its role map, once the user may change them: the instance admin; or, when the
        change only gives someone a role (assigning), an admin of the workspace too."""
        if assigning:
            self.access.require_designation_assigner()
        else:
            self.access.require_chart_editor()
        workspace = self.access.workspace
        return workspace, RoleMap.load(workspace.id, workspace_today(workspace))

    def person(self, rolemap, person_id):
        person = rolemap.people.get(person_id)
        if not person:
            raise invalid(None, "There is no such person in this workspace's chart.", "not_found", 404)
        return person

    def placing(self, body, rolemap, role_id, reports_to, person_id=None, current_role_id=None):
        """The review of where a person lands; a reporting role that says what the role map says is
        stored as none, so the person keeps following the role map. A deactivated role is refused unless
        they already hold it (current_role_id)."""
        rule(rolemap.check_assignable, role_id, current_role_id)
        preview = rule(rolemap.preview_person, role_id, reports_to, person_id)
        if reports_to == preview["default_reports_to_role_id"]:
            reports_to = None
        return preview, reports_to

    def history(self, workspace, person_id, kind, rolemap, role_id, reports_to, effective, applied=True):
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
            applied_at=timezone.now() if applied else None,
            changed_by=self.access.user,
        )

    def answer(self, person_id, status_code=status.HTTP_200_OK):
        people = People(self.access)
        return Response(people.profile(people.rolemap.people[person_id]), status=status_code)


class PeopleList(PeopleEndpoint):
    """GET .../people/: the people in the chart, and for an editor the roles and the members who can be
    added (can_be_added: the parked logins; invited: the invitations nobody in the chart has). POST
    .../people/: add a person. Body:
    user_id (a member not in the chart) or email (a member's, or that of someone invited; with invite_role,
    Plane's role for someone new, the save invites them too: God mode's People page sends it, and only a
    workspace admin may), full_name (a member's name in Plane when left out), role_id, reports_to_role_id
    (only to differ from the role map), start_date (today when left out). ?review=1 checks it and answers
    {"review": …}."""

    def get(self, request, slug):
        return Response(People(self.access).listing(), status=status.HTTP_200_OK)

    @transaction.atomic
    def post(self, request, slug):
        body = body_of(request)
        workspace, rolemap = self.editing(assigning=only_assigning(body))
        members = members_of(workspace)
        user_id = id_in(body, "user_id")
        invite = None
        if user_id is not None:
            user = check_login(rolemap, user_id, members=members)
            email, _ = check_email(workspace, rolemap, user.email, members=members)
        elif body.get("invite_role") is not None:
            # Someone new: invited in this save, and their login linked when they join.
            invite = invitations.check_new(workspace, request.user, body.get("email"), body.get("invite_role"))
            email, user = check_email(workspace, rolemap, invite[0], members=members, inviting=True)
        elif body.get("email"):
            email, user = check_email(workspace, rolemap, body.get("email"), members=members)
            if user is not None:
                # The address of a member: theirs is the login.
                check_login(rolemap, user.id, members=members)
        else:
            raise invalid(
                "user_id",
                "Choose who to add: a member of the workspace who is not in the chart yet, or someone invited to it.",
            )
        if user is not None and not body.get("full_name"):
            name = name_of(user)
        else:
            name = name_in(body, "full_name", PERSON_NAME_LIMIT, "person")
        role_id = id_in(body, "role_id")
        if role_id is None:
            raise invalid("role_id", "Choose the person's role.")
        preview, reports_to = self.placing(body, rolemap, role_id, id_in(body, "reports_to_role_id"))
        start = date_in(body, "start_date") or rolemap.today
        if is_review(request):
            return Response(
                {
                    "review": {
                        **preview,
                        "starts_on": start if start > rolemap.today else None,
                        "email": email,
                        "login": name_of(user) if user else None,
                        "invitation": (
                            {
                                "email": email,
                                "access": invitations.ACCESS[invite[1]],
                                "valid_days": invitations.VALID_DAYS,
                            }
                            if invite
                            else None
                        ),
                    }
                }
            )

        if invite:
            invitations.send_new(workspace, request, *invite)

        person = Person.objects.create(
            workspace=workspace,
            user=user,
            full_name=name,
            email=email,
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
            + (f", starting on {start.isoformat()}" if start > rolemap.today else "")
            + (f"; invited {email} as {invitations.ACCESS[invite[1]]}" if invite else "")
            + ("" if user else f"; their login is linked when {email} joins the workspace"),
            after={"full_name": name, "role": preview["role"]["name"], "start_date": start.isoformat(), "email": email},
        )
        return self.answer(person.id, status.HTTP_201_CREATED)


class PersonDetail(PeopleEndpoint):
    """GET .../people/<id>/: a person's profile. PATCH: change their name, email, login (user_id; null
    takes it off, and it is not linked again by email), start date, role, reporting role (with
    effective_date: a later date keeps it as a planned move) or end date (null brings them back).
    ?review=1 checks it and answers {"review": …}."""

    def get(self, request, slug, person_id):
        people = People(self.access)
        person = people.rolemap.people.get(person_id)
        if not person or not people.visible(person):
            raise invalid(None, "There is no such person in this workspace's chart.", "not_found", 404)
        return Response(people.profile(person), status=status.HTTP_200_OK)

    @transaction.atomic
    def patch(self, request, slug, person_id):
        body = body_of(request)
        workspace, rolemap = self.editing(assigning=only_assigning(body, {"role_id"}))
        today = rolemap.today
        person = self.person(rolemap, person_id)
        fields, notes = {}, []
        if "full_name" in body:
            fields["full_name"] = name_in(body, "full_name", PERSON_NAME_LIMIT, "person")
        start = person["start_date"]
        if "start_date" in body:
            start = date_in(body, "start_date")
            if start is None:
                raise invalid("start_date", "Choose the person's start date.")
            fields["start_date"] = start
        members = members_of(workspace)
        if "email" in body:
            given = (body.get("email") or "").strip()
            if lower(given) != lower(person["email"]):
                given, _ = check_email(workspace, rolemap, given, person["id"], members)
                # A new address is a new question: the login that joins with it is linked again.
                fields["link_by_email"] = True
            elif not given:
                raise invalid(
                    "email", "Type the person's email: that of a member of the workspace, or of someone invited to it."
                )
            fields["email"] = given
        if "user_id" in body:
            user_id = id_in(body, "user_id")
            if user_id is not None:
                check_login(rolemap, user_id, person["id"], members)
            elif person["user_id"] is not None:
                # Taken off by hand: it must stay off, or the next read would link it again by email.
                fields["link_by_email"] = False
            fields["user_id"] = user_id
        end_changed = "end_date" in body
        end = date_in(body, "end_date") if end_changed else person["end_date"]
        end_changed = end_changed and end != person["end_date"]
        if end is not None and end < start:
            raise invalid("end_date" if end_changed else "start_date", "The end date cannot be before the start date.")
        login = fields.get("user_id", person["user_id"])
        old_end = person["end_date"]
        if end_changed and old_end is not None and old_end <= today and (end is None or end > today):
            member = WorkspaceMember.objects.filter(workspace=workspace, member_id=login, is_active=True)
            if login is not None and not member.exists():
                raise invalid(
                    "end_date",
                    f"{person['full_name']}'s login is no longer a member of the workspace: invite them again, "
                    "or take the login off, to bring them back.",
                )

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
        if placing:
            preview, reports_to = self.placing(body, rolemap, role_id, reports_to, person["id"], person["role_id"])
        else:
            preview = current_place(rolemap, person)
            if preview is None and end_changed and (end is None or end > today):
                raise invalid(
                    "role_id",
                    f"{person['full_name']}'s role has been retired since they left: give them a role to bring "
                    "them back.",
                )
        moving = placing and (role_id != person["role_id"] or reports_to != old_reports_to)
        effective = date_in(body, "effective_date") or today
        if is_review(request):
            return Response(
                {
                    "review": {
                        **(preview or UNPLACED),
                        "moving": moving,
                        "effective_date": effective,
                        "applies_now": effective <= today,
                        "end_date": end,
                    }
                }
            )

        if moving:
            role_name, department = preview["role"]["name"], preview["department"]["name"]
            if effective > today:
                cancelled = pending_moves(workspace).filter(person_id=person["id"]).update(cancelled_at=timezone.now())
                self.history(workspace, person["id"], HistoryKind.MOVE, rolemap, role_id, reports_to, effective, False)
                notes.append(
                    f'role change to "{role_name}" in "{department}" planned for {effective.isoformat()}'
                    + ("; the earlier planned change is cancelled" if cancelled else "")
                )
            else:
                fields["role_id"], fields["reports_to_role_id"] = role_id, reports_to
                self.history(workspace, person["id"], HistoryKind.MOVE, rolemap, role_id, reports_to, effective)
                moved = f'moved to "{role_name}" in "{department}"'
                if preview["manager"]:
                    moved += f", manager {preview['manager']['full_name']}"
                notes.append(moved)
                # Someone who now holds the role no longer stands in for it.
                Role.objects.filter(id=role_id, acting_person_id=person["id"]).update(acting_person=None)
        if end_changed:
            fields["end_date"] = end
            returning = old_end is not None and old_end <= today and (end is None or end > today)
            if old_end is not None and not returning:
                # A leaving date that had not come yet, or a past one corrected: the earlier one is withdrawn.
                PersonHistory.objects.filter(
                    person_id=person["id"], kind=HistoryKind.LEAVE, effective_date=old_end, cancelled_at__isnull=True
                ).update(cancelled_at=timezone.now())
            place = (
                fields.get("role_id", person["role_id"]),
                fields.get("reports_to_role_id", person["reports_to_role_id"]),
            )
            if returning:
                self.history(workspace, person["id"], HistoryKind.RETURN, rolemap, *place, today)
            if end is not None:
                self.history(workspace, person["id"], HistoryKind.LEAVE, rolemap, *place, end)
            notes.append(f"end date set to {end.isoformat()}" if end else "end date cleared")
            if end is not None:
                # A planned move on or after the day they leave would never happen.
                late = pending_moves(workspace).filter(person_id=person["id"], effective_date__gte=end)
                if late.update(cancelled_at=timezone.now()):
                    notes.append("the planned role change after it is cancelled")
                if end <= today:
                    Role.objects.filter(acting_person_id=person["id"]).update(acting_person=None)
        if fields.get("full_name") not in (None, person["full_name"]):
            notes.append(f'renamed from "{person["full_name"]}"')
        if fields.get("start_date") not in (None, person["start_date"]):
            notes.append(f"start date changed to {fields['start_date'].isoformat()}")
        if fields.get("email") not in (None, person["email"]):
            notes.append(f"email changed to {fields['email']}")
        if "user_id" in fields and fields["user_id"] != person["user_id"]:
            if fields["user_id"]:
                notes.append(f"login linked: {name_of(members[fields['user_id']])}")
            else:
                notes.append("login taken off (it is not linked again by email)")
        changed = {key: value for key, value in fields.items() if person.get(key) != value}
        if changed:
            Person.objects.filter(id=person["id"]).update(**changed, updated_at=timezone.now())
        if notes:

            def text(value):
                return str(value) if value is not None else None

            self.access.record(
                "chart",
                "person_changed",
                "person",
                person["id"],
                f"{fields.get('full_name', person['full_name'])}: " + "; ".join(notes),
                before={key: text(person[key]) for key in changed},
                after={key: text(value) for key, value in changed.items()},
            )
        return self.answer(person["id"])


class PersonLine(PeopleEndpoint):
    """GET .../people/<id>/line/: the person's reporting line (People.line): the chain of roles above
    them with who holds each, and their direct reports. Every member reads it, for whoever they may see."""

    def get(self, request, slug, person_id):
        people = People(self.access)
        person = people.rolemap.people.get(person_id)
        if not person or not people.visible(person):
            raise invalid(None, "There is no such person in this workspace's chart.", "not_found", 404)
        return Response(people.line(person), status=status.HTTP_200_OK)


class Chart(PeopleEndpoint):
    """GET .../chart/: the org chart of today, for My chart (People.chart). Every member reads it."""

    def get(self, request, slug):
        return Response(People(self.access).chart(), status=status.HTTP_200_OK)


class PlannedMove(PeopleEndpoint):
    """DELETE .../people/<id>/planned-move/: cancel the person's planned role change."""

    @transaction.atomic
    def delete(self, request, slug, person_id):
        workspace, rolemap = self.editing()
        person = self.person(rolemap, person_id)
        planned = pending_moves(workspace).filter(person_id=person["id"])
        planned_row = planned.last()
        if planned_row is None:
            raise invalid(None, f"{person['full_name']} has no planned role change to cancel.", "not_found", 404)
        planned.update(cancelled_at=timezone.now())
        self.access.record(
            "chart",
            "move_cancelled",
            "person",
            person["id"],
            f'Cancelled the planned role change of {person["full_name"]} to "{planned_row.role_name}" '
            f"on {planned_row.effective_date.isoformat()}",
        )
        return self.answer(person["id"])
