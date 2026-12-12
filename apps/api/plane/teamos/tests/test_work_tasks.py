# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The company's Tasks project, making tasks and filling in intakes (tasks_project.py, work_tasks.py)."""

import datetime

import pytest

from plane.db.models import Issue, Label, Project, ProjectMember, State
from plane.teamos.models import Audit, FieldValue, Setting, Task, TaskType
from plane.teamos.system import USERNAME
from plane.teamos.work_tasks import add_working_days, render_title

from .harbour import client_for

BASE = "/api/teamos/workspaces/harbour/"
SETUP, TASKS = f"{BASE}tasks/project/", f"{BASE}tasks/"


def make_project(
    company, name="Work", identifier="WRK", groups=("backlog", "unstarted", "started", "completed", "cancelled")
):
    project = Project.objects.create(
        name=name, identifier=identifier, workspace=company["ws"], created_by=company["admin"]
    )
    names = {
        "backlog": "Backlog",
        "unstarted": "To do",
        "started": "Doing",
        "completed": "Done",
        "cancelled": "Dropped",
    }
    for n, group in enumerate(groups):
        State.objects.create(project=project, workspace=company["ws"], name=names[group], group=group, sequence=n + 1)
    return project


@pytest.fixture
def tasks(company):
    """Harbour with its Tasks project picked: Work (WRK), and two task types."""
    project = make_project(company)
    answer = client_for(company["admin"]).put(SETUP, {"project_id": str(project.id)}, format="json")
    assert answer.status_code == 200, answer.json()
    hr = client_for(company["hr"])
    inspection = hr.post(
        f"{BASE}task-types/",
        {
            "name": "Inspection",
            "default_department_id": str(company["claims"].id),
            "default_priority": "high",
            "turnaround_days": 3,
            "fields": [{"label": "Outcome", "type": "choice", "options": ["Pass", "Fail"]}, {"label": "Notes"}],
        },
        format="json",
    ).json()
    report = hr.post(
        f"{BASE}task-types/",
        {"name": "Report", "default_department_id": str(company["people_dept"].id)},
        format="json",
    ).json()
    return {"project": project, "inspection": inspection, "report": report, **company}


def made(answer):
    assert answer.status_code == 201, answer.json()
    return answer.json()


@pytest.mark.django_db
class TestTheTasksProject:
    def test_an_admin_picks_it_and_the_members_join_it(self, tasks):
        project = tasks["project"]
        members = set(
            ProjectMember.objects.filter(project=project, is_active=True).values_list("member__username", flat=True)
        )
        assert members >= {"head", "handler", "hr", "newcomer", USERNAME}
        admin_role = ProjectMember.objects.get(project=project, member=tasks["admin"]).role
        assert admin_role == 20
        row = Audit.objects.get(action="tasks_project_picked")
        assert row.summary == "Made Work the Tasks project: added 5 members of the workspace to it"
        assert Setting.objects.get(workspace=tasks["ws"], key="tasks_project").value == {"project_id": str(project.id)}

    def test_every_member_reads_which_it_is_and_only_an_admin_picks_it(self, tasks):
        read = client_for(tasks["handler"]).get(SETUP).json()
        assert read["project"]["name"] == "Work"
        assert read["project"]["missing"] == []
        assert read["can_set_up"] is False
        assert "projects" not in read
        refused = client_for(tasks["hr"]).put(SETUP, {"project_id": str(tasks["project"].id)}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only an admin of the workspace picks the Tasks project."
        wrong = client_for(tasks["admin"]).put(
            SETUP, {"project_id": "1b4e28ba-2fa1-11d2-883f-0016d3cca427"}, format="json"
        )
        assert wrong.status_code == 400
        assert wrong.json()["error"].startswith("The project chosen is not one of this workspace's")

    def test_another_pick_says_the_earlier_tasks_stay(self, tasks):
        other = make_project(tasks, name="Desk", identifier="DSK")
        answer = client_for(tasks["admin"]).put(SETUP, {"project_id": str(other.id)}, format="json")
        assert answer.json()["done"][0] == "it was the Work project, whose tasks stay there"

    def test_nothing_is_made_before_it_is_picked_or_without_its_states(self, company):
        answer = client_for(company["handler"]).post(TASKS, {"name": "Call back"}, format="json")
        assert answer.status_code == 409
        assert answer.json()["error"] == (
            "Tasks are not set up in this workspace yet: an admin of the workspace picks the Tasks project first."
        )
        project = make_project(company, groups=("backlog", "unstarted", "started"))
        client_for(company["admin"]).put(SETUP, {"project_id": str(project.id)}, format="json")
        assert client_for(company["handler"]).get(SETUP).json()["project"]["missing"] == ["Done", "Cancelled"]
        answer = client_for(company["handler"]).post(TASKS, {"name": "Call back"}, format="json")
        assert answer.status_code == 409
        assert answer.json()["error"] == (
            'The Tasks project, Work, has no state in Plane\'s "Done", "Cancelled" group: add one in the project\'s '
            "settings, under States, and tasks can be made again."
        )


@pytest.mark.django_db
class TestMakingATask:
    def test_a_task_of_a_type_takes_its_defaults(self, tasks):
        body = made(
            client_for(tasks["handler"]).post(
                TASKS,
                {
                    "name": "Look at the car",
                    "description": "Front bumper\nand <door>",
                    "type_id": tasks["inspection"]["id"],
                    "owner_user_id": str(tasks["handler"].id),
                    "start_date": "2027-01-08",
                    "values": {"notes": "Parked outside"},
                },
                format="json",
            )
        )
        task = body["task"]
        assert body["routed"] is None
        assert task["key"] == "WRK-1"
        assert task["state"]["name"] == "To do"
        assert task["priority"] == "high"
        assert task["deadline"] == "2027-01-13"  # Friday + 3 working days
        assert task["owner"]["user_id"] == str(tasks["handler"].id)
        assert task["type"]["name"] == "Inspection"
        assert task["department"]["name"] == "Claims"
        assert task["origin"] == "person"
        assert [(v["label"], v["text"]) for v in task["values"]] == [("Notes", "Parked outside")]
        issue = Issue.objects.get(id=task["id"])
        assert issue.created_by == tasks["handler"]
        assert issue.description_html == "<p>Front bumper</p><p>and &lt;door&gt;</p>"
        assert [label.name for label in issue.labels.all()] == ["Inspection"]
        assert TaskType.objects.get(id=tasks["inspection"]["id"]).label.name == "Inspection"
        assert Task.objects.get(issue=issue).type_id is not None

    def test_without_an_owner_it_waits_in_a_queue(self, tasks):
        task = made(client_for(tasks["handler"]).post(TASKS, {"name": "Call back"}, format="json"))["task"]
        assert task["owner"] is None
        assert task["state"]["name"] == "Backlog"
        assert task["department"]["name"] == "Claims"  # the maker's own
        assert task["priority"] == "none"
        report = made(
            client_for(tasks["handler"]).post(
                TASKS, {"name": "Write it up", "type_id": tasks["report"]["id"]}, format="json"
            )
        )["task"]
        assert report["department"]["name"] == "People"  # the type's

    def test_an_owner_the_role_may_not_assign_to_gets_it_through_their_queue(self, tasks):
        body = made(
            client_for(tasks["handler"]).post(
                TASKS, {"name": "Sign this", "owner_user_id": str(tasks["head"].id)}, format="json"
            )
        )
        assert body["task"]["owner"] is None
        assert body["task"]["department"]["name"] == "Claims"
        assert body["routed"] == (
            "Your role may not assign to Lena directly, so the task is waiting in the Claims queue. You follow it as "
            "the person who made it."
        )

    def test_a_lead_assigns_and_the_open_task_limit_asks_first(self, tasks):
        Setting.objects.create(workspace=tasks["ws"], key="open_task_limit", value=1)
        head = client_for(tasks["head"])
        first = made(head.post(TASKS, {"name": "One", "owner_user_id": str(tasks["handler"].id)}, format="json"))
        assert first["task"]["owner"]["name"] == "Handler"
        again = head.post(TASKS, {"name": "Two", "owner_user_id": str(tasks["handler"].id)}, format="json")
        assert again.status_code == 409
        assert again.json()["error"] == "Hugo already has 1 open task (the limit is 1). Assign anyway?"
        assert again.json()["needs_confirm"] is True
        made(
            head.post(TASKS, {"name": "Two", "owner_user_id": str(tasks["handler"].id), "confirm": True}, format="json")
        )

    def test_what_does_not_fit_is_refused_with_every_reason(self, tasks):
        hugo = client_for(tasks["handler"])
        cases = [
            ({"name": ""}, "The task's name: type it."),
            ({"name": "x", "priority": "soon"}, "The priority must be one of: urgent, high, medium, low, none."),
            (
                {"name": "x", "start_date": "2027-02-01", "deadline": "2027-01-01"},
                "The start date cannot be after the deadline.",
            ),
            ({"name": "x", "values": {"notes": "a"}}, "A task without a type has no fields."),
            (
                {"name": "x", "type_id": tasks["inspection"]["id"], "values": {"colour": "red"}},
                'The task type "Inspection" has no field "colour". Its fields are: outcome, notes.',
            ),
            (
                {"name": "x", "owner_user_id": str(tasks["newcomer"].id)},
                "The owner must be someone who is in the org chart today and has a login.",
            ),
        ]
        for body, message in cases:
            answer = hugo.post(TASKS, body, format="json")
            assert answer.status_code == 400, body
            assert answer.json()["error"] == message
        assert not Issue.objects.filter(project=tasks["project"]).exists()

    def test_a_required_field_of_the_type_is_asked_for(self, tasks):
        client_for(tasks["hr"]).patch(
            f"{BASE}task-types/{tasks['inspection']['id']}/",
            {"fields": [{"label": "Outcome", "required": True, "type": "choice"}]},
            format="json",
        )
        answer = client_for(tasks["handler"]).post(
            TASKS, {"name": "x", "type_id": tasks["inspection"]["id"]}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == 'Task not created: the task type "Inspection" requires "Outcome".'

    def test_someone_outside_the_chart_names_the_department(self, tasks):
        newcomer = client_for(tasks["newcomer"])
        answer = newcomer.post(TASKS, {"name": "x"}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            "Choose a department: the task has no owner, and its type has no default department."
        )
        made(newcomer.post(TASKS, {"name": "x", "department_id": str(tasks["claims"].id)}, format="json"))

    def test_create_tickets_no_and_a_guest_of_the_project_are_refused(self, tasks):
        role = tasks["handler_role"]
        role.can_create_tickets = False
        role.save()
        answer = client_for(tasks["handler"]).post(TASKS, {"name": "x"}, format="json")
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Task not created: you may not create tickets: your role, Handler, does not allow it."
        )
        ProjectMember.objects.filter(project=tasks["project"], member=tasks["hr"]).update(role=5)
        answer = client_for(tasks["hr"]).post(TASKS, {"name": "x"}, format="json")
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Task not created: you are a guest here, so you do not make work items in the Work project."
        )
        answer = client_for(tasks["head"]).post(
            TASKS, {"name": "x", "owner_user_id": str(tasks["hr"].id)}, format="json"
        )
        assert answer.status_code == 400
        assert (
            answer.json()["error"] == "Harper is a guest of the workspace or of the Work project, so cannot own a task."
        )

    def test_a_new_member_of_the_workspace_joins_the_project_to_make_one(self, tasks):
        ProjectMember.objects.filter(project=tasks["project"], member=tasks["handler"]).delete()
        made(client_for(tasks["handler"]).post(TASKS, {"name": "x"}, format="json"))
        assert ProjectMember.objects.get(project=tasks["project"], member=tasks["handler"]).role == 15

    def test_plane_records_it_as_made_by_the_person(self, tasks):
        task = made(client_for(tasks["handler"]).post(TASKS, {"name": "x"}, format="json"))["task"]
        assert Issue.objects.get(id=task["id"]).created_by_id == tasks["handler"].id

    def test_renaming_a_type_renames_its_label(self, tasks):
        made(
            client_for(tasks["handler"]).post(TASKS, {"name": "x", "type_id": tasks["inspection"]["id"]}, format="json")
        )
        client_for(tasks["hr"]).patch(
            f"{BASE}task-types/{tasks['inspection']['id']}/", {"name": "Survey"}, format="json"
        )
        assert Label.objects.filter(project=tasks["project"], name="Survey").exists()
        assert not Label.objects.filter(project=tasks["project"], name="Inspection").exists()


@pytest.mark.django_db
class TestFillingInAnIntake:
    def template(self, tasks, **extra):
        body = {
            "name": "New claim",
            "title_pattern": "Claim {reference}: {Customer}",
            "fields": [{"label": "Reference", "required": True}, {"label": "Customer"}],
            "first_type_ids": [tasks["inspection"]["id"], tasks["report"]["id"]],
            **extra,
        }
        return made(client_for(tasks["hr"]).post(f"{BASE}intake-templates/", body, format="json"))

    def test_it_opens_a_record_and_its_first_tasks(self, tasks):
        template = self.template(tasks)
        body = made(
            client_for(tasks["handler"]).post(
                f"{BASE}intake-templates/{template['id']}/submit/",
                {"values": {"reference": "R-1", "customer": "Acme"}},
                format="json",
            )
        )
        parent = body["parent"]
        assert parent["name"] == "Claim R-1: Acme"
        assert parent["is_parent"] is True
        assert parent["origin"] == "intake"
        assert parent["state"]["name"] == "Backlog"
        assert parent["department"]["name"] == "Claims"
        assert [(v["label"], v["text"]) for v in parent["values"]] == [("Reference", "R-1"), ("Customer", "Acme")]
        description = Issue.objects.get(id=parent["id"]).description_html
        assert "New claim, received" in description and "entered by Handler" in description
        assert "<li><strong>Reference:</strong> R-1</li>" in description
        first, second = body["tasks"]
        assert first["name"] == "Inspection: Claim R-1: Acme"
        assert first["owner"]["user_id"] == str(tasks["head"].id)  # the lead of Claims
        assert first["state"]["name"] == "To do"
        assert first["priority"] == "high"
        assert first["parent_id"] == parent["id"]
        assert first["origin"] == "intake"
        assert second["name"] == "Report: Claim R-1: Acme"
        assert second["owner"]["user_id"] == str(tasks["hr"].id)  # the lead of People
        assert Task.objects.get(issue_id=parent["id"]).template_id is not None
        assert FieldValue.objects.filter(issue_id=parent["id"]).count() == 2

    def test_a_lead_who_is_not_in_the_project_leaves_the_task_in_the_queue(self, tasks):
        template = self.template(tasks, first_type_ids=[tasks["report"]["id"]])
        ProjectMember.objects.filter(project=tasks["project"], member=tasks["hr"]).update(is_active=False)
        body = made(
            client_for(tasks["handler"]).post(
                f"{BASE}intake-templates/{template['id']}/submit/", {"values": {"reference": "R-2"}}, format="json"
            )
        )
        assert body["parent"]["name"] == "Claim R-2"
        assert body["tasks"][0]["owner"] is None
        assert body["tasks"][0]["state"]["name"] == "Backlog"

    def test_a_required_value_and_the_org_chart_are_checked(self, tasks):
        template = self.template(tasks)
        url = f"{BASE}intake-templates/{template['id']}/submit/"
        answer = client_for(tasks["handler"]).post(url, {"values": {"customer": "Acme"}}, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == 'Intake not submitted: fill in "Reference".'
        role = tasks["handler_role"]
        role.can_create_tickets = False
        role.save()
        answer = client_for(tasks["handler"]).post(url, {"values": {"reference": "R-3"}}, format="json")
        assert answer.status_code == 403
        assert answer.json()["error"] == (
            "Intake not submitted: you may not create tickets: your role, Handler, does not allow it."
        )
        assert not Issue.objects.filter(project=tasks["project"]).exists()


class TestHelpers:
    def test_working_days_skip_weekends(self):
        friday = datetime.date(2027, 1, 8)
        assert add_working_days(friday, 0) == friday
        assert add_working_days(friday, 1) == datetime.date(2027, 1, 11)
        assert add_working_days(datetime.date(2027, 1, 9), 0) == datetime.date(2027, 1, 11)

    def test_a_title_names_fields_by_key_or_label(self):
        texts = {"reference": "R-1", "customer": "Acme"}
        assert render_title("Claim {reference}: {Customer}", texts) == "Claim R-1: Acme"
        assert render_title("Claim {reference}: {customer}", {"reference": "R-1", "customer": ""}) == "Claim R-1"
