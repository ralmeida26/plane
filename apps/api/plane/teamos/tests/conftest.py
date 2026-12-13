# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fixtures for our tests, which run with Plane's in one pytest run.

Plane's fixtures live in plane/tests/conftest.py, which pytest applies only to tests in that folder;
importing them here lets our tests use the same ones. Each test runs in a transaction that is rolled
back at its end (pytest-django's django_db), so a test leaves no data behind.
"""

import pytest

from plane.db.models import Issue, Label, Project, ProjectMember, State, Workspace, WorkspaceMember
from plane.teamos.models import Department, Level, Person, Role, TaskType
from plane.teamos.permissions import workspace_today
from plane.tests.conftest import api_client, create_user, session_client, user_data, workspace  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401

from .harbour import LONG_AGO, client_for, make_instance_admin, user


@pytest.fixture
def project(workspace, create_user):  # noqa: F811 (the fixtures imported above)
    """A project in Plane's test workspace, whose owner is its admin."""
    return Project.objects.create(name="Tasks", identifier="TASK", workspace=workspace, created_by=create_user)


@pytest.fixture
def issue(project, create_user):  # noqa: F811 (the fixtures imported above)
    """A work item in that project."""
    return Issue.objects.create(
        name="Survey the roof",
        project=project,
        workspace=project.workspace,
        created_by=create_user,
        priority="none",
    )


@pytest.fixture
def company(db, create_user):  # noqa: F811 (the fixture imported above)
    """Harbour: a head of claims over a handler, an HR officer who is the instance admin (so the one who edits
    the chart) and whose role may manage the company set-up, and a member who is not in the chart."""
    ws = Workspace.objects.create(name="Harbour", owner=create_user, slug="harbour")
    people = {name: user(name) for name in ("head", "handler", "hr", "newcomer")}
    WorkspaceMember.objects.create(workspace=ws, member=create_user, role=20)
    for name in people:
        WorkspaceMember.objects.create(workspace=ws, member=people[name], role=15)
    top = Level.objects.create(workspace=ws, name="Manager", rank=1)
    staff = Level.objects.create(workspace=ws, name="Staff", rank=2)
    claims = Department.objects.create(workspace=ws, name="Claims")
    hr_dept = Department.objects.create(workspace=ws, name="People")
    head = Role.objects.create(workspace=ws, department=claims, level=top, name="Head of Claims")
    handler = Role.objects.create(workspace=ws, department=claims, level=staff, name="Handler", reports_to_role=head)
    officer = Role.objects.create(
        workspace=ws, department=hr_dept, level=staff, name="HR Officer", reports_to_role=head, can_edit_chart=True
    )
    make_instance_admin(people["hr"])
    claims.lead_role = head
    claims.save()
    hr_dept.lead_role = officer
    hr_dept.save()
    Person.objects.create(
        workspace=ws, full_name="Lena", email="head@example.com", role=head, user=people["head"], start_date=LONG_AGO
    )
    Person.objects.create(
        workspace=ws,
        full_name="Hugo",
        email="handler@example.com",
        role=handler,
        user=people["handler"],
        start_date=LONG_AGO,
    )
    Person.objects.create(
        workspace=ws, full_name="Harper", email="hr@example.com", role=officer, user=people["hr"], start_date=LONG_AGO
    )
    return {
        "ws": ws,
        "admin": create_user,
        "top": top,
        "staff": staff,
        "claims": claims,
        "people_dept": hr_dept,
        "head_role": head,
        "handler_role": handler,
        "officer": officer,
        **people,
    }


@pytest.fixture
def claims(company):
    """The Claims project of Harbour: Lena (head) is its admin, Hugo (handler) a member, Harper (hr) a guest."""
    project = Project.objects.create(
        name="Claims", identifier="CLM", workspace=company["ws"], created_by=company["admin"]
    )
    for name, role in (("head", 20), ("handler", 15), ("hr", 5)):
        ProjectMember.objects.create(project=project, workspace=company["ws"], member=company[name], role=role)
    todo = State.objects.create(project=project, workspace=company["ws"], name="Todo", group="unstarted", sequence=1)
    State.objects.create(project=project, workspace=company["ws"], name="Triage", group="triage", is_triage=True)
    urgent = Label.objects.create(project=project, workspace=company["ws"], name="Urgent")
    return {"project": project, "todo": todo, "urgent": urgent, **company}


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
    answer = client_for(company["admin"]).put(
        "/api/teamos/workspaces/harbour/tasks/project/", {"project_id": str(project.id)}, format="json"
    )
    assert answer.status_code == 200, answer.json()
    hr = client_for(company["hr"])
    inspection = hr.post(
        "/api/teamos/workspaces/harbour/task-types/",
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
        "/api/teamos/workspaces/harbour/task-types/",
        {"name": "Report", "default_department_id": str(company["people_dept"].id)},
        format="json",
    ).json()
    return {"project": project, "inspection": inspection, "report": report, **company}


TASKS = "/api/teamos/workspaces/harbour/tasks/"


def made_task(answer):
    assert answer.status_code == 201, answer.json()
    return Issue.objects.get(id=answer.json()["task"]["id"])


@pytest.fixture
def rules(tasks):
    """Lena gives Hugo an inspection; a Claims task waits in the queue; Harper owns a People task."""
    lena, harper = client_for(tasks["head"]), client_for(tasks["hr"])
    van = made_task(
        lena.post(
            TASKS,
            {
                "name": "Inspect the van",
                "owner_user_id": str(tasks["handler"].id),
                "type_id": tasks["inspection"]["id"],
            },
            format="json",
        )
    )
    queued = made_task(
        lena.post(TASKS, {"name": "Call the garage", "department_id": str(tasks["claims"].id)}, format="json")
    )
    own = made_task(harper.post(TASKS, {"name": "Welcome pack", "owner_user_id": str(tasks["hr"].id)}, format="json"))
    return {
        **tasks,
        "van": van,
        "queued": queued,
        "own": own,
        "today": workspace_today(tasks["ws"]),
        "inspection_type": TaskType.objects.get(id=tasks["inspection"]["id"]),
        "report_type": TaskType.objects.get(id=tasks["report"]["id"]),
    }


@pytest.fixture
def surveys(company):
    """Harbour's Surveys project (SRV), with survey jobs turned on: the head is its admin, the handler and
    Nora members, hr a guest. Newcomer is not in it."""
    project = make_project(company, name="Surveys", identifier="SRV")
    nora = user("nora")
    WorkspaceMember.objects.create(workspace=company["ws"], member=nora, role=15)
    for who, role in ((company["head"], 20), (company["handler"], 15), (nora, 15), (company["hr"], 5)):
        ProjectMember.objects.create(project=project, workspace=company["ws"], member=who, role=role)
    answer = client_for(company["admin"]).put(
        "/api/teamos/workspaces/harbour/surveys/setup/", {"project_id": str(project.id)}, format="json"
    )
    assert answer.status_code == 200, answer.json()
    states = {s.name: s for s in State.objects.filter(project=project)}
    return {"project": project, "states": states, "nora": nora, **company}
