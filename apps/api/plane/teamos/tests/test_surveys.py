# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Survey jobs (surveys.py): off until an admin of the workspace turns them on for a project; a member of the
project picks a job (clocks in), submits or releases it, each visit kept with its times and told in a comment;
the reasons a pick, submit or release is refused; and a survey job has no priority."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import APIToken, Issue, IssueAssignee, IssueComment, ProjectMember, State, Workspace
from plane.teamos.models import Audit, SurveyVisit

from .conftest import make_project
from .harbour import client_for

SETUP = "/api/teamos/workspaces/harbour/surveys/setup/"
JOBS = "/api/teamos/workspaces/harbour/surveys/jobs/"


def job(surveys, name="Survey at Quay", state="To do", assignees=()):
    issue = Issue.objects.create(
        project=surveys["project"], workspace=surveys["ws"], name=name, state=surveys["states"][state]
    )
    for who in assignees:
        IssueAssignee.objects.create(issue=issue, assignee=who, project=surveys["project"], workspace=surveys["ws"])
    return issue


def key(issue):
    return f"SRV-{issue.sequence_id}"


def act(surveys, who, issue, action):
    return client_for(surveys[who]).post(f"{JOBS}{key(issue)}/{action}/", {}, format="json")


def assignees(issue):
    return set(
        IssueAssignee.objects.filter(issue=issue, deleted_at__isnull=True).values_list("assignee__username", flat=True)
    )


def comments(issue):
    return list(IssueComment.objects.filter(issue=issue).order_by("created_at").values_list("comment_html", flat=True))


@pytest.mark.django_db
class TestModule:
    def test_off_until_an_admin_of_the_workspace_turns_it_on(self, company):
        project = make_project(company, name="Surveys", identifier="SRV")
        ProjectMember.objects.create(project=project, workspace=company["ws"], member=company["handler"], role=15)
        issue = Issue.objects.create(project=project, workspace=company["ws"], name="Survey")
        off = client_for(company["handler"]).post(f"{JOBS}SRV-{issue.sequence_id}/pick/", {}, format="json")
        assert off.status_code == 409
        assert off.json()["error"] == (
            "Survey jobs are off in this workspace: an admin of the workspace turns them on in Admin › Set up."
        )
        refused = client_for(company["head"]).put(SETUP, {"project_id": str(project.id)}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "Only an admin of the workspace turns survey jobs on or off, and picks their project."
        )
        on = client_for(company["admin"]).put(SETUP, {"project_id": str(project.id)}, format="json")
        assert on.status_code == 200
        assert on.json()["done"] == "Survey jobs are on, in the Surveys project (SRV)."
        assert on.json()["project"]["identifier"] == "SRV" and on.json()["project"]["missing"] == []
        assert on.json()["project"]["ready"] == "To do" and on.json()["project"]["starts_in"] is None
        State.objects.filter(project=project, name="Backlog").update(default=True)
        starts = client_for(company["admin"]).get(SETUP).json()["project"]["starts_in"]
        assert starts == {"name": "Backlog", "ready": False}
        assert Audit.objects.get(action="surveys_turned_on").summary == "Turned survey jobs on, in the Surveys project"
        seen = client_for(company["handler"]).get(SETUP).json()
        assert seen["project"]["name"] == "Surveys" and seen["can_set_up"] is False and "projects" not in seen

        gone = client_for(company["admin"]).put(SETUP, {"project_id": None}, format="json")
        assert gone.json()["done"] == "Survey jobs are off." and gone.json()["project"] is None
        assert Audit.objects.get(action="surveys_turned_off").summary == (
            "Turned survey jobs off; the work items of the Surveys project, and their visits, stay"
        )

    def test_the_project_needs_its_states(self, company):
        bare = make_project(company, name="Field", identifier="FLD", groups=("backlog", "unstarted"))
        answer = client_for(company["admin"]).put(SETUP, {"project_id": str(bare.id)}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            'The Field project has no state in Plane\'s "In Progress", "Done" group: add them in the project\'s '
            "settings, under States. Then turn survey jobs on again."
        )

    def test_not_the_tasks_project(self, tasks):
        answer = client_for(tasks["admin"]).put(SETUP, {"project_id": str(tasks["project"].id)}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            "The Work project is the Tasks project: survey jobs need a project of their own."
        )

    def test_not_a_survey_job(self, surveys, claims):
        other = Issue.objects.create(project=claims["project"], workspace=surveys["ws"], name="A claim")
        answer = client_for(surveys["handler"]).post(f"{JOBS}CLM-{other.sequence_id}/pick/", {}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            f"CLM-{other.sequence_id} is not a survey job: survey jobs are the work items of the Surveys project (SRV)."
        )
        missing = client_for(surveys["handler"]).post(f"{JOBS}SRV-99/pick/", {}, format="json")
        assert missing.status_code == 404
        assert missing.json()["error"] == "There is no work item SRV-99 in this workspace."


@pytest.mark.django_db
class TestPick:
    def test_a_member_clocks_in(self, surveys):
        issue = job(surveys, assignees=[surveys["head"]])
        answer = act(surveys, "handler", issue, "pick")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["message"] == f"Clocked in on {key(issue)}: visit 1, Doing."
        shown = answer.json()["job"]
        assert shown["state"]["name"] == "Doing" and shown["open_visit"] == 1
        assert shown["surveyor"]["name"] == "Handler" and shown["you"]["clocked_in"] is True
        issue.refresh_from_db()
        assert issue.start_date is not None
        assert assignees(issue) == {"head", "handler"}
        visit = SurveyVisit.objects.get(work_item=issue)
        assert visit.surveyor == surveys["handler"] and visit.number == 1 and visit.was_assigned is False
        assert visit.ended_at is None
        [said] = comments(issue)
        assert said.startswith("<p>Clocked in by <mention-component")
        assert f'entity_identifier="{surveys["handler"].id}"' in said and said.endswith("></mention-component>.</p>")

    def test_by_id_too(self, surveys):
        issue = job(surveys)
        answer = client_for(surveys["handler"]).post(f"{JOBS}{issue.id}/pick/", {}, format="json")
        assert answer.status_code == 200

    def test_taken_closed_and_not_ready(self, surveys):
        issue = job(surveys)
        assert act(surveys, "handler", issue, "pick").status_code == 200
        taken = act(surveys, "nora", issue, "pick")
        assert taken.status_code == 409
        assert taken.json()["error"] == f"{key(issue)} is already taken: Handler is clocked in (visit 1)."
        again = act(surveys, "handler", issue, "pick")
        assert again.status_code == 200
        assert again.json()["message"] == f"You are already clocked in on {key(issue)} (visit 1)."
        assert SurveyVisit.objects.filter(work_item=issue).count() == 1

        backlog = job(surveys, name="Later", state="Backlog")
        answer = act(surveys, "handler", backlog, "pick")
        assert answer.status_code == 409
        assert answer.json()["error"] == f"{key(backlog)} is Backlog, not ready for survey: move it to To do first."
        mine = job(surveys, name="Mine", state="Backlog", assignees=[surveys["handler"]])
        assert act(surveys, "handler", mine, "pick").status_code == 200

        done = job(surveys, name="Done one", state="Done")
        closed = act(surveys, "handler", done, "pick")
        assert closed.status_code == 409
        assert closed.json()["error"] == f"{key(done)} is Done, so it cannot be picked."

    def test_only_members_of_the_project(self, surveys):
        issue = job(surveys)
        for who in ("hr", "newcomer"):
            answer = act(surveys, who, issue, "pick")
            assert answer.status_code == 403
            assert answer.json()["error"] == (
                "Only a member of the Surveys project picks its survey jobs: an admin of the project adds you to it."
            )

    def test_an_admin_of_the_project_clocks_someone_else_in(self, surveys):
        issue = job(surveys)
        pick = f"{JOBS}{key(issue)}/pick/"
        refused = client_for(surveys["handler"]).post(pick, {"surveyor": "nora@example.com"}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            'Only an admin of the Surveys project clocks somebody else in: leave out "surveyor" to clock yourself in.'
        )
        nobody = client_for(surveys["head"]).post(pick, {"surveyor": "newcomer@example.com"}, format="json")
        assert nobody.status_code == 400
        assert (
            nobody.json()["error"] == "Nobody with the email newcomer@example.com is a member of the Surveys project."
        )
        answer = client_for(surveys["head"]).post(pick, {"surveyor": "NORA@example.com"}, format="json")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["message"] == f"Clocked Nora in on {key(issue)}: visit 1, Doing."
        visit = SurveyVisit.objects.get(work_item=issue)
        assert visit.surveyor == surveys["nora"] and visit.started_by == surveys["head"]
        assert assignees(issue) == {"nora"}
        assert act(surveys, "nora", issue, "submit").status_code == 200

    def test_in_survey_only_its_last_surveyor_picks_it_again(self, surveys):
        issue = job(surveys)
        act(surveys, "handler", issue, "pick")
        visit = SurveyVisit.objects.get(work_item=issue)
        visit.ended_at, visit.ended_how = visit.started_at, "submitted"
        visit.save()
        taken = act(surveys, "nora", issue, "pick")
        assert taken.json()["error"] == f"{key(issue)} is already taken by Handler."
        again = act(surveys, "handler", issue, "pick")
        assert again.json()["message"] == f"Clocked in on {key(issue)}: visit 2, Doing."


@pytest.mark.django_db
class TestSubmitAndRelease:
    def test_submit(self, surveys):
        issue = job(surveys)
        act(surveys, "handler", issue, "pick")
        answer = act(surveys, "handler", issue, "submit")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["message"] == f"Submitted {key(issue)}: Done; visit 1 lasted 0h 00m."
        assert answer.json()["job"]["state"]["name"] == "Done"
        visit = SurveyVisit.objects.get(work_item=issue)
        assert visit.ended_how == "submitted" and visit.ended_at is not None
        assert comments(issue)[1].startswith("<p>Clocked out by <mention-component")
        assert comments(issue)[1].endswith("></mention-component>, assessment submitted.</p>")
        again = act(surveys, "handler", issue, "submit")
        assert again.status_code == 409
        assert again.json()["error"] == f"{key(issue)} has no open visit: pick it first."
        assert (
            act(surveys, "handler", issue, "pick").json()["error"] == f"{key(issue)} is Done, so it cannot be picked."
        )

    def test_release_takes_only_the_surveyor_off(self, surveys):
        issue = job(surveys, assignees=[surveys["head"]])
        act(surveys, "handler", issue, "pick")
        refused = act(surveys, "hr", issue, "release")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            f"Only Handler, whose visit it is, or an admin of the Surveys project, releases {key(issue)}."
        )
        answer = act(surveys, "head", issue, "release")
        assert answer.status_code == 200, answer.json()
        assert answer.json()["message"] == f"Released {key(issue)}: back to To do; Handler unassigned."
        assert assignees(issue) == {"head"}
        assert comments(issue)[1].startswith("<p>Released by <mention-component")
        assert SurveyVisit.objects.get(work_item=issue).ended_how == "released"
        assert act(surveys, "nora", issue, "pick").json()["message"] == f"Clocked in on {key(issue)}: visit 2, Doing."
        none = act(surveys, "head", job(surveys, name="Quiet"), "release")
        assert none.json()["error"] == f"{key(Issue.objects.get(name='Quiet'))} has no open visit to release."

    def test_who_was_assigned_before_the_pick_stays(self, surveys):
        issue = job(surveys, assignees=[surveys["handler"]])
        picked = act(surveys, "handler", issue, "pick")
        assert picked.status_code == 200
        assert "(already assigned)." in comments(issue)[0]
        answer = act(surveys, "handler", issue, "release")
        assert answer.json()["message"] == (
            f"Released {key(issue)}: back to To do; Handler stays assigned (assigned before the pick)."
        )
        assert assignees(issue) == {"handler"}

    def test_show(self, surveys):
        issue = job(surveys)
        act(surveys, "handler", issue, "pick")
        act(surveys, "handler", issue, "submit")
        shown = client_for(surveys["hr"]).get(f"{JOBS}{key(issue)}/").json()
        assert shown["key"] == key(issue) and shown["state"]["group"] == "completed"
        assert [(v["number"], v["surveyor"]["name"], v["ended_how"]) for v in shown["visits"]] == [
            (1, "Handler", "submitted")
        ]
        assert shown["minutes_on_survey"] == 0 and shown["completed_at"] is not None
        refused = client_for(surveys["newcomer"]).get(f"{JOBS}{key(issue)}/")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "You are not a member of the Surveys project, so you cannot see its survey jobs."
        )

    def test_with_a_persons_api_key(self, surveys):
        issue = job(surveys)
        token = APIToken.objects.create(user=surveys["handler"], label="phone", workspace=surveys["ws"])
        client = APIClient()
        answer = client.post(f"{JOBS}{key(issue)}/pick/", {}, format="json", HTTP_X_API_KEY=token.token)
        assert answer.status_code == 200, answer.json()
        assert SurveyVisit.objects.get(work_item=issue).surveyor == surveys["handler"]
        assert client.get(f"{JOBS}{key(issue)}/", HTTP_X_API_KEY="plane_api_wrong").status_code in (401, 403)
        elsewhere = Workspace.objects.create(name="Elsewhere", owner=surveys["admin"], slug="elsewhere")
        stray = APIToken.objects.create(user=surveys["handler"], label="other", workspace=elsewhere)
        refused = client.get(f"{JOBS}{key(issue)}/", HTTP_X_API_KEY=stray.token)
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "This API key was made for another workspace, not Harbour: make one in this workspace."
        )


@pytest.mark.django_db
class TestNoPriority:
    def test_a_new_survey_job_has_none(self, surveys):
        url = f"/api/workspaces/harbour/projects/{surveys['project'].id}/issues/"
        refused = client_for(surveys["handler"]).post(url, {"name": "Survey", "priority": "high"}, format="json")
        assert refused.status_code == 400
        assert refused.json()["error_code"] == "SURVEY_NO_PRIORITY"
        assert refused.json()["error"] == (
            "Work item not created: survey jobs of the Surveys project (SRV) have no priority, and this one was "
            "given High. Set Priority to None and save again."
        )
        made = client_for(surveys["handler"]).post(url, {"name": "Survey", "priority": "none"}, format="json")
        assert made.status_code == 201

    def test_and_keeps_none(self, surveys, claims):
        issue = job(surveys)
        url = f"/api/workspaces/harbour/projects/{surveys['project'].id}/issues/{issue.id}/"
        refused = client_for(surveys["handler"]).patch(url, {"priority": "urgent"}, format="json")
        assert refused.status_code == 400
        assert refused.json()["error"] == (
            "Priority not changed: survey jobs of the Surveys project (SRV) have no priority, so it stays None "
            "(asked for: Urgent)."
        )
        assert client_for(surveys["handler"]).patch(url, {"name": "Renamed"}, format="json").status_code == 204
        put = client_for(surveys["handler"]).put(url, {"name": "Renamed", "priority": "high"}, format="json")
        assert put.status_code == 400 and put.json()["error_code"] == "SURVEY_NO_PRIORITY"
        token = APIToken.objects.create(user=surveys["handler"], label="api", workspace=surveys["ws"])
        api = f"/api/v1/workspaces/harbour/projects/{surveys['project'].id}/work-items/{issue.id}/"
        refused = APIClient().patch(api, {"priority": "low"}, format="json", HTTP_X_API_KEY=token.token)
        assert refused.status_code == 400 and refused.json()["error_code"] == "SURVEY_NO_PRIORITY"
        issue.refresh_from_db()
        assert issue.priority == "none" and issue.name == "Renamed"
        # Other projects keep their priorities.
        other = Issue.objects.create(project=claims["project"], workspace=surveys["ws"], name="A claim")
        claim = f"/api/workspaces/harbour/projects/{claims['project'].id}/issues/{other.id}/"
        assert client_for(surveys["head"]).patch(claim, {"priority": "urgent"}, format="json").status_code == 204

    def test_nor_from_an_inbound_webhook(self, surveys):
        hooks = f"/api/teamos/workspaces/harbour/projects/{surveys['project'].id}/hooks/"
        mapping = {"name": "{title}", "priority": "{level}", "external_id": "{id}"}
        made = client_for(surveys["head"]).post(hooks, {"name": "Claims system", "mapping": mapping}, format="json")
        assert made.status_code == 201, made.json()
        hook, secret = made.json()["hook"], made.json()["secret"]
        address = f"/api/teamos/hooks/{hook['id']}/"
        headers = {"HTTP_AUTHORIZATION": f"Bearer {secret}"}
        refused = APIClient().post(address, {"title": "Quay", "level": "high", "id": "J-1"}, format="json", **headers)
        assert refused.status_code == 400
        assert refused.json()["code"] == "SURVEY_NO_PRIORITY"
        assert refused.json()["error"].startswith("Work item not created: survey jobs of the Surveys project (SRV)")
        made = APIClient().post(address, {"title": "Quay", "level": "", "id": "J-1"}, format="json", **headers)
        assert made.status_code == 201, made.json()
        again = APIClient().post(address, {"title": "Quay", "level": "low", "id": "J-1"}, format="json", **headers)
        assert again.status_code == 400
        assert again.json()["error"].startswith("Priority not changed: survey jobs of the Surveys project (SRV)")
