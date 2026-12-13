# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Invitations valid for 7 days, refused by Plane's own views once expired, sent again with "Resend invite",
and removed by the scheduled job (invitations.py, and the marked lines in Plane's invite views)."""

import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User, Workspace, WorkspaceMember, WorkspaceMemberInvite
from plane.teamos import jobs, logins
from plane.teamos.invitations import EXPIRED, RESENT
from plane.teamos.models import Audit

MAIL_INVITATION = "plane.bgtasks.workspace_invitation_task.workspace_invitation.delay"
GUEST = "guest@teamos.invalid"


def invite(workspace, email=GUEST, *, days_ago=0, accepted=False, role=15):
    """An invitation as Plane's invite view writes it, sent so many days ago."""
    made = WorkspaceMemberInvite.objects.create(
        workspace=workspace, email=email, token=f"token-{email}-{days_ago}", role=role, accepted=accepted
    )
    WorkspaceMemberInvite.objects.filter(pk=made.pk).update(
        created_at=timezone.now() - datetime.timedelta(days=days_ago)
    )
    made.refresh_from_db()
    return made


def day_after_7(invitation):
    expired = (invitation.created_at + datetime.timedelta(days=7)).astimezone(ZoneInfo("UTC"))
    return f"{expired.day} {expired:%B %Y}"


def signed_in(email):
    user = User.objects.filter(email=email).first() or User.objects.create(email=email, username=email.split("@")[0])
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def member_client(workspace):
    client = signed_in("member@teamos.invalid")
    WorkspaceMember.objects.create(workspace=workspace, member=User.objects.get(email="member@teamos.invalid"), role=15)
    return client


def join(workspace, invitation):
    return f"/api/workspaces/{workspace.slug}/invitations/{invitation.id}/join/"


@pytest.mark.django_db
class TestExpiry:
    def test_the_link_of_a_valid_invitation_opens(self, workspace):
        invitation = invite(workspace, days_ago=6)
        answer = APIClient().get(join(workspace, invitation))
        assert answer.status_code == 200
        assert answer.json()["email"] == GUEST

    def test_the_link_of_an_expired_invitation_says_when_it_expired(self, workspace):
        invitation = invite(workspace, days_ago=8)
        answer = APIClient().get(join(workspace, invitation))
        assert answer.status_code == 410
        assert answer.json() == {
            "error": f"This invitation expired on {day_after_7(invitation)}. Invitations are valid for 7 days: ask an "
            "admin of the workspace to send it again.",
            "error_code": "INVITATION_EXPIRED",
            "expired_at": (invitation.created_at + datetime.timedelta(days=7)).isoformat(),
        }

    def test_an_expired_invitation_cannot_be_accepted(self, workspace):
        invitation = invite(workspace, days_ago=8)
        answer = signed_in(GUEST).post(join(workspace, invitation), {"token": invitation.token, "accepted": True})
        assert answer.status_code == 410
        invitation.refresh_from_db()
        assert (invitation.accepted, invitation.responded_at) == (False, None)
        assert not WorkspaceMember.objects.filter(workspace=workspace, member__email=GUEST).exists()

    def test_a_valid_invitation_is_accepted_as_plane_does(self, workspace):
        invitation = invite(workspace, days_ago=6)
        answer = signed_in(GUEST).post(join(workspace, invitation), {"token": invitation.token, "accepted": True})
        assert answer.status_code == 200
        assert WorkspaceMember.objects.filter(workspace=workspace, member__email=GUEST, is_active=True).exists()

    def test_the_person_s_own_list_leaves_out_expired_ones(self, workspace, create_user):
        valid = invite(workspace, days_ago=6)
        expired_elsewhere = invite(Workspace.objects.create(name="Other", slug="other", owner=create_user), days_ago=9)
        answer = signed_in(GUEST).get("/api/users/me/workspaces/invitations/")
        assert answer.status_code == 200
        ids = {row["id"] for row in answer.json()}
        assert ids == {str(valid.id)}
        assert str(expired_elsewhere.id) not in ids

    def test_accepting_one_s_own_refuses_all_when_one_expired(self, workspace, create_user):
        valid = invite(workspace, days_ago=1)
        expired = invite(Workspace.objects.create(name="Other", slug="other", owner=create_user), days_ago=8)
        client = signed_in(GUEST)
        answer = client.post(
            "/api/users/me/workspaces/invitations/", {"invitations": [str(valid.id), str(expired.id)]}, format="json"
        )
        assert answer.status_code == 410
        assert answer.json() == {
            "error": "An invitation you selected expired. Invitations are valid for 7 days: reload the page, and ask "
            "an admin of the workspace to send it again.",
            "error_code": "INVITATION_EXPIRED",
            "expired": [str(expired.id)],
        }
        assert not WorkspaceMember.objects.filter(member__email=GUEST).exists()
        answer = client.post("/api/users/me/workspaces/invitations/", {"invitations": [str(valid.id)]}, format="json")
        assert answer.status_code == 204
        assert WorkspaceMember.objects.filter(workspace=workspace, member__email=GUEST, is_active=True).exists()

    def test_an_expired_invitation_does_not_count_for_the_chart(self, workspace):
        invite(workspace, "fresh@teamos.invalid", days_ago=6)
        invite(workspace, "stale@teamos.invalid", days_ago=8)
        assert set(logins.invitations_of(workspace)) == {"fresh@teamos.invalid"}


@pytest.mark.django_db
class TestPendingList:
    def test_an_admin_sees_when_each_was_sent_and_expires(self, workspace, session_client):
        older = invite(workspace, "older@teamos.invalid", days_ago=8)
        newer = invite(workspace, "newer@teamos.invalid", days_ago=2)
        answer = session_client.get(f"/api/teamos/workspaces/{workspace.slug}/invitations/")
        assert answer.status_code == 200
        body = answer.json()
        assert body["valid_days"] == 7
        assert [(row["id"], row["email"], row["expired"]) for row in body["invitations"]] == [
            (str(newer.id), "newer@teamos.invalid", False),
            (str(older.id), "older@teamos.invalid", True),
        ]
        assert body["invitations"][0]["expires_at"] == (newer.created_at + datetime.timedelta(days=7)).isoformat()

    def test_someone_who_is_not_an_admin_is_refused_with_the_reason(self, workspace):
        answer = member_client(workspace).get(f"/api/teamos/workspaces/{workspace.slug}/invitations/")
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Only an admin of the workspace sees its invitations and sends them again, as in Plane's Members settings."
        )


@pytest.mark.django_db
class TestResend:
    def resend(self, client, workspace, invitation_id):
        return client.post(f"/api/teamos/workspaces/{workspace.slug}/invitations/{invitation_id}/resend/")

    def test_a_new_invitation_replaces_the_earlier_one(
        self, workspace, session_client, create_user, django_capture_on_commit_callbacks
    ):
        old = invite(workspace, days_ago=3, role=5)
        with patch(MAIL_INVITATION) as mail, django_capture_on_commit_callbacks(execute=True):
            answer = self.resend(session_client, workspace, old.id)
        assert answer.status_code == 200
        new = WorkspaceMemberInvite.objects.get(workspace=workspace, email=GUEST)
        assert new.id != old.id and new.token != old.token
        assert (new.role, new.created_by_id) == (5, create_user.id)
        assert timezone.now() - new.created_at < datetime.timedelta(minutes=1)
        assert not WorkspaceMemberInvite.objects.filter(pk=old.pk).exists()
        assert WorkspaceMemberInvite.all_objects.get(pk=old.pk).deleted_at is not None
        body = answer.json()
        assert body["message"] == (
            f"A new invitation was sent to {GUEST}, valid for 7 days. The link in the earlier email no longer works."
        )
        assert (body["invitation"]["id"], body["invitation"]["expired"], body["valid_days"]) == (str(new.id), False, 7)
        mail.assert_called_once()
        assert mail.call_args.args[:3] == (GUEST, workspace.id, new.token)
        row = Audit.objects.get(action=RESENT)
        assert (row.area, row.actor_user_id, row.summary) == (
            "workspace",
            create_user.id,
            f"Sent the invitation to {GUEST} again",
        )
        assert (row.before["id"], row.after["id"]) == (str(old.id), str(new.id))

    def test_the_earlier_link_stops_working(self, workspace, session_client):
        old = invite(workspace, days_ago=1)
        with patch(MAIL_INVITATION):
            self.resend(session_client, workspace, old.id)
        gone = APIClient().get(join(workspace, old))
        assert gone.status_code == 410 and gone.json()["error_code"] == "INVITATION_GONE"

    def test_an_expired_invitation_is_renewed(self, workspace, session_client):
        old = invite(workspace, days_ago=10)
        with patch(MAIL_INVITATION):
            answer = self.resend(session_client, workspace, old.id)
        assert answer.status_code == 200
        new = WorkspaceMemberInvite.objects.get(workspace=workspace, email=GUEST)
        assert APIClient().get(join(workspace, new)).status_code == 200

    def test_one_that_is_gone_is_refused_with_the_reason(self, workspace, session_client):
        old = invite(workspace)
        WorkspaceMemberInvite.objects.filter(pk=old.pk).delete()
        answer = self.resend(session_client, workspace, old.id)
        assert answer.status_code == 404
        assert answer.json()["error"] == (
            "This invitation is no longer there: it was removed, answered or sent again. Reload the page."
        )

    def test_a_member_s_address_is_refused_and_the_invitation_stays(self, workspace, session_client):
        member_client(workspace)
        old = invite(workspace, "member@teamos.invalid")
        answer = self.resend(session_client, workspace, old.id)
        assert answer.status_code == 409
        assert answer.json()["error"] == (
            "member@teamos.invalid is already a member of this workspace: remove the invitation instead."
        )
        assert WorkspaceMemberInvite.objects.filter(pk=old.pk).exists()

    def test_someone_who_is_not_an_admin_is_refused(self, workspace):
        old = invite(workspace)
        answer = self.resend(member_client(workspace), workspace, old.id)
        assert answer.status_code == 403
        assert WorkspaceMemberInvite.objects.filter(pk=old.pk).exists()


@pytest.mark.django_db
class TestRemoveExpired:
    def test_the_job_removes_expired_ones_and_writes_why(self, workspace):
        stale = invite(workspace, "stale@teamos.invalid", days_ago=8, accepted=True)
        fresh = invite(workspace, "fresh@teamos.invalid", days_ago=6)
        assert jobs.run_for(workspace, ["remove expired invitations"]) == {"remove expired invitations": 1}
        assert list(WorkspaceMemberInvite.objects.filter(workspace=workspace)) == [fresh]
        assert WorkspaceMemberInvite.all_objects.get(pk=stale.pk).deleted_at is not None
        row = Audit.objects.get(action=EXPIRED)
        assert (row.area, row.actor_user_id, row.actor_name, row.entity_id) == ("workspace", None, "System", stale.id)
        assert row.summary == f"Removed the invitation to stale@teamos.invalid: it expired on {day_after_7(stale)}"
        assert (row.before["email"], row.before["accepted"], row.before["role"]) == ("stale@teamos.invalid", True, 15)

    def test_nothing_to_remove(self, workspace):
        invite(workspace, days_ago=1)
        assert jobs.run_for(workspace, ["remove expired invitations"]) == {"remove expired invitations": 0}
        assert not Audit.objects.filter(action=EXPIRED).exists()
