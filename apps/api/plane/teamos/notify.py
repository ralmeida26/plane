# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The TeamOS inbox: TeamOS tells a person once about each event that concerns them. Rebuilt from test-plane's
org/notify.py (custom_notification, custom_notification_pref; here teamos_notification, teamos_notification_pref).

  GET   /api/teamos/workspaces/<slug>/notifications/?unread=1&limit=   my inbox, newest first, and the unread count
  POST  /api/teamos/workspaces/<slug>/notifications/read/              {"ids": [...]} or {"all": true}
  GET   /api/teamos/workspaces/<slug>/notifications/prefs/             my channel and the kinds I switched off
  PATCH /api/teamos/workspaces/<slug>/notifications/prefs/             {"channel": "in_app|email|both", "muted": [...]}

Plane keeps its own notifications (its Inbox: assignments, mentions and comments made by people in Plane's screens).
This inbox covers what the company's rules add, including what Plane never tells anyone: changes TeamOS's system
user makes, deadlines, escalations and the org chart. Each person chooses in the app, email or both; the choice is
kept with every notification, but no email is sent yet, as in test-plane.

Who sends what: task_notices.py (people's changes to tasks, deadlines, a new manager), task_rules.py (what the rules
do themselves) and work_tasks.py (a new task in a department's queue).
"""

import uuid

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from .errors import TeamosError
from .models import Notification, NotificationPref
from .models.activity import Channel
from .plane import WorkspaceMember
from .views import WorkspaceEndpoint

# kind: (its name on the preferences, what sends it)
KINDS = {
    "assigned": ("Assigned to me", "A task gets you as its owner."),
    "reassigned": ("Reassigned", "A task you own goes to someone else, or someone else's task comes to you."),
    "due_tomorrow": ("Due tomorrow", "An open task of yours has its deadline tomorrow."),
    "overdue": ("Overdue", "An open task of yours, or of a department you lead, is past its deadline."),
    "mentioned": ("Mentioned", "Someone mentions you in a comment on a task."),
    "done": ("My task done", "A task you made is completed by someone else."),
    "manager_changed": ("My manager changed", "The org chart gives you another manager."),
    "escalated": ("Escalation", "An overdue task is escalated to you."),
    "queue": ("New in my department's queue", "A task without an owner lands in the queue of a department you lead."),
}
CHANNELS = {Channel.IN_APP: "In the app", Channel.EMAIL: "Email", Channel.BOTH: "Both"}
EMAIL_NOTE = "Email is not sent yet: your choice is kept, and applies when email is switched on."
TITLE_LIMIT, BODY_LIMIT = 300, 2000
DEFAULT_LIMIT, MOST = 50, 200


def prefs_of(workspace, user_id):
    row = NotificationPref.objects.filter(workspace=workspace, user_id=user_id).first()
    return {
        "channel": row.channel if row else Channel.IN_APP,
        "muted": [k for k in (row.muted if row else []) if k in KINDS],
    }


def tell(workspace, user_id, kind, title, body=None, issue=None, link=None, dedupe=None):
    """Put one notification in a person's inbox, unless they switched that kind off, were told already (the same
    dedupe key), are not an active member of the workspace, or are a bot (TeamOS's system user). link: an address
    inside the workspace, such as "teamos/chart/", for a notification about no work item. True when one was put."""
    if user_id is None or kind not in KINDS:
        return False
    if not WorkspaceMember.objects.filter(
        workspace=workspace, member_id=user_id, is_active=True, member__is_bot=False
    ).exists():
        return False
    prefs = prefs_of(workspace, user_id)
    if kind in prefs["muted"]:
        return False
    _, made = Notification.objects.get_or_create(
        workspace=workspace,
        user_id=user_id,
        dedupe_key=dedupe or uuid.uuid4().hex,
        defaults={
            "kind": kind,
            "title": title[:TITLE_LIMIT],
            "body": body[:BODY_LIMIT] if body else None,
            "issue": issue,
            "link": link,
            "channel": prefs["channel"],
        },
    )
    return made


def unread_count(workspace, user_id):
    return Notification.objects.filter(workspace=workspace, user_id=user_id, read_at__isnull=True).count()


def as_dict(workspace, row):
    issue = row.issue if row.issue_id and row.issue and row.issue.deleted_at is None else None
    key = f"{issue.project.identifier}-{issue.sequence_id}" if issue else None
    if key:
        link = f"/{workspace.slug}/browse/{key}/"
    elif row.link:
        link = f"/{workspace.slug}/{row.link.lstrip('/')}"
    else:
        link = None
    return {
        "id": str(row.id),
        "kind": row.kind,
        "kind_label": KINDS.get(row.kind, (row.kind,))[0],
        "title": row.title,
        "body": row.body,
        "task_key": key,
        "link": link,
        "channel": row.channel,
        "created_at": row.created_at.isoformat(),
        "read_at": row.read_at.isoformat() if row.read_at else None,
    }


def inbox(workspace, user_id, unread=False, limit=DEFAULT_LIMIT):
    rows = Notification.objects.filter(workspace=workspace, user_id=user_id)
    if unread:
        rows = rows.filter(read_at__isnull=True)
    rows = rows.select_related("issue", "issue__project").order_by("-created_at")[: max(1, min(limit, MOST))]
    return [as_dict(workspace, row) for row in rows]


def a_limit(text):
    if text in (None, ""):
        return DEFAULT_LIMIT
    try:
        return max(1, min(int(text), MOST))
    except ValueError:
        raise TeamosError(f"limit must be a whole number from 1 to {MOST}.", code="invalid")


def mark_read(workspace, user_id, body):
    rows = Notification.objects.filter(workspace=workspace, user_id=user_id, read_at__isnull=True)
    if isinstance(body, dict) and body.get("all") is True:
        marked = rows.update(read_at=timezone.now())
    else:
        ids = body.get("ids") if isinstance(body, dict) else None
        if not isinstance(ids, list) or not ids:
            raise TeamosError('Send {"ids": [...]} or {"all": true}.', code="invalid")
        try:
            ids = [uuid.UUID(str(value)) for value in ids]
        except ValueError:
            raise TeamosError("ids must be the ids of your notifications.", code="invalid")
        marked = rows.filter(id__in=ids).update(read_at=timezone.now())
    return {"marked": marked, "unread": unread_count(workspace, user_id)}


def prefs_view(workspace, user_id):
    prefs = prefs_of(workspace, user_id)
    return {
        **prefs,
        "channels": [{"key": key, "label": label} for key, label in CHANNELS.items()],
        "email_note": EMAIL_NOTE,
        "kinds": [
            {"key": key, "label": label, "help": text, "on": key not in prefs["muted"]}
            for key, (label, text) in KINDS.items()
        ],
    }


def set_prefs(workspace, user_id, body):
    if not isinstance(body, dict):
        raise TeamosError("Send the preferences as a JSON object.", code="invalid")
    prefs = prefs_of(workspace, user_id)
    if "channel" in body:
        if body["channel"] not in CHANNELS:
            raise TeamosError("channel must be in_app, email or both.", code="invalid")
        prefs["channel"] = body["channel"]
    if "muted" in body:
        muted = body["muted"]
        if not isinstance(muted, list) or any(kind not in KINDS for kind in muted):
            raise TeamosError(f"muted must be a list of these kinds: {', '.join(KINDS)}.", code="invalid")
        prefs["muted"] = sorted(set(muted))
    NotificationPref.objects.update_or_create(
        workspace=workspace, user_id=user_id, defaults={"channel": prefs["channel"], "muted": prefs["muted"]}
    )
    return prefs_view(workspace, user_id)


class Notifications(WorkspaceEndpoint):
    """GET /api/teamos/workspaces/<slug>/notifications/: the caller's inbox, newest first, and the unread count."""

    def get(self, request, slug):
        workspace, user_id = self.access.workspace, request.user.id
        limit = a_limit(request.query_params.get("limit"))
        unread = request.query_params.get("unread") == "1"
        return Response(
            {"unread": unread_count(workspace, user_id), "notifications": inbox(workspace, user_id, unread, limit)},
            status=status.HTTP_200_OK,
        )


class NotificationsRead(WorkspaceEndpoint):
    """POST /api/teamos/workspaces/<slug>/notifications/read/: {"ids": [...]} or {"all": true}."""

    def post(self, request, slug):
        return Response(mark_read(self.access.workspace, request.user.id, request.data), status=status.HTTP_200_OK)


class NotificationPrefs(WorkspaceEndpoint):
    """GET and PATCH /api/teamos/workspaces/<slug>/notifications/prefs/: the caller's own."""

    def get(self, request, slug):
        return Response(prefs_view(self.access.workspace, request.user.id), status=status.HTTP_200_OK)

    def patch(self, request, slug):
        return Response(set_prefs(self.access.workspace, request.user.id, request.data), status=status.HTTP_200_OK)
