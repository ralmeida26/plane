# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Sign-up by invitation only and sign-in by unique code (signup.py), through Plane's own email step and
code request, with God mode's Authentication settings as a TeamOS installation starts."""

import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember, WorkspaceMemberInvite
from plane.license.models import Instance, InstanceAdmin, InstanceConfiguration
from plane.teamos import jobs
from plane.teamos.signup import INVITATION_EXPIRED, INVITATION_REQUIRED, NOT_A_MEMBER, NOT_A_MEMBER_ANY_MORE

EMAIL_CHECK = "/auth/email-check/"
MAGIC_GENERATE = "/auth/magic-generate/"
MAIL_CODE = "plane.bgtasks.magic_link_code_task.magic_link.delay"
STRANGER = "stranger@teamos.invalid"


@pytest.fixture(autouse=True)
def fresh_cache():
    """Plane counts sign-in requests per address in the cache; each test starts without them."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def instance(db):
    """An installation that is set up, with God mode › Authentication as a TeamOS installation starts."""
    made = Instance.objects.create(
        instance_name="",
        instance_id="teamos-test",
        current_version="0",
        last_checked_at=timezone.now(),
        is_setup_done=True,
    )
    configure(ENABLE_SIGNUP="0", ENABLE_MAGIC_LINK_LOGIN="1", ENABLE_EMAIL_PASSWORD="0", EMAIL_HOST="mail.invalid")
    return made


@pytest.fixture
def workspace(db):
    owner = User.objects.create(email="owner@teamos.invalid", username="owner")
    made = Workspace.objects.create(name="Company", slug="company", owner=owner)
    WorkspaceMember.objects.create(workspace=made, member=owner, role=20)
    return made


def configure(**values):
    for key, value in values.items():
        InstanceConfiguration.objects.update_or_create(key=key, defaults={"value": value})


def account(email, *, password=False):
    """An account; with a password set (as the instance admin sets one in God mode's setup form) or not."""
    return User.objects.create(email=email, username=email.split("@")[0], is_password_autoset=not password)


def invite(workspace, email, *, accepted=False, days_ago=0):
    """An invitation, sent so many days ago (one is valid for 7)."""
    made = WorkspaceMemberInvite.objects.create(
        workspace=workspace, email=email, token=email, role=15, accepted=accepted
    )
    WorkspaceMemberInvite.objects.filter(pk=made.pk).update(
        created_at=timezone.now() - datetime.timedelta(days=days_ago)
    )
    made.refresh_from_db()
    return made


def expired_day(invitation):
    moment = (invitation.created_at + datetime.timedelta(days=7)).astimezone(ZoneInfo("UTC"))
    return f"{moment.day} {moment:%B %Y}"


def check(email, client=None):
    answer = (client or APIClient()).post(EMAIL_CHECK, {"email": email}, format="json")
    return answer.status_code, answer.json()


def refused(email, reason_code, expired=None):
    """What the email step answers when it refuses: Plane's "sign up disabled", with the reason."""
    sentences = {
        INVITATION_EXPIRED: f"The invitation for {email} expired on {expired}. Invitations are valid for 7 days: "
        "ask an admin of the workspace to send it again.",
        INVITATION_REQUIRED: f"{email} has not been invited. New accounts are created by invitation only: ask an "
        "admin of the workspace to invite this address, then sign up with it.",
        NOT_A_MEMBER: f"{email} has an account, but it is not a member of a workspace and has not been invited. "
        "Ask an admin of the workspace to invite this address.",
        NOT_A_MEMBER_ANY_MORE: f"{email} is no longer an active member of the workspace and cannot sign in. To come "
        "back, ask an admin of the workspace to reactivate this member.",
    }
    return 400, {
        "error_code": 5015,
        "error_message": "SIGNUP_DISABLED",
        "email": email,
        "error": sentences[reason_code],
        "reason_code": reason_code,
    }


@pytest.mark.django_db
class TestInvitationOnly:
    def test_an_address_nobody_invited_is_refused_with_the_reason(self, instance, workspace):
        assert check(STRANGER) == refused(STRANGER, INVITATION_REQUIRED)

    def test_the_address_is_read_as_plane_reads_it(self, instance, workspace):
        assert check("  Stranger@TeamOS.invalid ") == refused(STRANGER, INVITATION_REQUIRED)

    def test_an_invited_address_goes_on_to_sign_up(self, instance, workspace):
        invite(workspace, STRANGER)
        assert check(STRANGER) == (200, {"existing": False, "status": "MAGIC_CODE"})

    def test_an_invitation_accepted_before_sign_up_still_counts(self, instance, workspace):
        invite(workspace, STRANGER, accepted=True)
        assert check(STRANGER) == (200, {"existing": False, "status": "MAGIC_CODE"})

    def test_a_member_signs_in(self, instance, workspace):
        WorkspaceMember.objects.create(workspace=workspace, member=account("member@teamos.invalid"), role=15)
        assert check("member@teamos.invalid") == (200, {"existing": True, "status": "MAGIC_CODE"})

    def test_the_instance_admin_signs_in_without_a_workspace(self, instance):
        InstanceAdmin.objects.create(instance=instance, user=account("root@teamos.invalid", password=True), role=20)
        assert check("root@teamos.invalid") == (200, {"existing": True, "status": "MAGIC_CODE"})

    def test_an_account_in_no_workspace_is_refused(self, instance, workspace):
        account("alone@teamos.invalid")
        assert check("alone@teamos.invalid") == refused("alone@teamos.invalid", NOT_A_MEMBER)

    def test_a_removed_member_is_refused(self, instance, workspace):
        member = account("gone@teamos.invalid")
        WorkspaceMember.objects.create(workspace=workspace, member=member, role=15, is_active=False)
        assert check("gone@teamos.invalid") == refused("gone@teamos.invalid", NOT_A_MEMBER_ANY_MORE)

    def test_the_invitation_a_removed_member_signed_up_with_does_not_count(self, instance, workspace):
        member = account("gone@teamos.invalid")
        WorkspaceMember.objects.create(workspace=workspace, member=member, role=15, is_active=False)
        invite(workspace, "gone@teamos.invalid", accepted=True)
        assert check("gone@teamos.invalid") == refused("gone@teamos.invalid", NOT_A_MEMBER_ANY_MORE)

    def test_a_removed_member_invited_again_signs_in(self, instance, workspace):
        member = account("gone@teamos.invalid")
        WorkspaceMember.objects.create(workspace=workspace, member=member, role=15, is_active=False)
        invite(workspace, "gone@teamos.invalid")
        assert check("gone@teamos.invalid") == (200, {"existing": True, "status": "MAGIC_CODE"})

    def test_an_expired_invitation_is_refused_with_the_day_it_expired(self, instance, workspace):
        invitation = invite(workspace, STRANGER, days_ago=8)
        expected = refused(STRANGER, INVITATION_EXPIRED, expired_day(invitation))
        assert check(STRANGER) == expected
        # Once the job has removed it, the audit trail still tells.
        assert jobs.run_for(workspace, ["remove expired invitations"]) == {"remove expired invitations": 1}
        assert not WorkspaceMemberInvite.objects.filter(email=STRANGER).exists()
        assert check(STRANGER) == expected

    def test_an_invitation_on_its_last_day_still_counts(self, instance, workspace):
        invite(workspace, STRANGER, days_ago=6)
        assert check(STRANGER) == (200, {"existing": False, "status": "MAGIC_CODE"})

    def test_an_account_whose_invitation_expired_is_told_so(self, instance, workspace):
        account("alone@teamos.invalid")
        invitation = invite(workspace, "alone@teamos.invalid", days_ago=9)
        assert check("alone@teamos.invalid") == refused(
            "alone@teamos.invalid", INVITATION_EXPIRED, expired_day(invitation)
        )

    def test_a_removed_member_is_told_that_first(self, instance, workspace):
        member = account("gone@teamos.invalid")
        WorkspaceMember.objects.create(workspace=workspace, member=member, role=15, is_active=False)
        invite(workspace, "gone@teamos.invalid", days_ago=9)
        assert check("gone@teamos.invalid") == refused("gone@teamos.invalid", NOT_A_MEMBER_ANY_MORE)

    def test_no_code_is_mailed_for_an_expired_invitation(self, instance, workspace):
        invitation = invite(workspace, STRANGER, days_ago=8)
        with patch(MAIL_CODE) as mail:
            answer = APIClient().post(MAGIC_GENERATE, {"email": STRANGER}, format="json")
        assert (answer.status_code, answer.json()) == refused(STRANGER, INVITATION_EXPIRED, expired_day(invitation))
        mail.assert_not_called()

    def test_someone_signed_in_may_check_a_new_address(self, instance, workspace):
        signed_in = APIClient()
        signed_in.force_authenticate(user=workspace.owner)
        assert check(STRANGER, signed_in) == (200, {"existing": False, "status": "MAGIC_CODE"})

    def test_with_open_sign_up_plane_lets_everybody_through(self, instance, workspace):
        configure(ENABLE_SIGNUP="1")
        account("alone@teamos.invalid")
        assert check(STRANGER) == (200, {"existing": False, "status": "MAGIC_CODE"})
        assert check("alone@teamos.invalid") == (200, {"existing": True, "status": "MAGIC_CODE"})

    def test_plane_s_own_refusals_come_first(self, instance, workspace):
        status, answer = check("not an address")
        assert (status, answer["error_message"]) == (400, "INVALID_EMAIL")


@pytest.mark.django_db
class TestNoCodeMailed:
    def test_no_code_is_mailed_to_an_address_nobody_invited(self, instance, workspace):
        with patch(MAIL_CODE) as mail:
            answer = APIClient().post(MAGIC_GENERATE, {"email": STRANGER}, format="json")
        assert (answer.status_code, answer.json()) == refused(STRANGER, INVITATION_REQUIRED)
        mail.assert_not_called()

    def test_a_member_gets_a_code(self, instance, workspace):
        WorkspaceMember.objects.create(workspace=workspace, member=account("member@teamos.invalid"), role=15)
        with patch(MAIL_CODE) as mail:
            answer = APIClient().post(MAGIC_GENERATE, {"email": "member@teamos.invalid"}, format="json")
        assert answer.status_code == 200
        mail.assert_called_once()


@pytest.mark.django_db
class TestByCode:
    @pytest.fixture
    def admin_with_password(self, instance, workspace):
        member = account("root@teamos.invalid", password=True)
        WorkspaceMember.objects.create(workspace=workspace, member=member, role=20)
        return member

    def test_an_account_with_a_password_is_sent_to_the_code(self, admin_with_password):
        assert check("root@teamos.invalid") == (200, {"existing": True, "status": "MAGIC_CODE"})

    def test_with_passwords_on_plane_asks_for_the_password(self, admin_with_password):
        configure(ENABLE_EMAIL_PASSWORD="1")
        assert check("root@teamos.invalid") == (200, {"existing": True, "status": "CREDENTIAL"})

    def test_without_email_set_up_plane_s_answer_stays(self, admin_with_password):
        configure(EMAIL_HOST="")
        assert check("root@teamos.invalid") == (200, {"existing": True, "status": "CREDENTIAL"})
