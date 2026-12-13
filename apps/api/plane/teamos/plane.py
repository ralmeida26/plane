# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Every use of Plane's own models, and of the few helpers we take from Plane, goes through this module.

When a Plane release renames or moves one of these, this file and its tests break, not every file of
ours that uses it. Users are referred to with settings.AUTH_USER_MODEL, as Plane's own models do.
"""

from plane.api.middleware.api_authentication import APIKeyAuthentication
from plane.api.rate_limit import ApiKeyRateThrottle
from plane.app.permissions import ROLE
from plane.authentication.session import BaseSessionAuthentication
from plane.authentication.utils.host import base_host as auth_base_host
from plane.authentication.adapter.error import AUTHENTICATION_ERROR_CODES, AuthenticationException
from plane.bgtasks.workspace_invitation_task import workspace_invitation
from plane.db.models import (
    APIToken,
    Issue,
    IssueActivity,
    IssueAssignee,
    IssueComment,
    Label,
    Profile,
    Project,
    ProjectMember,
    ProjectUserProperty,
    State,
    User,
    UserNotificationPreference,
    Workspace,
    WorkspaceMember,
    WorkspaceMemberInvite,
)
from plane.db.models.session import SessionStore
from plane.license.models import Instance, InstanceAdmin
from plane.license.utils.encryption import decrypt_data, encrypt_data
from plane.license.utils.instance_value import get_configuration_value
from plane.utils.cache import invalidate_cache_directly
from plane.utils.content_validator import validate_html_content
from plane.utils.host import base_host
from plane.utils.exception_logger import log_exception
from plane.utils.url_security import pinned_fetch

__all__ = [
    "APIKeyAuthentication",
    "APIToken",
    "AUTHENTICATION_ERROR_CODES",
    "ApiKeyRateThrottle",
    "AuthenticationException",
    "BaseSessionAuthentication",
    "ROLE",
    "Issue",
    "Instance",
    "InstanceAdmin",
    "IssueActivity",
    "IssueAssignee",
    "IssueComment",
    "Label",
    "Profile",
    "Project",
    "ProjectMember",
    "ProjectUserProperty",
    "SessionStore",
    "State",
    "User",
    "UserNotificationPreference",
    "Workspace",
    "WorkspaceMember",
    "WorkspaceMemberInvite",
    "add_project_member",
    "auth_base_host",
    "base_host",
    "add_comment",
    "archive_work_item",
    "create_work_item",
    "decrypt_data",
    "encrypt_data",
    "pinned_fetch",
    "restore_work_item",
    "update_work_item",
    "get_configuration_value",
    "invalidate_cache_directly",
    "log_exception",
    "validate_html_content",
    "workspace_invitation",
]


def create_work_item(actor, project, data, origin=None):
    """A work item made as Plane's own create request makes it (IssueViewSet.create in
    app/views/issue/base.py): its serializer, then the activity, webhook and description-version tasks it
    queues, so Plane's history, notifications and webhooks see it as any other. data is what Plane's
    create request takes (name, description_html, state_id, priority, assignee_ids, label_ids, parent_id,
    start_date, target_date). No default assignee is added: a task without an owner waits in its queue.
    Plane's serializer and tasks are imported here, not at the top: Plane's views import TeamOS modules."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueCreateSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.issue_description_version_task import issue_description_version_task
    from plane.bgtasks.webhook_task import model_activity

    serializer = IssueCreateSerializer(
        data=data,
        context={"project_id": project.id, "workspace_id": project.workspace_id, "default_assignee_id": None},
    )
    serializer.is_valid(raise_exception=True)
    # Plane's models take who made them from the request's user (crum); the system user has no request.
    with impersonate(actor):
        serializer.save()
    issue = serializer.instance
    requested = json.dumps(data, cls=DjangoJSONEncoder)
    issue_activity.delay(
        type="issue.activity.created",
        requested_data=requested,
        actor_id=str(actor.id),
        issue_id=str(issue.id),
        project_id=str(project.id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    model_activity.delay(
        model_name="issue",
        model_id=str(issue.id),
        requested_data=data,
        current_instance=None,
        actor_id=actor.id,
        slug=project.workspace.slug,
        origin=origin,
    )
    issue_description_version_task.delay(
        updated_issue=requested, issue_id=str(issue.id), user_id=actor.id, is_creating=True
    )
    return issue


def add_project_member(project, user, role):
    """A member of the project, as Plane's own add-members request makes one (ProjectMemberViewSet.create
    in app/views/project/member.py): a ProjectMember row, or the one they had made active again with the
    role, and the person's ProjectUserProperty, placed first in their sidebar. An active member keeps
    the role they have."""
    from django.db.models import Min

    member = ProjectMember.objects.filter(project=project, member=user).first()
    if member is not None:
        if not member.is_active:
            member.is_active, member.role = True, role
            member.save(update_fields=["is_active", "role"])
    else:
        # bulk_create, as Plane's view: ProjectMember.save() would add a second ProjectUserProperty for someone
        # who had one.
        ProjectMember.objects.bulk_create(
            [ProjectMember(project=project, member=user, role=role, workspace_id=project.workspace_id)]
        )
    if not ProjectUserProperty.objects.filter(project=project, user=user).exists():
        lowest = ProjectUserProperty.objects.filter(workspace_id=project.workspace_id, user=user).aggregate(
            lowest=Min("sort_order")
        )["lowest"]
        ProjectUserProperty.objects.create(
            project=project,
            user=user,
            workspace_id=project.workspace_id,
            sort_order=lowest - 10000 if lowest is not None else 65535,
        )
    return member


def update_work_item(actor, issue, data, origin=None):
    """A change of a work item as Plane's own update request makes it (IssueViewSet.partial_update): its
    current state as IssueDetailSerializer gives it (with the assignee, label and module ids Plane's view
    adds), the serializer, then the activity and webhook tasks, so Plane's history says who changed what."""
    import json

    from crum import impersonate
    from django.contrib.postgres.aggregates import ArrayAgg
    from django.contrib.postgres.fields import ArrayField
    from django.core.serializers.json import DjangoJSONEncoder
    from django.db.models import Q, UUIDField, Value
    from django.db.models.functions import Coalesce
    from django.utils import timezone

    from plane.app.serializers import IssueCreateSerializer, IssueDetailSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.webhook_task import model_activity
    from plane.utils.serializers import writable_data

    def ids(path, keep):
        return Coalesce(ArrayAgg(path, distinct=True, filter=keep), Value([], output_field=ArrayField(UUIDField())))

    current = (
        Issue.objects.filter(pk=issue.pk)
        .annotate(
            label_ids=ids("labels__id", ~Q(labels__id__isnull=True) & Q(label_issue__deleted_at__isnull=True)),
            assignee_ids=ids(
                "assignees__id",
                ~Q(assignees__id__isnull=True)
                & Q(assignees__member_project__is_active=True)
                & Q(issue_assignee__deleted_at__isnull=True),
            ),
            module_ids=ids(
                "issue_module__module_id",
                ~Q(issue_module__module_id__isnull=True)
                & Q(issue_module__module__archived_at__isnull=True)
                & Q(issue_module__deleted_at__isnull=True),
            ),
        )
        .first()
    )
    current_instance = json.dumps(IssueDetailSerializer(current).data, cls=DjangoJSONEncoder)
    serializer = IssueCreateSerializer(current, data=data, partial=True, context={"project_id": issue.project_id})
    serializer.is_valid(raise_exception=True)
    with impersonate(actor):
        serializer.save()
    accepted = writable_data(serializer, data)
    issue_activity.delay(
        type="issue.activity.updated",
        requested_data=json.dumps(accepted, cls=DjangoJSONEncoder),
        actor_id=str(actor.id),
        issue_id=str(issue.pk),
        project_id=str(issue.project_id),
        current_instance=current_instance,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    model_activity.delay(
        model_name="issue",
        model_id=str(issue.pk),
        requested_data=accepted,
        current_instance=current_instance,
        actor_id=actor.id,
        slug=issue.workspace.slug,
        origin=origin,
    )
    return serializer.instance


def add_comment(actor, issue, comment_html, origin=None):
    """A comment as Plane's own comment request makes one (IssueCommentViewSet.create): the serializer, then
    the activity and webhook tasks, so it is in the work item's Activity and notifies its subscribers."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueCommentSerializer
    from plane.bgtasks.issue_activities_task import issue_activity
    from plane.bgtasks.webhook_task import model_activity

    data = {"comment_html": comment_html}
    serializer = IssueCommentSerializer(data=data)
    serializer.is_valid(raise_exception=True)
    with impersonate(actor):
        serializer.save(project_id=issue.project_id, issue_id=issue.pk, actor=actor)
    issue_activity.delay(
        type="comment.activity.created",
        requested_data=json.dumps(serializer.data, cls=DjangoJSONEncoder),
        actor_id=str(actor.id),
        issue_id=str(issue.pk),
        project_id=str(issue.project_id),
        current_instance=None,
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    model_activity.delay(
        model_name="issue_comment",
        model_id=str(serializer.data["id"]),
        requested_data=data,
        current_instance=None,
        actor_id=actor.id,
        slug=issue.workspace.slug,
        origin=origin,
    )
    return serializer.instance


def archive_work_item(actor, issue, origin=None, automation=False):
    """A closed work item archived as Plane's own "Archive" does it (IssueArchiveViewSet.archive): the activity
    task first, with the work item as it was, then archived_at set to today. automation: Plane's history says
    "Plane has archived the issue", as for its own automatic archiving, instead of the actor's archive."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueSerializer
    from plane.bgtasks.issue_activities_task import issue_activity

    today = timezone.now().date()
    issue_activity.delay(
        type="issue.activity.updated",
        requested_data=json.dumps({"archived_at": str(today), "automation": automation}),
        actor_id=str(actor.id),
        issue_id=str(issue.id),
        project_id=str(issue.project_id),
        current_instance=json.dumps(IssueSerializer(issue).data, cls=DjangoJSONEncoder),
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    issue.archived_at = today
    with impersonate(actor):
        issue.save()
    return issue


def restore_work_item(actor, issue, origin=None):
    """An archived work item brought back as Plane's own "Restore" does it (IssueArchiveViewSet.unarchive):
    the activity task first, with the work item as it was, then archived_at cleared."""
    import json

    from crum import impersonate
    from django.core.serializers.json import DjangoJSONEncoder
    from django.utils import timezone

    from plane.app.serializers import IssueSerializer
    from plane.bgtasks.issue_activities_task import issue_activity

    issue_activity.delay(
        type="issue.activity.updated",
        requested_data=json.dumps({"archived_at": None}),
        actor_id=str(actor.id),
        issue_id=str(issue.id),
        project_id=str(issue.project_id),
        current_instance=json.dumps(IssueSerializer(issue).data, cls=DjangoJSONEncoder),
        epoch=int(timezone.now().timestamp()),
        notification=True,
        origin=origin,
    )
    issue.archived_at = None
    with impersonate(actor):
        issue.save()
    return issue
