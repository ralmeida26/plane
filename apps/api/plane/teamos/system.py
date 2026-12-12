# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""TeamOS's system user: the author of the changes TeamOS makes by itself, in its jobs and its
reactions, so Plane's activity log shows "System" for them, not a person and not nobody.

system_user() finds it, and makes or repairs it when someone deleted or changed it; given a
workspace, it also makes it an active member there. It runs after every migrate (apps.py, as the
beat schedule is written), so a new installation has the user before its first workspace, and a
migration of ours still touches only teamos_* tables. This replaces test-plane's
org/bootstrap_system.py and org/setup-system.sh, which made one bot per workspace with an API token
for org-api: our code runs inside Plane and needs no token.

It is a Plane bot (is_bot): Plane's web app leaves it out of every member list and picker,
Plane's member counts leave it out, and God mode refuses it. Nobody can sign in as it: its password
is unusable, and its address is in .invalid, which receives no mail, so no sign-in code can reach
it. Its notification preferences are all off: Plane makes no preference row for a bot, and its
notification task reads the row of every project member subscribed to a work item, failing for all
of them when one has none.
"""

from django.contrib.auth.hashers import make_password

from .plane import ROLE, User, UserNotificationPreference, WorkspaceMember

USERNAME = "teamos_system"
EMAIL = "system@teamos.invalid"
NAME = "System"
BOT_TYPE = "TEAMOS_SYSTEM"
NOTIFICATIONS_OFF = {
    "property_change": False,
    "state_change": False,
    "comment": False,
    "mention": False,
    "issue_completed": False,
}


def system_user(workspace=None):
    """The system user, made or repaired if needed; given a workspace, an active member of it."""
    user, _ = User.objects.get_or_create(
        username=USERNAME,
        defaults={
            "email": EMAIL,
            "display_name": NAME,
            "first_name": NAME,
            "last_name": "",
            "is_bot": True,
            "bot_type": BOT_TYPE,
            "password": make_password(None),
            "is_password_autoset": True,
        },
    )
    should_be = {"is_bot": True, "bot_type": BOT_TYPE, "is_active": True}
    wrong = [field for field, value in should_be.items() if getattr(user, field) != value]
    for field in wrong:
        setattr(user, field, should_be[field])
    if user.has_usable_password():
        user.set_unusable_password()
        wrong.append("password")
    if wrong:
        user.save(update_fields=wrong)

    preference, made = UserNotificationPreference.objects.get_or_create(
        user=user, workspace=None, project=None, defaults=NOTIFICATIONS_OFF
    )
    if not made and any(getattr(preference, field) for field in NOTIFICATIONS_OFF):
        for field, value in NOTIFICATIONS_OFF.items():
            setattr(preference, field, value)
        preference.save(update_fields=list(NOTIFICATIONS_OFF))

    if workspace is not None:
        member, _ = WorkspaceMember.objects.get_or_create(
            workspace=workspace, member=user, defaults={"role": ROLE.MEMBER.value}
        )
        if not member.is_active:
            member.is_active = True
            member.save(update_fields=["is_active"])
    return user


def ensure_system_user(**kwargs):
    """post_migrate (apps.py): make or repair the system user after every migrate."""
    system_user()
