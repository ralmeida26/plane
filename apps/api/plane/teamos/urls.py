# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The TeamOS API, served under /api/teamos/ (plane/urls.py includes it)."""

from django.urls import path, re_path

from .people import Chart, PeopleList, PersonDetail, PersonLine, PlannedMove
from .designations import Designations, MemberDesignation
from .intake_templates import IntakeTemplateDetail, IntakeTemplateList
from .task_types import TaskTypeDetail, TaskTypeList
from .tasks_project import TasksProjectEndpoint
from .tickets import BulkReassign, FilterDetail, FilterList, SearchEndpoint
from .task_board import TaskComments, TaskDetail, TaskList, TaskMeta, TaskRelease, TaskRestore, TaskTake
from .admin import AdminSetup
from .dashboards import DashboardDetail, DashboardList, WidgetData, WidgetDetail, WidgetList
from .intake_hooks import HookDeliveries, HookDelivery, HookDeliveryDetail, HookDetail, HookList, HookSecret
from .intake_pull import HookPull
from .surveys import SurveyJob, SurveyJobAction, SurveysSetupEndpoint
from .notify import NotificationPrefs, Notifications, NotificationsRead
from .task_rules import RunRules
from . import task_notices  # noqa: F401  (its jobs join "Run the rules now" in this process too)
from .work_tasks import IntakeSubmit
from .work_item_templates import TemplateDetail, TemplateList
from .views import (
    AuditEndpoint,
    InstanceAdminsEndpoint,
    MemberReactivate,
    InvitationList,
    InvitationResend,
    MyAccessEndpoint,
    NoSuchEndpoint,
    SettingsEndpoint,
    TeamosEndpoint,
    WorkItemFieldsEndpoint,
)
from .instance import InstanceDepartments, InstanceLevels, InstancePeople, InstanceRoles, WorkspaceLimit
from .structure import (
    DepartmentDetail,
    DepartmentList,
    DepartmentMerge,
    DepartmentSplit,
    LevelDetail,
    LevelLadder,
    LevelList,
    LevelOrder,
    RoleDetail,
    RoleList,
    StructureRead,
    StructureTree,
)

urlpatterns = [
    path("", TeamosEndpoint.as_view(), name="teamos"),
    # God mode (instance.py): Plane reads God mode's session for an address with "instances" in it
    path("instances/workspace-limit/", WorkspaceLimit.as_view(), name="teamos-workspace-limit"),
    path("instances/people/", InstancePeople.as_view(), name="teamos-instance-people"),
    path("instances/structure/departments/", InstanceDepartments.as_view(), name="teamos-instance-departments"),
    path("instances/structure/levels/", InstanceLevels.as_view(), name="teamos-instance-levels"),
    path("instances/structure/roles/", InstanceRoles.as_view(), name="teamos-instance-roles"),
    path("workspaces/<str:slug>/me/", MyAccessEndpoint.as_view(), name="teamos-me"),
    path("workspaces/<str:slug>/audit/", AuditEndpoint.as_view(), name="teamos-audit"),
    # The workspace's own settings, each change audited (workspace_settings.py).
    path("workspaces/<str:slug>/settings/", SettingsEndpoint.as_view(), name="teamos-settings"),
    # Plane's Members settings: whose place is locked and reactivating (members.py), when each invitation expires and
    # "Resend invite" (invitations.py).
    path("workspaces/<str:slug>/instance-admins/", InstanceAdminsEndpoint.as_view(), name="teamos-instance-admins"),
    path(
        "workspaces/<str:slug>/members/<uuid:user_id>/reactivate/",
        MemberReactivate.as_view(),
        name="teamos-member-reactivate",
    ),
    path("workspaces/<str:slug>/invitations/", InvitationList.as_view(), name="teamos-invitations"),
    path(
        "workspaces/<str:slug>/invitations/<uuid:invitation_id>/resend/",
        InvitationResend.as_view(),
        name="teamos-invitation-resend",
    ),
    # Structure: levels, departments, roles and their settings (structure.py).
    path("workspaces/<str:slug>/structure/", StructureRead.as_view(), name="teamos-structure"),
    path("workspaces/<str:slug>/structure/tree/", StructureTree.as_view(), name="teamos-structure-tree"),
    path("workspaces/<str:slug>/structure/levels/", LevelList.as_view(), name="teamos-levels"),
    path("workspaces/<str:slug>/structure/levels/order/", LevelOrder.as_view(), name="teamos-level-order"),
    path("workspaces/<str:slug>/structure/levels/ladder/", LevelLadder.as_view(), name="teamos-level-ladder"),
    path("workspaces/<str:slug>/structure/levels/<uuid:level_id>/", LevelDetail.as_view(), name="teamos-level"),
    path("workspaces/<str:slug>/structure/departments/", DepartmentList.as_view(), name="teamos-departments"),
    path(
        "workspaces/<str:slug>/structure/departments/<uuid:department_id>/",
        DepartmentDetail.as_view(),
        name="teamos-department",
    ),
    path(
        "workspaces/<str:slug>/structure/departments/<uuid:department_id>/merge/",
        DepartmentMerge.as_view(),
        name="teamos-department-merge",
    ),
    path(
        "workspaces/<str:slug>/structure/departments/<uuid:department_id>/split/",
        DepartmentSplit.as_view(),
        name="teamos-department-split",
    ),
    path("workspaces/<str:slug>/structure/roles/", RoleList.as_view(), name="teamos-roles"),
    path("workspaces/<str:slug>/structure/roles/<uuid:role_id>/", RoleDetail.as_view(), name="teamos-role"),
    # Work item templates of a project (work_item_templates.py)
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/templates/",
        TemplateList.as_view(),
        name="teamos-templates",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/templates/<uuid:template_id>/",
        TemplateDetail.as_view(),
        name="teamos-template",
    ),
    # Inbound webhooks (intake_hooks.py): a project's hooks, their delivery log, and the address another system
    # delivers to
    path("workspaces/<str:slug>/projects/<uuid:project_id>/hooks/", HookList.as_view(), name="teamos-hooks"),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/",
        HookDetail.as_view(),
        name="teamos-hook",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/secret/",
        HookSecret.as_view(),
        name="teamos-hook-secret",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/pull/",
        HookPull.as_view(),
        name="teamos-hook-pull",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/deliveries/",
        HookDeliveries.as_view(),
        name="teamos-hook-deliveries",
    ),
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/hooks/<uuid:hook_id>/deliveries/<uuid:delivery_id>/",
        HookDeliveryDetail.as_view(),
        name="teamos-hook-delivery-detail",
    ),
    path("hooks/<uuid:hook_id>/", HookDelivery.as_view(), name="teamos-hook-delivery"),
    # A work item's template fields (work_items.py)
    path(
        "workspaces/<str:slug>/projects/<uuid:project_id>/work-items/<uuid:issue_id>/fields/",
        WorkItemFieldsEndpoint.as_view(),
        name="teamos-work-item-fields",
    ),
    # Task types and intake templates (task_types.py, intake_templates.py)
    path("workspaces/<str:slug>/task-types/", TaskTypeList.as_view(), name="teamos-task-types"),
    path("workspaces/<str:slug>/task-types/<uuid:type_id>/", TaskTypeDetail.as_view(), name="teamos-task-type"),
    path("workspaces/<str:slug>/intake-templates/", IntakeTemplateList.as_view(), name="teamos-intake-templates"),
    path(
        "workspaces/<str:slug>/intake-templates/<uuid:template_id>/",
        IntakeTemplateDetail.as_view(),
        name="teamos-intake-template",
    ),
    # The Tasks project, tasks and intakes (tasks_project.py, work_tasks.py)
    path("workspaces/<str:slug>/tasks/project/", TasksProjectEndpoint.as_view(), name="teamos-tasks-project"),
    path("workspaces/<str:slug>/tasks/", TaskList.as_view(), name="teamos-tasks"),
    path("workspaces/<str:slug>/tasks/bulk-reassign/", BulkReassign.as_view(), name="teamos-bulk-reassign"),
    # What the Tasks page reads and changes (task_board.py)
    path("workspaces/<str:slug>/tasks/meta/", TaskMeta.as_view(), name="teamos-tasks-meta"),
    path("workspaces/<str:slug>/tasks/<uuid:task_id>/", TaskDetail.as_view(), name="teamos-task"),
    path("workspaces/<str:slug>/tasks/<uuid:task_id>/take/", TaskTake.as_view(), name="teamos-task-take"),
    path("workspaces/<str:slug>/tasks/<uuid:task_id>/release/", TaskRelease.as_view(), name="teamos-task-release"),
    path("workspaces/<str:slug>/tasks/<uuid:task_id>/comments/", TaskComments.as_view(), name="teamos-task-comments"),
    path("workspaces/<str:slug>/tasks/<uuid:task_id>/restore/", TaskRestore.as_view(), name="teamos-task-restore"),
    # The task rules, now (task_rules.py)
    path("workspaces/<str:slug>/rules/run/", RunRules.as_view(), name="teamos-rules-run"),
    path("workspaces/<str:slug>/admin/setup/", AdminSetup.as_view(), name="teamos-admin-setup"),
    # The inbox (notify.py)
    path("workspaces/<str:slug>/notifications/", Notifications.as_view(), name="teamos-notifications"),
    path("workspaces/<str:slug>/notifications/read/", NotificationsRead.as_view(), name="teamos-notifications-read"),
    path("workspaces/<str:slug>/notifications/prefs/", NotificationPrefs.as_view(), name="teamos-notification-prefs"),
    # Ticket search and saved filters (tickets.py)
    path("workspaces/<str:slug>/dashboards/", DashboardList.as_view(), name="teamos-dashboards"),
    path("workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/", DashboardDetail.as_view(), name="teamos-dashboard"),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/",
        WidgetList.as_view(),
        name="teamos-dashboard-widgets",
    ),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/<uuid:widget_id>/",
        WidgetDetail.as_view(),
        name="teamos-dashboard-widget",
    ),
    path(
        "workspaces/<str:slug>/dashboards/<uuid:dashboard_id>/widgets/<uuid:widget_id>/data/",
        WidgetData.as_view(),
        name="teamos-dashboard-widget-data",
    ),
    path("workspaces/<str:slug>/search/", SearchEndpoint.as_view(), name="teamos-search"),
    path("workspaces/<str:slug>/filters/", FilterList.as_view(), name="teamos-filters"),
    path("workspaces/<str:slug>/filters/<uuid:filter_id>/", FilterDetail.as_view(), name="teamos-filter"),
    path(
        "workspaces/<str:slug>/intake-templates/<uuid:template_id>/submit/",
        IntakeSubmit.as_view(),
        name="teamos-intake-submit",
    ),
    # People (people.py)
    path("workspaces/<str:slug>/chart/", Chart.as_view(), name="teamos-chart"),
    # Designations on the Members page (designations.py)
    path("workspaces/<str:slug>/designations/", Designations.as_view(), name="teamos-designations"),
    path(
        "workspaces/<str:slug>/designations/members/<uuid:user_id>/",
        MemberDesignation.as_view(),
        name="teamos-member-designation",
    ),
    path("workspaces/<str:slug>/people/", PeopleList.as_view(), name="teamos-people"),
    path("workspaces/<str:slug>/people/<uuid:person_id>/", PersonDetail.as_view(), name="teamos-person"),
    path("workspaces/<str:slug>/people/<uuid:person_id>/line/", PersonLine.as_view(), name="teamos-person-line"),
    path(
        "workspaces/<str:slug>/people/<uuid:person_id>/planned-move/",
        PlannedMove.as_view(),
        name="teamos-person-planned-move",
    ),
    # Survey jobs, a module a company turns on (surveys.py)
    path("workspaces/<str:slug>/surveys/setup/", SurveysSetupEndpoint.as_view(), name="teamos-surveys-setup"),
    path("workspaces/<str:slug>/surveys/jobs/<str:job>/", SurveyJob.as_view(), name="teamos-survey-job"),
    path(
        "workspaces/<str:slug>/surveys/jobs/<str:job>/pick/",
        SurveyJobAction.as_view(action="pick"),
        name="teamos-survey-job-pick",
    ),
    path(
        "workspaces/<str:slug>/surveys/jobs/<str:job>/submit/",
        SurveyJobAction.as_view(action="submit"),
        name="teamos-survey-job-submit",
    ),
    path(
        "workspaces/<str:slug>/surveys/jobs/<str:job>/release/",
        SurveyJobAction.as_view(action="release"),
        name="teamos-survey-job-release",
    ),
    # Last: any other address under /api/teamos/ gets a 404 in TeamOS's error shape.
    re_path(r"^.*$", NoSuchEndpoint.as_view(), name="teamos-no-such-endpoint"),
]
