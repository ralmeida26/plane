# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboards made of widgets (dashboards.py) and what their widgets count, for whoever is looking (widgets.py)."""

import datetime

import pytest
from django.utils import timezone

from plane.db.models import Issue, IssueAssignee, Project, ProjectMember, State, Workspace
from plane.teamos import dashboards, widgets
from plane.teamos.models import Dashboard, Widget

from .harbour import client_for

LIST = "/api/teamos/workspaces/harbour/dashboards/"


def one(dashboard_id):
    return f"{LIST}{dashboard_id}/"


def widget_url(dashboard_id, widget_id=None, data=False):
    url = f"{one(dashboard_id)}widgets/"
    if widget_id:
        url += f"{widget_id}/"
    return url + ("data/" if data else "")


@pytest.fixture
def board(claims):
    """Harbour's Claims project with work items, and a Survey project only Lena (head) is in:

    - CLM: "Late" (Lena's, unstarted, high, assigned to Hugo, due 2020-01-01), "Guest's" (Harper's, a guest),
      "Closed" (completed), and three Plane does not list: an archived one, a draft and one in triage.
    - SRV: "Survey" (Lena's).
    """
    ws, project = claims["ws"], claims["project"]
    done = State.objects.create(project=project, workspace=ws, name="Done", group="completed", sequence=2)
    triage = State.triage_objects.get(project=project)

    def item(name, by, state=None, project=project, **more):
        made = Issue.objects.create(
            name=name,
            project=project,
            workspace=ws,
            state=state or claims["todo"],
            priority=more.pop("priority", "none"),
            **more,
        )
        # Plane's save() sets created_by from the request's user, and there is none here.
        Issue.all_objects.filter(id=made.id).update(created_by=by)
        return made

    late = item("Late", claims["head"], priority="high", target_date=datetime.date(2020, 1, 1))
    IssueAssignee.objects.create(issue=late, assignee=claims["handler"], project=project, workspace=ws)
    item("Guest's", claims["hr"])
    item("Closed", claims["head"], state=done)
    item("Archived", claims["head"], archived_at=timezone.now().date())
    item("Draft", claims["head"], is_draft=True)
    item("Triage", claims["head"], state=triage)
    survey = Project.objects.create(name="Survey", identifier="SRV", workspace=ws, created_by=claims["admin"])
    ProjectMember.objects.create(project=survey, workspace=ws, member=claims["head"], role=20)
    todo = State.objects.create(project=survey, workspace=ws, name="Todo", group="unstarted", sequence=1)
    item("Survey", claims["head"], state=todo, project=survey)
    return {"survey": survey, **claims}


def make(someone, name="Ops", **body):
    answer = client_for(someone).post(LIST, {"name": name, **body}, format="json")
    assert answer.status_code == 201, answer.json()
    return answer.json()["dashboard"]


def add(someone, dashboard_id, **body):
    body = {"kind": "count", "title": "Open", **body}
    answer = client_for(someone).post(widget_url(dashboard_id), body, format="json")
    assert answer.status_code == 201, answer.json()
    return answer.json()["widget"]


def value(someone, dashboard_id, widget_id):
    answer = client_for(someone).get(widget_url(dashboard_id, widget_id, data=True))
    assert answer.status_code == 200, answer.json()
    return answer.json()


@pytest.mark.django_db
class TestDashboards:
    @pytest.mark.contract
    def test_made_private_and_shared(self, company):
        made = make(company["head"], description="The team's week")
        assert made["owner"]["name"] == "Head" and made["mine"] and made["can_edit"]
        assert made["sharing"] == "private" and made["widgets"] == [] and made["description"] == "The team's week"

        handler = client_for(company["handler"])
        assert handler.get(LIST).json()["dashboards"] == []
        refused = handler.get(one(made["id"]))
        assert refused.status_code == 404
        assert refused.json() == {"error": dashboards.NOT_FOUND, "code": "not_found"}

        shared = client_for(company["head"]).patch(one(made["id"]), {"sharing": "workspace"}, format="json")
        assert shared.json()["dashboard"]["sharing"] == "workspace"
        seen = handler.get(LIST).json()["dashboards"]
        assert [d["name"] for d in seen] == ["Ops"] and seen[0]["mine"] is False and seen[0]["can_edit"] is False
        assert handler.get(one(made["id"])).status_code == 200

        refused = handler.patch(one(made["id"]), {"name": "Mine now"}, format="json")
        assert refused.status_code == 403
        assert refused.json() == {"error": dashboards.NOT_YOURS, "code": "not_allowed"}
        assert handler.delete(one(made["id"])).status_code == 403

    def test_an_admin_keeps_shared_dashboards_only(self, company):
        admin = client_for(company["admin"])
        private = make(company["head"], name="Private")
        assert admin.get(one(private["id"])).status_code == 404
        shared = make(company["head"], name="Shared", sharing="workspace")
        assert admin.patch(one(shared["id"]), {"name": "Kept"}, format="json").json()["dashboard"]["name"] == "Kept"
        refused = admin.patch(one(shared["id"]), {"sharing": "private"}, format="json")
        assert refused.status_code == 403
        assert refused.json()["error"] == "Only the dashboard's owner shares it or makes it private."
        assert admin.delete(one(shared["id"])).json() == {"deleted": True, "done": 'Deleted the dashboard "Kept".'}

    def test_the_list_puts_mine_first(self, company):
        make(company["handler"], name="Zeta", sharing="workspace")
        make(company["head"], name="beta")
        make(company["head"], name="Alpha")
        listed = client_for(company["head"]).get(LIST).json()
        assert [d["name"] for d in listed["dashboards"]] == ["Alpha", "beta", "Zeta"]
        assert [k["kind"] for k in listed["kinds"]] == ["count"]
        assert listed["widths"] == [3, 4, 6, 8, 12] and listed["heights"] == [1, 2, 3, 4]
        assert listed["sharing"] == [
            {"id": "private", "label": "Only me"},
            {"id": "workspace", "label": "Everyone in the workspace"},
        ]

    def test_names_and_refusals(self, company):
        head = client_for(company["head"])
        make(company["head"], name="Ops")
        taken = head.post(LIST, {"name": "ops"}, format="json")
        assert taken.status_code == 409 and taken.json()["error"] == 'You already have a dashboard called "ops".'
        make(company["handler"], name="Ops")  # another person's may have the same name
        assert head.post(LIST, {"name": " "}, format="json").json()["error"] == "The dashboard's name: type it."
        bad = head.post(LIST, {"name": "X", "sharing": "everyone"}, format="json")
        assert bad.json() == {
            "error": "Sharing: choose private or workspace.",
            "code": "invalid",
            "fields": {"sharing": "Sharing: choose private or workspace."},
        }

    def test_deleting_takes_its_widgets(self, board):
        made = make(board["head"])
        add(board["head"], made["id"])
        client_for(board["head"]).delete(one(made["id"]))
        assert not Dashboard.objects.filter(id=made["id"]).exists()
        assert not Widget.objects.filter(dashboard_id=made["id"]).exists()


@pytest.mark.django_db
class TestWidgets:
    def test_added_at_the_end_with_the_kinds_size(self, board):
        made = make(board["head"])
        first = add(board["head"], made["id"])
        second = add(board["head"], made["id"], title="Mine", width=6, height=2, config={"assignee": "me"})
        assert (first["position"], first["width"], first["height"]) == (0, 3, 1)
        assert (second["position"], second["width"], second["height"]) == (1, 6, 2)
        assert first["config"] == {
            "projects": [],
            "state_groups": [],
            "priorities": [],
            "period": "all",
            "assignee": "anyone",
            "overdue": False,
        }
        assert second["kind_label"] == "Number"
        widgets_now = client_for(board["head"]).get(one(made["id"])).json()["dashboard"]["widgets"]
        assert [w["title"] for w in widgets_now] == ["Open", "Mine"]

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            ({"kind": "pie"}, 'There is no widget kind "pie". The kinds are: count.'),
            ({"title": ""}, "The widget's title: type it."),
            ({"width": 5}, "Width: choose 3, 4, 6, 8, 12."),
            ({"height": 9}, "Height: choose 1, 2, 3, 4."),
            ({"config": {"period": "decade"}}, "Period: choose one of all, 7d, 30d, 90d, 6m, 12m."),
            ({"config": {"state_groups": ["open"]}}, "State groups: choose from " + ", ".join(widgets.GROUPS) + "."),
            ({"config": {"assignee": "boss"}}, "Assignee: choose one of anyone, me, nobody."),
            ({"config": {"overdue": "yes"}}, "Overdue only must be true or false."),
            ({"config": {"projects": ["x"]}}, "Projects: a list of project ids."),
            ({"config": []}, "A widget's settings are a JSON object."),
        ],
    )
    def test_refusals(self, board, body, message):
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T", **body}, format="json"
        )
        assert answer.status_code == 400 and answer.json()["error"] == message

    def test_a_project_of_another_workspace_is_refused(self, board):
        other = Workspace.objects.create(name="Other", owner=board["admin"], slug="other")
        elsewhere = Project.objects.create(name="X", identifier="X", workspace=other, created_by=board["admin"])
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]),
            {"kind": "count", "title": "T", "config": {"projects": [str(elsewhere.id)]}},
            format="json",
        )
        assert answer.json()["error"] == "One of the projects is not in this workspace any more: choose them again."

    def test_changed_and_removed(self, board):
        head = client_for(board["head"])
        made = make(board["head"])
        widget = add(board["head"], made["id"])
        changed = head.patch(
            widget_url(made["id"], widget["id"]),
            {"title": "Late", "config": {"overdue": True}, "width": 4},
            format="json",
        ).json()["widget"]
        assert (changed["title"], changed["config"]["overdue"], changed["width"]) == ("Late", True, 4)
        refused = head.patch(widget_url(made["id"], widget["id"]), {"kind": "table"}, format="json")
        assert refused.json()["error"] == "A widget keeps its kind: add a widget of the other kind instead."
        assert head.delete(widget_url(made["id"], widget["id"])).json() == {"deleted": True, "done": 'Removed "Late".'}
        gone = head.patch(widget_url(made["id"], widget["id"]), {"title": "X"}, format="json")
        assert gone.status_code == 404

    def test_only_the_owner_adds_them(self, board):
        made = make(board["head"], sharing="workspace")
        answer = client_for(board["handler"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T"}, format="json"
        )
        assert answer.status_code == 403 and answer.json()["error"] == dashboards.NOT_YOURS

    def test_arranged(self, board):
        head = client_for(board["head"])
        made = make(board["head"])
        a, b, c = (add(board["head"], made["id"], title=t)["id"] for t in "ABC")
        layout = [{"id": c, "width": 12, "height": 2}, {"id": a}, {"id": b, "width": 6}]
        arranged = head.patch(one(made["id"]), {"layout": layout}, format="json").json()["dashboard"]["widgets"]
        assert [(w["title"], w["position"], w["width"], w["height"]) for w in arranged] == [
            ("C", 0, 12, 2),
            ("A", 1, 3, 1),
            ("B", 2, 6, 1),
        ]
        stale = head.patch(one(made["id"]), {"layout": [{"id": a}, {"id": b}]}, format="json")
        assert stale.status_code == 409 and stale.json()["code"] == "stale"
        twice = head.patch(one(made["id"]), {"layout": [{"id": a}, {"id": a}, {"id": b}]}, format="json")
        assert twice.status_code == 409
        bad = head.patch(one(made["id"]), {"layout": [{"id": a, "width": 7}, {"id": b}, {"id": c}]}, format="json")
        assert bad.status_code == 400 and bad.json()["error"] == "Width: choose 3, 4, 6, 8, 12."
        assert [w.title for w in Widget.objects.filter(dashboard_id=made["id"]).order_by("position")] == ["C", "A", "B"]


@pytest.mark.django_db
class TestWhatWidgetsCount:
    def test_each_viewer_counts_what_they_may_see(self, board):
        made = make(board["head"], sharing="workspace")
        widget = add(board["head"], made["id"])["id"]
        # Lena: CLM's three Plane lists, and SRV's one.
        assert value(board["head"], made["id"], widget) == {
            "widget": widget,
            "kind": "count",
            "value": 4,
            "hidden_projects": 0,
            "note": None,
        }
        assert value(board["handler"], made["id"], widget)["value"] == 3  # not in SRV
        # Harper is a guest of CLM, where guests see only what they made.
        assert value(board["hr"], made["id"], widget)["value"] == 1
        Project.objects.filter(id=board["project"].id).update(guest_view_all_features=True)
        assert value(board["hr"], made["id"], widget)["value"] == 3
        nobody = value(board["newcomer"], made["id"], widget)
        assert nobody["value"] == 0 and nobody["note"] == widgets.NO_PROJECTS

    def test_a_project_the_viewer_is_not_in(self, board):
        made = make(board["head"], sharing="workspace")
        widget = add(board["head"], made["id"], config={"projects": [str(board["survey"].id)]})["id"]
        assert value(board["head"], made["id"], widget)["value"] == 1
        assert value(board["handler"], made["id"], widget) | {"widget": None} == {
            "widget": None,
            "kind": "count",
            "value": 0,
            "hidden_projects": 1,
            "note": None,
        }
        ProjectMember.objects.filter(project=board["survey"], member=board["head"]).update(is_active=False)
        assert value(board["head"], made["id"], widget)["hidden_projects"] == 1

    def test_a_deleted_project_does_not_break_it(self, board):
        made = make(board["head"])
        widget = add(board["head"], made["id"], config={"projects": [str(board["survey"].id)]})["id"]
        Project.all_objects.filter(id=board["survey"].id).delete()
        answer = value(board["head"], made["id"], widget)
        assert (answer["value"], answer["hidden_projects"]) == (0, 1)

    @pytest.mark.parametrize(
        ("config", "count"),
        [
            ({"state_groups": ["completed"]}, 1),
            ({"state_groups": ["backlog", "unstarted", "started"]}, 3),
            ({"priorities": ["high"]}, 1),
            ({"overdue": True}, 1),
            ({"assignee": "nobody"}, 3),
            ({"period": "30d"}, 4),
        ],
    )
    def test_the_filters(self, board, config, count):
        made = make(board["head"])
        widget = add(board["head"], made["id"], config=config)["id"]
        assert value(board["head"], made["id"], widget)["value"] == count

    def test_assigned_to_whoever_is_looking(self, board):
        made = make(board["head"], sharing="workspace")
        widget = add(board["head"], made["id"], config={"assignee": "me"})["id"]
        assert value(board["head"], made["id"], widget)["value"] == 0
        assert value(board["handler"], made["id"], widget)["value"] == 1

    def test_the_period_counts_back_from_now(self, board):
        Issue.objects.filter(name="Closed").update(created_at=timezone.now() - datetime.timedelta(days=40))
        made = make(board["head"])
        widget = add(board["head"], made["id"], config={"period": "30d", "projects": [str(board["project"].id)]})["id"]
        assert value(board["head"], made["id"], widget)["value"] == 2
