# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""How long TeamOS keeps the audit trail, the notifications and the hooks' deliveries (retention.py): each a
workspace setting in days, removed by a scheduled job of its own."""

import datetime
import hashlib
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.db.models import State
from plane.teamos import audit, jobs, retention
from plane.teamos.models import Audit, IntakeDelivery, IntakeHook, Notification, Setting
from plane.teamos.permissions import workspace_today

NOTIFICATIONS, DELIVERIES, AUDIT = "remove old notifications", "remove old deliveries", "remove old audit rows"


def aged(row, days):
    """Make a row days days old."""
    type(row).objects.filter(id=row.id).update(created_at=timezone.now() - datetime.timedelta(days=days))
    return row


def notice(ws, user, days, kind="assigned", issue=None, key=None):
    row = Notification.objects.create(
        workspace=ws, user=user, kind=kind, title="A notice", issue=issue, dedupe_key=key or f"{kind}:{days}"
    )
    return aged(row, days)


def run(ws, name):
    return jobs.run_for(ws, [name])[name]


@pytest.mark.django_db
class TestNotifications:
    def test_those_older_than_the_setting_go(self, rules):
        ws, hugo = rules["ws"], rules["handler"]
        old, recent = notice(ws, hugo, 91), notice(ws, hugo, 89)
        assert run(ws, NOTIFICATIONS) == 1
        assert not Notification.objects.filter(id=old.id).exists()
        assert Notification.objects.filter(id=recent.id).exists()
        assert run(ws, NOTIFICATIONS) == 0

    def test_read_or_not(self, rules):
        ws = rules["ws"]
        read = notice(ws, rules["handler"], 100, key="read")
        Notification.objects.filter(id=read.id).update(read_at=timezone.now())
        notice(ws, rules["handler"], 100, key="unread")
        assert run(ws, NOTIFICATIONS) == 2

    def test_an_overdue_notice_stays_while_its_work_item_is_open(self, rules):
        """The overdue rule tells once per task and deadline by the notification it finds: removed while the task
        is still overdue, it would tell again on the next pass."""
        ws, hugo, van, own = rules["ws"], rules["handler"], rules["van"], rules["own"]
        open_one = notice(ws, hugo, 200, "overdue", van, key="overdue:van")
        done = State.objects.get(project=rules["project"], group="completed")
        own.state = done
        own.save()
        closed_one = notice(ws, hugo, 200, "overdue", own, key="overdue:own")
        other_kind = notice(ws, hugo, 200, "assigned", van, key="assigned:van")
        assert run(ws, NOTIFICATIONS) == 2
        assert list(Notification.objects.filter(workspace=ws).values_list("id", flat=True)) == [open_one.id]
        assert not Notification.objects.filter(id__in=[closed_one.id, other_kind.id]).exists()

    def test_zero_keeps_them_for_ever(self, rules):
        ws = rules["ws"]
        Setting.objects.create(workspace=ws, key="notification_days", value=0)
        notice(ws, rules["handler"], 4000)
        assert run(ws, NOTIFICATIONS) == 0
        assert Notification.objects.filter(workspace=ws).count() == 1

    def test_a_pass_removes_at_most_a_batch(self, rules):
        ws = rules["ws"]
        for n in range(3):
            notice(ws, rules["handler"], 100, key=f"old:{n}")
        with patch.object(retention, "BATCH", 2):
            assert run(ws, NOTIFICATIONS) == 2
            assert run(ws, NOTIFICATIONS) == 1


@pytest.mark.django_db
class TestDeliveries:
    def test_those_older_than_the_setting_go(self, rules):
        ws = rules["ws"]
        hook = IntakeHook.objects.create(
            workspace=ws,
            project=rules["project"],
            name="Garage",
            secret_hash=hashlib.sha256(b"not a real secret").hexdigest(),
            secret_hint="cret",
            secret_made_at=timezone.now(),
        )
        old, recent = (
            aged(IntakeDelivery.objects.create(workspace=ws, hook=hook, status=201, result="created"), days)
            for days in (31, 29)
        )
        assert run(ws, DELIVERIES) == 1
        assert list(IntakeDelivery.objects.values_list("id", flat=True)) == [recent.id]
        Setting.objects.create(workspace=ws, key="delivery_days", value=0)
        aged(recent, 4000)
        assert run(ws, DELIVERIES) == 0
        assert old.id not in IntakeDelivery.objects.values_list("id", flat=True)


@pytest.mark.django_db
class TestAudit:
    def change(self, ws, days, summary):
        return aged(audit.record(ws, None, "chart", "moved", "person", None, summary), days)

    def test_the_trail_is_kept_for_ever_by_default(self, rules):
        ws = rules["ws"]
        self.change(ws, 4000, "A move long ago")
        assert run(ws, AUDIT) == 0
        assert Audit.objects.filter(workspace=ws, summary="A move long ago").exists()

    def test_with_a_setting_old_changes_go_and_one_row_says_so(self, rules):
        ws = rules["ws"]
        Setting.objects.create(workspace=ws, key="audit_days", value=30)
        for n in range(2):
            self.change(ws, 31, f"Old move {n}")
        self.change(ws, 29, "Recent move")
        assert run(ws, AUDIT) == 2
        assert not Audit.objects.filter(workspace=ws, summary__startswith="Old move").exists()
        assert Audit.objects.filter(workspace=ws, summary="Recent move").exists()
        row = Audit.objects.get(workspace=ws, action=retention.TRIMMED)
        before = retention.cutoff(ws, workspace_today(ws), 30)
        assert row.actor_user is None and row.area == "settings" and row.entity_type == "audit"
        assert row.summary == (
            f"Removed 2 changes older than {retention.day(before, ws)} from the audit trail: it keeps 30 days"
        )
        assert row.before == {"removed": 2, "older_than": before.isoformat(), "audit_days": 30}
        # The next pass of the day finds nothing, and writes nothing.
        assert run(ws, AUDIT) == 0
        assert Audit.objects.filter(workspace=ws, action=retention.TRIMMED).count() == 1


@pytest.mark.django_db
class TestTheCut:
    def test_it_is_the_start_of_the_workspaces_day(self, rules):
        ws = rules["ws"]
        ws.timezone = "Asia/Kolkata"
        moment = retention.cutoff(ws, datetime.date(2026, 12, 13), 30)
        assert moment.isoformat() == "2026-11-13T00:00:00+05:30"
        assert retention.day(moment, ws) == "13 November 2026"

    def test_the_jobs_are_registered(self):
        assert {NOTIFICATIONS, DELIVERIES, AUDIT} <= set(jobs.JOBS)
