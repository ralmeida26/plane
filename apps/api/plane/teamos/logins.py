# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Logins: the link between a person in the org chart and their Plane account.

Invite first. A person is added with the email of a member of the workspace, or of someone invited to
it (Plane's workspace settings, Members) who has not joined yet. A member's login is linked at once;
an invited person's login is linked when they join with that email. A member no person is linked to is
a parked login: they can sign in to Plane but have no place in the chart, and an editor adds them, or
links their login to a person who has none.

A login that leaves the workspace (a workspace admin removed it, or it left) takes the person it is
linked to out of the chart that day: an end date, a "leave" row of their history, no acting role and
no planned move. Their record, history and login stay, so they can come back once their login is a
member again. Once it is, they are back in the role they had (bring_back): at once when a workspace admin
reactivates the login (members.reactivate), else at the next sync.

Plane adds members in several ways that send no signal (bulk_create, update()), so nothing here waits
for one: sync() looks at the members as they are, before every read of the chart (Access.of) and in
every pass of the scheduled jobs ("sync logins"). What it changes it writes to the audit trail as the
System user.

Rebuilt from test-plane's org/orgchart.py (link_logins, check_login, require_invited,
login_left_workspace) and org/members.py.
"""

from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from . import audit, invitations, jobs
from .models import Person, PersonHistory, Role
from .models.org import HistoryKind
from .plane import WorkspaceMember, WorkspaceMemberInvite
from .structure import invalid

EMAIL_LIMIT = 254
INVITE_FIRST = "Invite people in Plane's workspace settings (Members) first."


# ---- Plane's members and invitations ------------------------------------------------------------
def name_of(user):
    """A member's name as Plane shows it: first and last name, else their display name."""
    return f"{user.first_name or ''} {user.last_name or ''}".strip() or user.display_name or user.email


def members_of(workspace):
    """{user id: the user} of the workspace's active human members (not the System user)."""
    rows = WorkspaceMember.objects.filter(
        workspace=workspace, is_active=True, member__is_active=True, member__is_bot=False
    ).select_related("member", "member__avatar_asset")
    return {row.member_id: row.member for row in rows}


def lower(email):
    return (email or "").strip().lower()


def invitations_of(workspace):
    """{email, lower-cased: when it was sent} of the workspace's invitations that have not expired (an
    expired one can no longer be accepted), newest first. Plane deletes an invitation once its person has
    joined; one accepted by someone who has not signed up yet stays."""
    out = {}
    for email, sent in (
        invitations.live(WorkspaceMemberInvite.objects.filter(workspace=workspace))
        .order_by("-created_at")
        .values_list("email", "created_at")
    ):
        out.setdefault(lower(email), sent)
    return out


def carrying(rolemap):
    """{email, lower-cased: person} of the people who have not left."""
    return {
        lower(p["email"]): p
        for p in rolemap.people.values()
        if p["email"] and (p["end_date"] is None or p["end_date"] > rolemap.today)
    }


def waiting(workspace, rolemap, members):
    """The invitations nobody has answered for the chart yet: not a member's address, and not the email of
    a person who has not left. Newest first."""
    taken = {lower(user.email) for user in members.values()} | set(carrying(rolemap))
    return [
        {"email": email, "sent_at": sent} for email, sent in invitations_of(workspace).items() if email not in taken
    ]


# ---- the rules ----------------------------------------------------------------------------------
def check_email(workspace, rolemap, email, person_id=None, members=None, inviting=False):
    """Invite first: a person's email is that of a member of the workspace or of an invitation, and no
    other person who has not left has it. Returns (the email as given, trimmed; the member with it, or None).
    inviting: the address is invited in the same save (invitations.check_new), so it need not be yet."""
    email = (email or "").strip()
    if not email:
        raise invalid(
            "email", "Type the person's email: that of a member of the workspace, or of someone invited to it."
        )
    if len(email) > EMAIL_LIMIT or "@" not in email:
        raise invalid("email", f"{email!r} is not an email address.")
    members = members_of(workspace) if members is None else members
    member = next((user for user in members.values() if lower(user.email) == lower(email)), None)
    if member is None and not inviting and lower(email) not in invitations_of(workspace):
        raise invalid(
            "email",
            f"Invite {email} to the workspace first, in Plane's workspace settings (Members): only a member, or "
            "someone invited, can be in the chart.",
        )
    other = carrying(rolemap).get(lower(email))
    if other and other["id"] != person_id:
        raise invalid("email", f"{other['full_name']} already has the email {email} in the chart.", "conflict", 409)
    return email, member


def check_login(rolemap, user_id, person_id=None, members=None):
    """A login is linked to one person at most, and is a member of the workspace. Returns the user."""
    user = members.get(user_id)
    if user is None:
        raise invalid(
            "user_id",
            "That account is not a member of this workspace: invite them in Plane's workspace settings "
            "(Members) first, and link them once they have joined.",
        )
    other = next((p for p in rolemap.people.values() if p["user_id"] == user_id and p["id"] != person_id), None)
    if other:
        raise invalid("user_id", f"{name_of(user)} is already in the chart, as {other['full_name']}.", "conflict", 409)
    return user


def login_state(person, members):
    """linked: their login is a member; gone: it is no longer one; waiting: the member who joins with their
    email is linked to them; none: they have no login, and one is not linked by email."""
    if person["user_id"]:
        return "linked" if person["user_id"] in members else "gone"
    return "waiting" if person["email"] and person.get("link_by_email", True) else "none"


# ---- keeping the chart in step with the members -------------------------------------------------
def not_left(today):
    return Q(end_date__isnull=True) | Q(end_date__gt=today)


def sync(workspace, today):
    """Link the logins that joined, take out of the chart the people whose login left, and bring back those
    whose login is a member again (however it came back: reactivated, or invited again). Returns how
    many people it changed. Two cheap queries when there is nothing to do, as on almost every read."""
    return link_joined(workspace, today) + end_departed(workspace, today) + return_rejoined(workspace, today)


def link_joined(workspace, today):
    """Link a login to the person who has its email: a person with no login, who has not left, and whose
    login was not taken off by hand (link_by_email); a login that is an active member and is linked to
    nobody. Two people with the same email are left to an editor: nothing says which of them it is."""
    unlinked = list(
        Person.objects.filter(workspace=workspace, user__isnull=True, link_by_email=True, email__isnull=False)
        .exclude(email="")
        .filter(not_left(today))
    )
    if not unlinked:
        return 0
    by_email = {}
    for person in unlinked:
        by_email.setdefault(lower(person.email), []).append(person)
    taken = set(Person.objects.filter(workspace=workspace, user__isnull=False).values_list("user_id", flat=True))
    linked = 0
    for user in members_of(workspace).values():
        people = by_email.get(lower(user.email), [])
        if len(people) != 1 or user.id in taken:
            continue
        person = people[0]
        try:
            with transaction.atomic():
                if not Person.objects.filter(id=person.id, user__isnull=True).update(
                    user=user, updated_at=timezone.now()
                ):
                    continue  # linked meanwhile, by another request
                audit.record(
                    workspace,
                    None,
                    "chart",
                    "login_linked",
                    "person",
                    person.id,
                    f"{person.full_name}: login linked ({user.email} joined the workspace and is the email on "
                    "their record)",
                    before={"user_id": None},
                    after={"user_id": user.id},
                )
                linked += 1
        except IntegrityError:
            continue  # the login was linked to someone else meanwhile
    return linked


def end_departed(workspace, today):
    """Take out of the chart, from today, each person whose login is no longer an active member of the
    workspace. Someone who has not started yet ends on their start date, since an end date is never
    before it. Someone who has left already, or leaves by then, is left as they are."""
    members = WorkspaceMember.objects.filter(workspace=workspace, is_active=True).values("member_id")
    gone = (
        Person.objects.filter(workspace=workspace, user__isnull=False)
        .filter(not_left(today))
        .exclude(user_id__in=members)
        .select_related("role__department")
    )
    ended = 0
    for person in gone:
        end = max(today, person.start_date)
        if person.end_date is not None and person.end_date <= end:
            continue
        now = timezone.now()
        with transaction.atomic():
            if person.end_date is not None:
                # A leaving date still to come gives way to this one.
                PersonHistory.objects.filter(
                    person=person, kind=HistoryKind.LEAVE, effective_date=person.end_date, cancelled_at__isnull=True
                ).update(cancelled_at=now)
            Person.objects.filter(id=person.id).update(end_date=end, updated_at=now)
            PersonHistory.objects.create(
                workspace=workspace,
                person=person,
                kind=HistoryKind.LEAVE,
                role=person.role,
                reports_to_role_id=person.reports_to_role_id,
                role_name=person.role.name,
                department_name=person.role.department.name,
                effective_date=end,
                applied_at=now,
            )
            cancelled = PersonHistory.objects.filter(
                person=person, kind=HistoryKind.MOVE, applied_at__isnull=True, cancelled_at__isnull=True
            ).update(cancelled_at=now)
            Role.objects.filter(acting_person=person).update(acting_person=None)
            audit.record(
                workspace,
                None,
                "chart",
                "person_left_workspace",
                "person",
                person.id,
                f"{person.full_name} left the org chart: their login is no longer a member of the workspace; "
                f"end date set to {end.isoformat()}" + ("; the planned role change is cancelled" if cancelled else ""),
                before={"end_date": person.end_date},
                after={"end_date": end},
            )
        ended += 1
    return ended


def return_rejoined(workspace, today):
    """Bring back (bring_back, as the System user) each person the System took out of the chart because their
    login left, whose login is an active member of the workspace again."""
    members = WorkspaceMember.objects.filter(
        workspace=workspace, is_active=True, member__is_active=True
    ).values("member_id")
    system_leave = PersonHistory.objects.filter(
        person=OuterRef("pk"),
        kind=HistoryKind.LEAVE,
        effective_date=OuterRef("end_date"),
        applied_at__isnull=False,
        cancelled_at__isnull=True,
        changed_by__isnull=True,
    )
    back = (
        Person.objects.filter(workspace=workspace, user_id__in=members, end_date__isnull=False)
        .filter(Exists(system_leave))
        .values_list("user_id", flat=True)
    )
    returned = 0
    for user_id in list(back):
        with transaction.atomic():
            returned += bring_back(workspace, user_id, None, today) == "returned"
    return returned


def bring_back(workspace, user_id, actor, today):
    """Undo end_departed for a login a workspace admin reactivated (members.reactivate): the person it is linked
    to is in the chart again from today, in the role they had. Only a leave the System made because the login
    left is undone, not an end date someone set by hand. A leaving date or a planned move that leave cancelled,
    and that is still to come, is restored. Returns "returned", "role_retired" (they stay out: give them a role
    on the People page), or None when there was nothing to undo. Called inside the reactivation's transaction."""
    person = (
        Person.objects.select_for_update()
        .select_related("role__department")
        .filter(workspace=workspace, user_id=user_id, end_date__isnull=False)
        .first()
    )
    if person is None:
        return None
    left = (
        PersonHistory.objects.filter(
            person=person,
            kind=HistoryKind.LEAVE,
            effective_date=person.end_date,
            applied_at__isnull=False,
            cancelled_at__isnull=True,
            changed_by__isnull=True,
        )
        .order_by("-applied_at")
        .first()
    )
    if left is None:
        return None  # their end date was set by hand: an editor brings them back on the People page
    if person.role.retired_at is not None:
        return "role_retired"
    now = timezone.now()
    # What the leave cancelled has the leave's own time (end_departed); what is still to come comes back.
    given_way = PersonHistory.objects.filter(person=person, cancelled_at=left.applied_at, effective_date__gt=today)
    planned_end = given_way.filter(kind=HistoryKind.LEAVE).order_by("effective_date").first()
    end = planned_end.effective_date if planned_end else None
    moves = given_way.filter(kind=HistoryKind.MOVE)
    if end is not None:
        moves = moves.filter(effective_date__lt=end)
    restored_moves = moves.update(cancelled_at=None)
    if planned_end:
        PersonHistory.objects.filter(id=planned_end.id).update(cancelled_at=None)
    if person.end_date <= today:
        PersonHistory.objects.create(
            workspace=workspace,
            person=person,
            kind=HistoryKind.RETURN,
            role=person.role,
            reports_to_role_id=person.reports_to_role_id,
            role_name=person.role.name,
            department_name=person.role.department.name,
            effective_date=today,
            applied_at=now,
            changed_by=actor,
        )
    else:
        # They had not started yet: the leave never happened.
        PersonHistory.objects.filter(id=left.id).update(cancelled_at=now)
    Person.objects.filter(id=person.id).update(end_date=end, updated_at=now)
    notes = [f'back in "{person.role.name}" in "{person.role.department.name}"']
    if end:
        notes.append(f"leaving date {end.isoformat()} restored")
    if restored_moves:
        notes.append("the planned role change is restored")
    audit.record(
        workspace,
        actor,
        "chart",
        "person_returned_to_workspace",
        "person",
        person.id,
        f"{person.full_name} is back in the org chart: their login was reactivated in the workspace; "
        + "; ".join(notes),
        before={"end_date": person.end_date},
        after={"end_date": end},
    )
    return "returned"


@jobs.job("sync logins")
def sync_logins(workspace, today):
    """The same as every read of the chart does, for a workspace nobody reads for a while."""
    return sync(workspace, today)
