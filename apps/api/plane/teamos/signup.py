# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Sign-up by invitation only, sign-in by unique code. Rebuilt from test-plane's org/signup.py, which
answered Plane's email step in its proxy.

Both rules are Plane's own God mode settings (God mode › Authentication), which a TeamOS installation
sets the first time it starts (teamos/deploy/docker-compose.teamos.yml): "Allow anyone to sign up even
without an invite" off (ENABLE_SIGNUP), "Unique codes" on (ENABLE_MAGIC_LINK_LOGIN), "Passwords" off
(ENABLE_EMAIL_PASSWORD). This module adds what Plane leaves out, in marked lines of Plane's email step
(POST /auth/email-check/, authentication/views/app/check.py) and of its code request
(POST /auth/magic-generate/, authentication/views/app/magic.py):

- While sign-up is by invitation only, Plane refuses an address that has no invitation only once a code
  has been mailed to it and typed, and it lets an account that is in no workspace sign in to nothing.
  refusal() stops both at the email step, with the reason, in the shape of Plane's own "sign up disabled"
  error (so Plane's page stays on the email step; marked lines in its form show the reason in its banner),
  and no code is mailed to them.
- While codes are the only way in, Plane's email step still sends an account that has a password (the
  instance admin, who set one in God mode's setup form) to the password form, which then refuses the
  password. by_code() sends it to the code instead; Plane signs in an account with a password by code too.

Let through as Plane has it: a member of a workspace, an instance admin, an address with an invitation
that has not expired (invitations.py), and anyone already signed in (the change-email dialog asks the
same question). With Plane's "Allow anyone to sign up" on, refusal() lets everybody through; with
"Passwords" on, by_code() changes nothing. Public boards (POST /auth/spaces/...) keep Plane's own checks.
"""

import os

from rest_framework import status
from rest_framework.response import Response

from . import invitations
from .plane import (
    AUTHENTICATION_ERROR_CODES,
    AuthenticationException,
    InstanceAdmin,
    User,
    WorkspaceMember,
    WorkspaceMemberInvite,
    get_configuration_value,
)

INVITATION_EXPIRED = "INVITATION_EXPIRED"
INVITATION_REQUIRED = "INVITATION_REQUIRED"
NOT_A_MEMBER = "NOT_A_MEMBER"
NOT_A_MEMBER_ANY_MORE = "NOT_A_MEMBER_ANY_MORE"


def _setting(key, default):
    """A God mode setting, as Plane reads it: its row, else the environment, else Plane's default."""
    (value,) = get_configuration_value([{"key": key, "default": os.environ.get(key, default)}])
    return value


def invitation_only():
    """God mode's "Allow anyone to sign up even without an invite" is off."""
    return _setting("ENABLE_SIGNUP", "1") == "0"


def by_code(smtp_configured, magic_login_enabled):
    """Codes are the only way in: "Passwords" off, "Unique codes" on and email set up. Plane's email step
    then must not send anybody to the password form."""
    return smtp_configured and magic_login_enabled and _setting("ENABLE_EMAIL_PASSWORD", "1") == "0"


def reason(email):
    """Why this address goes no further than the email step, as (reason_code, sentence), or None."""
    user = User.objects.filter(email=email).first()
    memberships = WorkspaceMember.objects.filter(member=user, workspace__deleted_at__isnull=True)
    if user and (InstanceAdmin.objects.filter(user=user).exists() or memberships.filter(is_active=True).exists()):
        return None
    waiting = invitations.live(WorkspaceMemberInvite.objects.filter(email=email, workspace__deleted_at__isnull=True))
    if user:
        # An account's accepted invitation has been used: Plane deletes it when an account accepts, and
        # keeps it after a new address signs up with it.
        waiting = waiting.filter(accepted=False)
    if waiting.exists():
        return None
    if user and memberships.filter(is_active=False).exists():
        return (
            NOT_A_MEMBER_ANY_MORE,
            f"{email} is no longer an active member of the workspace and cannot sign in. To come back, ask an "
            "admin of the workspace to reactivate this member.",
        )
    expired = invitations.expired_on(email, account=bool(user))
    if expired:
        return (
            INVITATION_EXPIRED,
            f"The invitation for {email} expired on {expired}. Invitations are valid for {invitations.VALID_DAYS} "
            f"days: {invitations.SEND_IT_AGAIN}.",
        )
    if user:
        return (
            NOT_A_MEMBER,
            f"{email} has an account, but it is not a member of a workspace and has not been invited. "
            "Ask an admin of the workspace to invite this address.",
        )
    return (
        INVITATION_REQUIRED,
        f"{email} has not been invited. New accounts are created by invitation only: ask an admin of the "
        "workspace to invite this address, then sign up with it.",
    )


def refusal(request, email):
    """None when this address may go on; else Plane's "sign up disabled" answer (400), with the reason in
    `error` and its code in `reason_code`."""
    if not invitation_only() or request.user.is_authenticated:
        return None
    why = reason(email)
    if why is None:
        return None
    code, sentence = why
    refused = AuthenticationException(
        error_code=AUTHENTICATION_ERROR_CODES["SIGNUP_DISABLED"],
        error_message="SIGNUP_DISABLED",
        payload={"email": email},
    ).get_error_dict()
    return Response({**refused, "error": sentence, "reason_code": code}, status=status.HTTP_400_BAD_REQUEST)
