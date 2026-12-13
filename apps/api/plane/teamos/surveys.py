# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Survey jobs: a module, off until a company turns it on, on a project it picks (SRV in test-plane).

Rebuilt from test-plane's surveyor/survey.sh, which clocked a surveyor in and out of a job through Plane's
public API (pick, submit, release, show), and org/surveyor.py, which refused any priority on the Surveyor
project's work items. Here the module's project is a teamos_setting row (key KEY), picked by an admin of the
workspace in Admin › Set up, as for the Tasks project (tasks_project.py); with none, the module is off.

A survey job is a work item of that project. States are found by Plane's group, not their names, as survey.sh
did: a job ready for survey is in an Unstarted state (the project's default one, else the first), "In survey" is
the first Started state, and Submitted the first Completed one.

  pick     a member of the project clocks in: they are added to the assignees (whoever is assigned stays), the
           job goes to the Started state and, when it has none, gets today as its start date. An admin of the
           project may clock in another member ("surveyor": their email), as survey.sh's pick named one.
           Ready for survey: anyone of the project may pick it. In survey with no open visit: only its last
           surveyor, for another visit. In any other state: only someone assigned to it. A Completed or
           Cancelled job, or one somebody else is clocked in on, is refused with the reason.
  submit   the visit ends ("submitted"), the job goes to the Completed state (Plane stamps completed_at).
  release  the visit ends ("released"), the job goes back to ready for survey, and the surveyor comes off the
           assignees, unless they were assigned before the pick.
  show     the job, its surveyor and its visits with their times.

Each visit is a teamos_survey_visit row, with its times and how it ended (the Survey KPI is a dashboard of
general measures, widgets.py, which reads Plane's record of state changes instead); a comment that mentions
the surveyor, "Clocked in by @name." and "Clocked out by @name, assessment submitted." / "Released by @name,
back to the queue.", tells the people of the job in Plane's own Activity, as test-plane's comments did. Submit
and release are for the visit's surveyor, or an admin of the project or of the workspace. A job is locked while
it changes, so two picks at the same moment take turns.

The endpoints take Plane's session, or a person's API key in X-Api-Key with Plane's own limit for keys, so a
surveyor's app or teamos/tools/survey.sh calls them as survey.sh called Plane's public API.

A survey job has no priority (priority_refusal): Plane's create views (through work_items.check_create), an
inbound webhook's delivery and Plane's update views (marked lines in apps/api/plane/app/views/issue/base.py and
apps/api/plane/api/views/issue.py) refuse any other priority than None with the reason, error_code
SURVEY_NO_PRIORITY, as test-plane's proxy did.
"""

import html
import re
import uuid

from django.db import transaction
from django.db.models import Max
from django.db.models.functions import Lower
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from .errors import TeamosError
from .field_values import person_name
from .models import Setting, SurveyVisit
from .models.surveys import VisitEnd
from .plane import (
    ROLE,
    APIKeyAuthentication,
    ApiKeyRateThrottle,
    APIToken,
    BaseSessionAuthentication,
    Issue,
    IssueAssignee,
    Project,
    State,
    User,
    add_comment,
    update_work_item,
)
from .views import WorkspaceEndpoint
from .work_item_templates import can_edit
from .work_items import project_role

KEY = "survey_project"
ORIGIN = "teamos-surveys"
NO_PRIORITY = "SURVEY_NO_PRIORITY"
# The state groups a survey project needs, with the words for them.
GROUPS = {"unstarted": "Todo", "started": "In Progress", "completed": "Done"}
WORK_ITEM_KEY = re.compile(r"^([A-Za-z0-9]+)-(\d+)$")
OFF = "Survey jobs are off in this workspace: an admin of the workspace turns them on in Admin › Set up."
ONLY_ADMINS = "Only an admin of the workspace turns survey jobs on or off, and picks their project."


# ---- the module and its project ------------------------------------------------------------------------
def project_of(workspace):
    """The survey project, or None: the module is off (none picked, or it was archived since)."""
    row = Setting.objects.filter(workspace=workspace, key=KEY).first()
    project_id = row.value.get("project_id") if row and isinstance(row.value, dict) else None
    if not project_id:
        return None
    return Project.objects.filter(id=project_id, workspace=workspace, archived_at__isnull=True).first()


def states_of(project):
    """{group: state}: the first state of each group, and for "unstarted" the project's default one if it is in
    that group (where a released job goes back to)."""
    out = {}
    for state in State.objects.filter(project=project).exclude(group="triage").order_by("sequence"):
        if state.group == "unstarted" and state.default:
            out["unstarted"] = state
        out.setdefault(state.group, state)
    return out


def missing_groups(states):
    return [name for group, name in GROUPS.items() if group not in states]


def no_states(project, missing):
    return (
        f"The {project.name} project has no state in Plane's "
        + ", ".join(f'"{name}"' for name in missing)
        + f" group: add {'one' if len(missing) == 1 else 'them'} in the project's settings, under States."
    )


def project_dict(project):
    """The survey project: its state groups with no state (missing), the state a released job goes back to
    (ready), and where a new work item of the project starts (starts_in), which is ready for survey only when it
    is that one: Plane gives a new project Backlog as its default state."""
    if project is None:
        return None
    states = states_of(project)
    default = State.objects.filter(project=project, default=True).first()
    ready = states.get("unstarted")
    return {
        "id": project.id,
        "name": project.name,
        "identifier": project.identifier,
        "missing": missing_groups(states),
        "ready": ready.name if ready else None,
        "starts_in": {"name": default.name, "ready": default.group == "unstarted"} if default else None,
    }


def setup_of(access):
    out = {"project": project_dict(project_of(access.workspace)), "can_set_up": access.is_admin}
    if access.is_admin:
        out["projects"] = [
            {"id": p.id, "name": p.name, "identifier": p.identifier}
            for p in Project.objects.filter(workspace=access.workspace, archived_at__isnull=True).order_by(
                Lower("name")
            )
        ]
    return out


def set_up(access, body):
    """Turn the module on for a project, move it to another, or turn it off (project_id null)."""
    from . import tasks_project

    if not access.is_admin:
        raise TeamosError(ONLY_ADMINS, code="not_allowed", status=403)
    if not isinstance(body, dict) or "project_id" not in body:
        raise TeamosError(
            'Send {"project_id": …} to turn survey jobs on for a project, or {"project_id": null} to turn them off.',
            code="invalid",
            status=400,
        )
    with transaction.atomic():
        was = project_of(access.workspace)
        if not body["project_id"]:
            Setting.objects.filter(workspace=access.workspace, key=KEY).delete()
            if was is not None:
                access.record(
                    "settings",
                    "surveys_turned_off",
                    "project",
                    was.id,
                    f"Turned survey jobs off; the work items of the {was.name} project, and their visits, stay",
                    before={"project": was.name},
                )
            out = setup_of(access)
            out["done"] = "Survey jobs are off." if was is not None else "Survey jobs were already off."
            return out
        project = Project.objects.filter(
            id=body["project_id"], workspace=access.workspace, archived_at__isnull=True
        ).first()
        if project is None:
            raise TeamosError(
                "The project chosen is not one of this workspace's (or it was archived): reload the page and choose "
                "again.",
                code="invalid",
                status=400,
                fields={"project_id": "Choose a project."},
            )
        tasks = tasks_project.project_of(access.workspace)
        if tasks is not None and tasks.id == project.id:
            raise TeamosError(
                f"The {project.name} project is the Tasks project: survey jobs need a project of their own.",
                code="invalid",
                status=400,
                fields={"project_id": "Choose another project."},
            )
        missing = missing_groups(states_of(project))
        if missing:
            raise TeamosError(
                no_states(project, missing) + " Then turn survey jobs on again.", code="invalid", status=400
            )
        Setting.objects.update_or_create(
            workspace=access.workspace, key=KEY, defaults={"value": {"project_id": str(project.id)}}
        )
        if was is None or was.id != project.id:
            access.record(
                "settings",
                "surveys_turned_on" if was is None else "surveys_project_changed",
                "project",
                project.id,
                f"Turned survey jobs on, in the {project.name} project"
                if was is None
                else f"Moved survey jobs to the {project.name} project; the {was.name} project's jobs stay there",
                before={"project": was.name} if was else None,
                after={"project": project.name},
            )
    out = setup_of(access)
    out["done"] = f"Survey jobs are on, in the {project.name} project ({project.identifier})."
    return out


# ---- a survey job --------------------------------------------------------------------------------------
def key_of(issue, project):
    return f"{project.identifier}-{issue.sequence_id}"


def job_of(access, ref):
    """(project, work item) for a job named by its id or its key (SRV-12), or the reason it is not one."""
    project = project_of(access.workspace)
    if project is None:
        raise TeamosError(OFF, code="off", status=status.HTTP_409_CONFLICT)
    issues = Issue.objects.filter(workspace=access.workspace)
    ref = str(ref).strip()
    named = WORK_ITEM_KEY.match(ref)
    if named:
        issue = issues.filter(project__identifier__iexact=named.group(1), sequence_id=int(named.group(2))).first()
        shown = ref.upper()
    else:
        try:
            issue = issues.filter(id=uuid.UUID(ref)).first()
        except ValueError:
            issue = None
        shown = None
    if issue is None:
        raise TeamosError(
            f"There is no work item {shown} in this workspace." if shown else "There is no such work item here.",
            code="not_found",
            status=status.HTTP_404_NOT_FOUND,
        )
    key = f"{issue.project.identifier}-{issue.sequence_id}"
    if issue.project_id != project.id:
        raise TeamosError(
            f"{key} is not a survey job: survey jobs are the work items of the {project.name} project "
            f"({project.identifier}).",
            code="not_a_survey_job",
            status=status.HTTP_400_BAD_REQUEST,
        )
    if issue.archived_at is not None:
        raise TeamosError(
            f"{key} is archived: restore it in Plane first.", code="archived", status=status.HTTP_409_CONFLICT
        )
    return project, issue


def assignees_of(issue):
    return [
        str(i)
        for i in IssueAssignee.objects.filter(issue=issue, deleted_at__isnull=True)
        .order_by("created_at")
        .values_list("assignee_id", flat=True)
    ]


def minutes(visit):
    if visit.ended_at is None:
        return None
    return int((visit.ended_at - visit.started_at).total_seconds() // 60)


def in_hours(total):
    return f"{total // 60}h {total % 60:02d}m"


def person(user):
    return {"id": user.id, "name": person_name(user)} if user else None


def job_dict(access, project, issue):
    visits = list(SurveyVisit.objects.filter(work_item=issue).select_related("surveyor").order_by("number"))
    last = visits[-1] if visits else None
    opened = last if last is not None and last.ended_at is None else None
    key = key_of(issue, project)
    ids = assignees_of(issue)
    people = {str(u.id): u for u in User.objects.filter(id__in=ids)}
    state = issue.state
    return {
        "id": issue.id,
        "key": key,
        "name": issue.name,
        "url": f"/{project.workspace.slug}/browse/{key}/",
        "project": {"id": project.id, "name": project.name, "identifier": project.identifier},
        "state": {"id": state.id, "name": state.name, "group": state.group} if state else None,
        "surveyor": person(last.surveyor) if last else None,
        "assignees": [person(people[i]) for i in ids if i in people],
        "start_date": issue.start_date,
        "target_date": issue.target_date,
        "completed_at": issue.completed_at,
        "open_visit": opened.number if opened else None,
        "visits": [
            {
                "number": v.number,
                "surveyor": person(v.surveyor),
                "started_at": v.started_at,
                "ended_at": v.ended_at,
                "ended_how": v.ended_how,
                "minutes": minutes(v),
                "was_assigned": v.was_assigned,
            }
            for v in visits
        ],
        "minutes_on_survey": sum(minutes(v) or 0 for v in visits),
        "you": {
            "member": (project_role(project, access.user) or 0) >= ROLE.MEMBER.value,
            "admin": can_edit(access, project),
            "clocked_in": bool(opened and opened.surveyor_id == access.user.id),
        },
    }


def mention(user):
    """A mention of the person, as Plane's editor writes it: Plane shows it as @name and notifies them."""
    return (
        f'<mention-component entity_identifier="{user.id}" entity_name="user_mention" '
        f'id="{uuid.uuid4()}"></mention-component>'
    )


def comment(actor, issue, before, surveyor, after):
    add_comment(actor, issue, f"<p>{html.escape(before)} {mention(surveyor)}{html.escape(after)}</p>", origin=ORIGIN)


def locked(project, issue):
    """The job again, locked until the change is saved, with the project's states; 409 when one is missing."""
    issue = Issue.objects.select_for_update(of=("self",)).select_related("state").get(pk=issue.pk)
    states = states_of(project)
    missing = missing_groups(states)
    if missing:
        raise TeamosError(no_states(project, missing) + " Survey jobs need one in each.", code="not_set_up", status=409)
    return issue, states


def answer(access, project, issue, message):
    issue = Issue.objects.select_related("state").get(pk=issue.pk)
    return {"message": message, "job": job_dict(access, project, issue)}


def surveyor_of(access, project, body):
    """Who clocks in: the caller, or the member of the project named by "surveyor" (an email), which only an
    admin of the project may name."""
    named = body.get("surveyor") if isinstance(body, dict) else None
    if not named or str(named).strip().lower() == (access.user.email or "").lower():
        return access.user
    if not can_edit(access, project):
        raise TeamosError(
            f'Only an admin of the {project.name} project clocks somebody else in: leave out "surveyor" to clock '
            "yourself in.",
            code="not_allowed",
            status=status.HTTP_403_FORBIDDEN,
        )
    someone = User.objects.filter(email__iexact=str(named).strip(), is_active=True).first()
    if someone is None or (project_role(project, someone) or 0) < ROLE.MEMBER.value:
        raise TeamosError(
            f"Nobody with the email {str(named).strip()} is a member of the {project.name} project.",
            code="invalid",
            status=status.HTTP_400_BAD_REQUEST,
            fields={"surveyor": "The email of a member of the project."},
        )
    return someone


def pick(access, ref, body=None):
    project, issue = job_of(access, ref)
    if (project_role(project, access.user) or 0) < ROLE.MEMBER.value and not can_edit(access, project):
        raise TeamosError(
            f"Only a member of the {project.name} project picks its survey jobs: an admin of the project adds you "
            "to it.",
            code="not_allowed",
            status=status.HTTP_403_FORBIDDEN,
        )
    user = surveyor_of(access, project, body)
    if (project_role(project, user) or 0) < ROLE.MEMBER.value:
        raise TeamosError(
            f"Only a member of the {project.name} project picks its survey jobs: an admin of the project adds you "
            "to it.",
            code="not_allowed",
            status=status.HTTP_403_FORBIDDEN,
        )
    actor = access.user
    yours = user.id == actor.id
    with transaction.atomic():
        issue, states = locked(project, issue)
        key, state = key_of(issue, project), issue.state
        group = state.group if state else None
        if group in ("completed", "cancelled"):
            raise TeamosError(f"{key} is {state.name}, so it cannot be picked.", code="closed", status=409)
        visits = SurveyVisit.objects.filter(work_item=issue).select_related("surveyor")
        opened = visits.filter(ended_at__isnull=True).first()
        if opened is not None:
            if opened.surveyor_id == user.id:
                who = "You are" if yours else f"{person_name(user)} is"
                return answer(access, project, issue, f"{who} already clocked in on {key} (visit {opened.number}).")
            raise TeamosError(
                f"{key} is already taken: {person_name(opened.surveyor)} is clocked in (visit {opened.number}).",
                code="taken",
                status=409,
            )
        current = assignees_of(issue)
        assigned = str(user.id) in current
        if group != "unstarted":
            last = visits.order_by("-number").first()
            if group == "started" and last is not None and last.surveyor_id != user.id:
                raise TeamosError(f"{key} is already taken by {person_name(last.surveyor)}.", code="taken", status=409)
            if not assigned and (group != "started" or last is None):
                raise TeamosError(
                    f"{key} is {state.name if state else 'in no state'}, not ready for survey: move it to "
                    f"{states['unstarted'].name} first.",
                    code="not_ready",
                    status=409,
                )
        number = (visits.aggregate(n=Max("number"))["n"] or 0) + 1
        data = {"assignee_ids": list(dict.fromkeys([*current, str(user.id)])), "state_id": str(states["started"].id)}
        if issue.start_date is None:
            data["start_date"] = timezone.localdate().isoformat()
        update_work_item(actor, issue, data, origin=ORIGIN)
        SurveyVisit.objects.create(
            workspace_id=project.workspace_id,
            project=project,
            work_item=issue,
            surveyor=user,
            number=number,
            started_at=timezone.now(),
            was_assigned=assigned,
            started_by=actor,
        )
        comment(actor, issue, "Clocked in by", user, " (already assigned)." if assigned else ".")
    whom = "" if yours else f"{person_name(user)} "
    return answer(access, project, issue, f"Clocked {whom}in on {key}: visit {number}, {states['started'].name}.")


def end_visit(access, ref, how):
    project, issue = job_of(access, ref)
    user = access.user
    verb = "submits" if how == VisitEnd.SUBMITTED else "releases"
    with transaction.atomic():
        issue, states = locked(project, issue)
        key = key_of(issue, project)
        opened = SurveyVisit.objects.filter(work_item=issue, ended_at__isnull=True).select_related("surveyor").first()
        if opened is None:
            raise TeamosError(
                f"{key} has no open visit: pick it first."
                if how == VisitEnd.SUBMITTED
                else f"{key} has no open visit to release.",
                code="no_visit",
                status=409,
            )
        surveyor = opened.surveyor
        if not (surveyor is not None and surveyor.id == user.id) and not can_edit(access, project):
            raise TeamosError(
                f"Only {person_name(surveyor) if surveyor else 'the surveyor'}, whose visit it is, or an admin of the "
                f"{project.name} project, {verb} {key}.",
                code="not_allowed",
                status=403,
            )
        opened.ended_at, opened.ended_how, opened.ended_by = timezone.now(), how, user
        opened.save(update_fields=["ended_at", "ended_how", "ended_by", "updated_at"])
        lasted = in_hours(minutes(opened))
        if how == VisitEnd.SUBMITTED:
            done = states["completed"]
            if surveyor is not None:
                comment(user, issue, "Clocked out by", surveyor, ", assessment submitted.")
            update_work_item(user, issue, {"state_id": str(done.id)}, origin=ORIGIN)
            message = f"Submitted {key}: {done.name}; visit {opened.number} lasted {lasted}."
        else:
            ready = states["unstarted"]
            if surveyor is not None:
                comment(user, issue, "Released by", surveyor, ", back to the queue.")
            rest = assignees_of(issue)
            if surveyor is not None and not opened.was_assigned:
                rest = [i for i in rest if i != str(surveyor.id)]
            update_work_item(user, issue, {"state_id": str(ready.id), "assignee_ids": rest}, origin=ORIGIN)
            who = person_name(surveyor) if surveyor else "The surveyor"
            message = f"Released {key}: back to {ready.name}; " + (
                f"{who} stays assigned (assigned before the pick)." if opened.was_assigned else f"{who} unassigned."
            )
    return answer(access, project, issue, message)


def show(access, ref):
    project, issue = job_of(access, ref)
    if project_role(project, access.user) is None and not access.is_admin:
        raise TeamosError(
            f"You are not a member of the {project.name} project, so you cannot see its survey jobs.",
            code="not_allowed",
            status=403,
        )
    return job_dict(access, project, Issue.objects.select_related("state").get(pk=issue.pk))


# ---- no priority ----------------------------------------------------------------------------------------
def given_priority(data):
    """The priority a request gives, when it is one other than None (else None)."""
    value = data.get("priority") if hasattr(data, "get") else None
    if value is None or value == "" or (isinstance(value, str) and value.lower() == "none"):
        return None
    return value


def priority_refusal(project_or_id, data, creating):
    """None, or 400 with the reason, when the request gives a survey job a priority (org/surveyor.py)."""
    value = given_priority(data)
    if value is None:
        return None
    project = (
        project_or_id
        if isinstance(project_or_id, Project)
        else Project.objects.filter(id=project_or_id).select_related("workspace").first()
    )
    if project is None:
        return None
    surveys = project_of(project.workspace)
    if surveys is None or surveys.id != project.id:
        return None
    shown = value.capitalize() if isinstance(value, str) else str(value)
    if creating:
        text = (
            f"Work item not created: survey jobs of the {project.name} project ({project.identifier}) have no "
            f"priority, and this one was given {shown}. Set Priority to None and save again."
        )
    else:
        text = (
            f"Priority not changed: survey jobs of the {project.name} project ({project.identifier}) have no "
            f"priority, so it stays None (asked for: {shown})."
        )
    return Response({"error": text, "error_code": NO_PRIORITY, "priority": value}, status=status.HTTP_400_BAD_REQUEST)


# ---- the endpoints --------------------------------------------------------------------------------------
class SurveysSetupEndpoint(WorkspaceEndpoint):
    """GET, PUT /api/teamos/workspaces/<slug>/surveys/setup/: whether survey jobs are on, and in which project."""

    def get(self, request, slug):
        return Response(setup_of(self.access), status=status.HTTP_200_OK)

    def put(self, request, slug):
        return Response(set_up(self.access, request.data), status=status.HTTP_200_OK)


class SurveyJobEndpoint(WorkspaceEndpoint):
    """The survey job endpoints take Plane's session or a person's API key (X-Api-Key), with Plane's limit for
    keys, as test-plane's survey.sh used Plane's public API. A key made for another workspace is refused."""

    authentication_classes = [BaseSessionAuthentication, APIKeyAuthentication]
    throttle_classes = [AnonRateThrottle, ApiKeyRateThrottle]

    def check_permissions(self, request):
        super().check_permissions(request)
        if isinstance(request.successful_authenticator, APIKeyAuthentication):
            elsewhere = (
                APIToken.objects.filter(token=request.auth)
                .exclude(workspace__isnull=True)
                .exclude(workspace=self.access.workspace)
                .exists()
            )
            if elsewhere:
                raise TeamosError(
                    f"This API key was made for another workspace, not {self.access.workspace.name}: make one in "
                    "this workspace.",
                    code="not_allowed",
                    status=status.HTTP_403_FORBIDDEN,
                )


class SurveyJob(SurveyJobEndpoint):
    """GET /api/teamos/workspaces/<slug>/surveys/jobs/<id or key>/: the job, its surveyor and its visits."""

    def get(self, request, slug, job):
        return Response(show(self.access, job), status=status.HTTP_200_OK)


class SurveyJobAction(SurveyJobEndpoint):
    """POST …/surveys/jobs/<id or key>/pick/, …/submit/, …/release/."""

    action = None

    def post(self, request, slug, job):
        if self.action == "pick":
            return Response(pick(self.access, job, request.data), status=status.HTTP_200_OK)
        how = VisitEnd.SUBMITTED if self.action == "submit" else VisitEnd.RELEASED
        return Response(end_visit(self.access, job, how), status=status.HTTP_200_OK)
