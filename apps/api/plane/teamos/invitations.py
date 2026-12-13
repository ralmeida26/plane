# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Workspace invitations: valid for VALID_DAYS days, sent again with "Resend invite", and removed once
they have expired. Rebuilt from test-plane's org/invitations.py, which did it in front of Plane's
endpoints, in its proxy.

Plane's invitations never expire, and Plane cannot send one again: inviting an address that has an
invitation answers "Emails sent successfully" and sends nothing.

- Expiry. An invitation is valid for VALID_DAYS days from when Plane wrote it (created_at). After that
  it cannot be accepted by either of Plane's ways, which refuse it in marked lines with 410 and the
  reason (refuse_expired, refuse_expired_among): the page the link in the email opens
  (GET, POST /api/workspaces/<slug>/invitations/<id>/join/) and the signed-in person's own invitations
  (/api/users/me/workspaces/invitations/: the list leaves expired ones out, live()). Nor does it count
  for signing up (signup.py).
- Removal. The job "remove expired invitations" removes them, as Plane's Remove does (its soft delete),
  and writes each to the audit trail, which is how the email step can still say that an invitation
  expired once it is gone (expired_on).
- Resend invite. resend() does what an admin would do by hand: remove the invitation and invite the same
  address with the same role, in one transaction. The new invitation has a new id and link, and its
  VALID_DAYS days start again; the link in the earlier email stops working. Plane's own task mails it.
  It is also how an invitation is renewed before it expires.
- Already a member, already invited. Plane's invite form refuses the whole request when any address is a
  member, without saying which, and when an address already has an invitation it answers "Emails sent
  successfully" and sends nothing (its unique row, ignore_conflicts). refuse_taken() refuses both first, in a
  marked line, naming each address, and nothing is sent; an expired invitation does not count, and
  clear_expired() removes it just before Plane writes the new one, so the address does get an email.
- A link that no longer works. Plane's join page answers a link whose invitation is gone with "The required
  object does not exist." refuse_gone() says why, from Plane's soft-deleted row: it was cancelled (Remove),
  sent again with a new link (resend), or already accepted.
- Inviting from the chart. People's "Add a person" can invite someone new and place them in the chart in
  one save (people.py): check_new() holds Plane's own rules for its invite form (its admins invite, a
  valid address, not a member yet) and refuses an address with a live invitation, which is chosen from
  the invited instead; send_new() writes the invitation as Plane's view does, with an audit row, and
  Plane's own task mails it once the save is committed.
"""

import datetime
from zoneinfo import ZoneInfo

import jwt
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from . import audit, jobs
from .errors import TeamosError
from .members import INVITE_ADMIN, is_instance_admin
from .models import Audit
from .plane import ROLE, User, WorkspaceMember, WorkspaceMemberInvite, base_host, workspace_invitation

VALID_DAYS = 7
VALID_FOR = datetime.timedelta(days=VALID_DAYS)
EXPIRED = "invitation_expired"
RESENT = "invitation_resent"
SENT = "invitation_sent"
# What someone invited may do in the workspace, as Plane's invite form names Plane's roles.
ACCESS = {ROLE.ADMIN.value: "Admin", ROLE.MEMBER.value: "Member", ROLE.GUEST.value: "Guest"}
ADMINS_INVITE = (
    "Only an admin of the workspace can invite someone new. Choose someone already invited, or ask an admin "
    "of the workspace to invite them."
)
SEND_IT_AGAIN = "ask an admin of the workspace to send it again"


# ---- when an invitation expires -----------------------------------------------------------------
def expires_at(invitation):
    return invitation.created_at + VALID_FOR


def is_expired(invitation, now=None):
    return expires_at(invitation) <= (now or timezone.now())


def live(queryset, now=None):
    """The invitations of the queryset that have not expired."""
    return queryset.filter(created_at__gt=(now or timezone.now()) - VALID_FOR)


def day(moment, workspace):
    """The day, where the workspace is: "13 December 2026"."""
    local = moment.astimezone(ZoneInfo(workspace.timezone or "UTC"))
    return f"{local.day} {local:%B %Y}"


def as_dict(invitation, now=None):
    return {
        "id": str(invitation.id),
        "email": invitation.email,
        "role": invitation.role,
        "sent_at": invitation.created_at.isoformat(),
        "expires_at": expires_at(invitation).isoformat(),
        "expired": is_expired(invitation, now),
    }


def expired_on(email, *, account):
    """The day the newest expired invitation of this address expired, still there or removed by the job
    ("13 December 2026"), or None. For an account, an accepted invitation does not count: it was used."""
    now = timezone.now()
    there = WorkspaceMemberInvite.objects.filter(
        email=email, workspace__deleted_at__isnull=True, created_at__lte=now - VALID_FOR
    ).select_related("workspace")
    if account:
        there = there.filter(accepted=False)
    newest = there.order_by("-created_at").first()
    if newest:
        return day(expires_at(newest), newest.workspace)
    removed = Audit.objects.filter(action=EXPIRED, entity_type="invitation", before__email=email)
    if account:
        removed = removed.filter(before__accepted=False)
    row = removed.select_related("workspace").order_by("-created_at").first()
    if row:
        return day(datetime.datetime.fromisoformat(row.before["expires_at"]), row.workspace)
    return None


# ---- refused where Plane would accept one -------------------------------------------------------
def expired_answer(message, **extra):
    return Response({"error": message, "error_code": "INVITATION_EXPIRED", **extra}, status=status.HTTP_410_GONE)


def refuse_expired(invitation):
    """None, or Plane's join page's refusal of an invitation that has expired (410, with the reason)."""
    if not is_expired(invitation):
        return None
    when = expires_at(invitation)
    return expired_answer(
        f"This invitation expired on {day(when, invitation.workspace)}. Invitations are valid for {VALID_DAYS} "
        f"days: {SEND_IT_AGAIN}.",
        expired_at=when.isoformat(),
    )


def refuse_expired_among(ids, email):
    """None, or the refusal of the person's own invitations (by id) when any of them has expired: all or
    none are accepted, so nobody joins fewer workspaces than they chose without being told."""
    chosen = WorkspaceMemberInvite.objects.filter(pk__in=[str(i) for i in ids or []], email=email)
    expired = sorted(str(pk) for pk in chosen.exclude(pk__in=live(chosen)).values_list("pk", flat=True))
    if not expired:
        return None
    which = "An invitation you selected" if len(expired) == 1 else "Some invitations you selected"
    return expired_answer(
        f"{which} expired. Invitations are valid for {VALID_DAYS} days: reload the page, and {SEND_IT_AGAIN}.",
        expired=expired,
    )


# ---- already a member or invited, and links that no longer work ---------------------------------
def addresses(emails):
    """The addresses of Plane's invite form ([{"email", "role"}, ...]), as Plane keeps them: trimmed and
    lower-cased."""
    found = []
    for row in emails or []:
        email = row.get("email") if isinstance(row, dict) else None
        if isinstance(email, str) and email.strip():
            found.append(email.strip().lower())
    return found


def refuse_taken(workspace, emails):
    """None, or 409 naming each address that is already an active member of the workspace or has an invitation
    that has not expired. Nothing is sent then."""
    wanted = set(addresses(emails))
    if not wanted:
        return None
    members = sorted(
        {
            email.lower()
            for email in WorkspaceMember.objects.filter(workspace=workspace, is_active=True).values_list(
                "member__email", flat=True
            )
            if email and email.lower() in wanted
        }
    )
    invited = {}
    for row in live(WorkspaceMemberInvite.objects.filter(workspace=workspace)).order_by("created_at"):
        if row.email.lower() in wanted and row.email.lower() not in members:
            invited[row.email.lower()] = row
    if not members and not invited:
        return None
    reasons = [f"{email} is already a member of the workspace." for email in members]
    reasons += [
        f"{email} was already invited on {day(row.created_at, workspace)}: use Resend invite in the list of "
        "invitations, or remove that invitation first."
        for email, row in sorted(invited.items())
    ]
    return Response(
        {
            "error": " ".join(reasons) + " No invitation was sent: remove these addresses and send again.",
            "error_code": "ALREADY_MEMBER_OR_INVITED",
            "members": members,
            "invited": sorted(invited),
        },
        status=status.HTTP_409_CONFLICT,
    )


def clear_expired(workspace, emails):
    """Remove the expired invitations of these addresses, as the job would, so Plane's new one is written."""
    wanted = addresses(emails)
    if wanted:
        WorkspaceMemberInvite.objects.filter(
            workspace=workspace, email__in=wanted, created_at__lte=timezone.now() - VALID_FOR
        ).delete()


GONE = "INVITATION_GONE"
CANCELLED = "This invitation was cancelled by an admin of the workspace, so the link no longer works. "
REPLACED = "This invitation was sent again with a new link, so this one no longer works. "


def refuse_gone(slug, pk):
    """None while the invitation is there; else 410 with why its link no longer works."""
    if WorkspaceMemberInvite.objects.filter(pk=pk, workspace__slug=slug).exists():
        return None
    row = WorkspaceMemberInvite.all_objects.filter(pk=pk, workspace__slug=slug).first()
    if row is None:
        return None  # never there: Plane's own 404
    if row.accepted:
        message = "This invitation was already accepted. Sign in to open the workspace."
    elif Audit.objects.filter(action=RESENT, entity_type="invitation", before__id=str(row.id)).exists():
        message = REPLACED + "Use the link in the latest email you were sent."
    elif is_expired(row):
        return refuse_expired(row)
    else:
        message = CANCELLED + "Ask an admin of the workspace to invite you again."
    return Response({"error": message, "error_code": GONE}, status=status.HTTP_410_GONE)


# ---- for the Members settings page --------------------------------------------------------------
def pending(workspace):
    """{"valid_days", "invitations": [...]} of the workspace, newest first."""
    now = timezone.now()
    rows = WorkspaceMemberInvite.objects.filter(workspace=workspace).order_by("-created_at", "id")
    return {"valid_days": VALID_DAYS, "invitations": [as_dict(row, now) for row in rows]}


def token_for(email):
    """A new token for the link, made as Plane's invite view makes one."""
    return jwt.encode(
        {"email": email, "timestamp": datetime.datetime.now().timestamp()}, settings.SECRET_KEY, algorithm="HS256"
    )


def resend(workspace, request, invitation_id):
    """Remove the invitation and invite the same address with the same role; Plane's task mails it."""
    with transaction.atomic():
        old = WorkspaceMemberInvite.objects.select_for_update().filter(pk=invitation_id, workspace=workspace).first()
        if old is None:
            raise TeamosError(
                "This invitation is no longer there: it was removed, answered or sent again. Reload the page.",
                code="not_found",
                status=404,
            )
        member = User.objects.filter(email__iexact=old.email).first()
        if member and WorkspaceMember.objects.filter(workspace=workspace, member=member, is_active=True).exists():
            raise TeamosError(
                f"{old.email} is already a member of this workspace: remove the invitation instead.",
                code="conflict",
                status=409,
            )
        WorkspaceMemberInvite.objects.filter(pk=old.pk).delete()
        new = WorkspaceMemberInvite.objects.create(
            workspace=workspace,
            email=old.email,
            role=old.role,
            message=old.message,
            token=token_for(old.email),
            created_by=request.user,
        )
        audit.record(
            workspace,
            request.user,
            "workspace",
            RESENT,
            "invitation",
            new.id,
            f"Sent the invitation to {new.email} again",
            before={"id": old.id, "email": old.email, "sent_at": old.created_at, "expires_at": expires_at(old)},
            after={"id": new.id, "email": new.email, "sent_at": new.created_at, "expires_at": expires_at(new)},
        )
        site = base_host(request=request, is_app=True)
        transaction.on_commit(
            lambda: workspace_invitation.delay(new.email, workspace.id, new.token, site, request.user.email)
        )
    return {
        "invitation": as_dict(new),
        "valid_days": VALID_DAYS,
        "message": f"A new invitation was sent to {new.email}, valid for {VALID_DAYS} days. The link in the "
        "earlier email no longer works.",
    }


# ---- inviting from the chart --------------------------------------------------------------------
def invite_refusal(workspace, user):
    """Why this user may not invite someone new to the workspace, or None: Plane lets its admins only."""
    role = (
        WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True)
        .values_list("role", flat=True)
        .first()
    )
    return None if role == ROLE.ADMIN.value else ADMINS_INVITE


def check_new(workspace, user, email, access):
    """Someone new to invite, by Plane's rules for its invite form. Returns (the address, lower-cased as
    Plane keeps it; the access, one of Plane's roles). Refuses with the reason, and its field."""
    reason = invite_refusal(workspace, user)
    if reason:
        raise TeamosError(reason, code="not_allowed", status=403)
    try:
        access = int(access)
    except (TypeError, ValueError):
        access = None
    if access not in ACCESS:
        message = "Choose what they may do in the workspace: Admin, Member or Guest."
        raise TeamosError(message, code="invalid", status=400, fields={"invite_role": message})
    if access >= ROLE.ADMIN.value and not is_instance_admin(user.id):
        raise TeamosError(INVITE_ADMIN, code="not_allowed", status=403, fields={"invite_role": INVITE_ADMIN})
    email = (email or "").strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        message = f"{email!r} is not an email address." if email else "Type the email to send the invitation to."
        raise TeamosError(message, code="invalid", status=400, fields={"email": message}) from None
    if WorkspaceMember.objects.filter(workspace=workspace, member__email__iexact=email, is_active=True).exists():
        message = f"{email} is already a member of the workspace: choose them under Who to add."
        raise TeamosError(message, code="conflict", status=409, fields={"email": message})
    sent = live(WorkspaceMemberInvite.objects.filter(workspace=workspace, email__iexact=email)).first()
    if sent is not None:
        message = f"{email} was already invited on {day(sent.created_at, workspace)}: choose them under Who to add."
        raise TeamosError(message, code="conflict", status=409, fields={"email": message})
    return email, access


def send_new(workspace, request, email, access):
    """Invite the address checked by check_new(), inside the caller's transaction. An expired invitation to
    it is removed first, as its job would. Plane's task mails the new one once the transaction commits."""
    WorkspaceMemberInvite.objects.filter(workspace=workspace, email__iexact=email).delete()
    new = WorkspaceMemberInvite.objects.create(
        workspace=workspace, email=email, role=access, token=token_for(email), created_by=request.user
    )
    audit.record(
        workspace,
        request.user,
        "workspace",
        SENT,
        "invitation",
        new.id,
        f"Invited {email} to the workspace as {ACCESS[access]}, from the org chart",
        after={"id": new.id, "email": email, "role": ACCESS[access], "expires_at": expires_at(new)},
    )
    site = base_host(request=request, is_app=True)
    transaction.on_commit(
        lambda: workspace_invitation.delay(new.email, workspace.id, new.token, site, request.user.email)
    )
    return new


# ---- the scheduled job --------------------------------------------------------------------------
@jobs.job("remove expired invitations")
def remove_expired(workspace, today):
    """Remove the workspace's expired invitations, as Plane's Remove does, each with an audit row by the
    System. Returns how many it removed."""
    now = timezone.now()
    gone = list(WorkspaceMemberInvite.objects.filter(workspace=workspace, created_at__lte=now - VALID_FOR))
    WorkspaceMemberInvite.objects.filter(pk__in=[row.pk for row in gone]).delete()
    for row in gone:
        audit.record(
            workspace,
            None,
            "workspace",
            EXPIRED,
            "invitation",
            row.id,
            f"Removed the invitation to {row.email}: it expired on {day(expires_at(row), workspace)}",
            before={
                "email": row.email,
                "role": row.role,
                "accepted": row.accepted,
                "sent_at": row.created_at,
                "expires_at": expires_at(row),
            },
        )
    return len(gone)
