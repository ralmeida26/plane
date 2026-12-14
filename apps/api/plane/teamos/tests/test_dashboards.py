# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Dashboards made of widgets (dashboards.py) and what their widgets count, for whoever is looking (widgets.py)."""

import datetime

import pytest
from django.utils import timezone

from plane.db.models import Issue, IssueActivity, IssueAssignee, Project, ProjectMember, State, Workspace
from plane.teamos import dashboards, widgets
from plane.teamos.models import Dashboard, Field, FieldValue, Widget

from .conftest import make_project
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
        assert [k["kind"] for k in listed["kinds"]][0] == "count"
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

    def test_its_project_is_picked_when_it_is_made(self, board):
        survey = board["survey"]
        made = make(board["head"], project=str(survey.id))
        assert made["project"] == {"id": str(survey.id), "name": survey.name, "identifier": survey.identifier}
        assert make(board["head"], name="All")["project"] is None
        listed = client_for(board["head"]).get(LIST).json()
        assert [d["project"]["identifier"] if d["project"] else None for d in listed["dashboards"]] == [
            None,
            survey.identifier,
        ]
        head = client_for(board["head"])
        moved = head.patch(one(made["id"]), {"project": str(board["project"].id)}, format="json").json()
        assert moved["dashboard"]["project"]["id"] == str(board["project"].id)
        cleared = head.patch(one(made["id"]), {"project": None}, format="json").json()
        assert cleared["dashboard"]["project"] is None

    def test_a_project_the_maker_is_not_in_is_refused(self, board):
        other = Workspace.objects.create(name="Other", owner=board["admin"], slug="other")
        elsewhere = Project.objects.create(name="X", identifier="X", workspace=other, created_by=board["admin"])
        handler = client_for(board["handler"])
        for project in (board["survey"].id, elsewhere.id):  # the handler is not in Surveys
            answer = handler.post(LIST, {"name": "Ops", "project": str(project)}, format="json")
            assert answer.status_code == 400 and answer.json()["fields"] == {
                "project": "Project: choose one of your projects. This one is not in the workspace, is archived, or "
                "you are not a member of it."
            }
        bad = handler.post(LIST, {"name": "Ops", "project": "x"}, format="json")
        assert bad.json()["error"] == "Project: the id of a project you are a member of, or null for all of them."
        assert not Dashboard.objects.filter(name="Ops").exists()

    def test_an_admin_keeps_a_project_they_are_not_in(self, board):
        shared = make(board["head"], name="Surveys", sharing="workspace", project=str(board["survey"].id))
        admin = client_for(board["admin"])
        kept = admin.patch(one(shared["id"]), {"name": "Kept", "project": str(board["survey"].id)}, format="json")
        assert kept.status_code == 200 and kept.json()["dashboard"]["project"]["id"] == str(board["survey"].id)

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
            "state_groups": [],
            "priorities": [],
            "period": "all",
            "assignee": "anyone",
            "overdue": False,
            "measure": "items",
            "compare": False,
        }
        assert second["kind_label"] == "Number"
        widgets_now = client_for(board["head"]).get(one(made["id"])).json()["dashboard"]["widgets"]
        assert [w["title"] for w in widgets_now] == ["Open", "Mine"]

    @pytest.mark.parametrize(
        ("body", "message"),
        [
            (
                {"kind": "pie"},
                'There is no widget kind "pie". The kinds are: count, bar, line, table, list, leaderboard.',
            ),
            ({"title": ""}, "The widget's title: type it."),
            ({"width": 5}, "Width: choose 3, 4, 6, 8, 12."),
            ({"height": 9}, "Height: choose 1, 2, 3, 4."),
            ({"config": {"period": "decade"}}, "Period: choose one of all, 7d, 30d, 90d, 6m, 12m."),
            ({"config": {"state_groups": ["open"]}}, "State groups: choose from " + ", ".join(widgets.GROUPS) + "."),
            ({"config": {"assignee": "boss"}}, "Assignee: choose one of anyone, me, nobody."),
            ({"config": {"overdue": "yes"}}, "Overdue only must be true or false."),
            ({"config": []}, "A widget's settings are a JSON object."),
        ],
    )
    def test_refusals(self, board, body, message):
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T", **body}, format="json"
        )
        assert answer.status_code == 400 and answer.json()["error"] == message

    def test_a_widget_does_not_pick_its_own_projects(self, board):
        made = make(board["head"])
        widget = add(board["head"], made["id"], config={"projects": [str(board["survey"].id)]})
        assert "projects" not in widget["config"]
        assert value(board["head"], made["id"], widget["id"])["value"] == 4  # all of Lena's, as the dashboard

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
            "measure": "items",
            "value": 4,
            "before": None,
            "compared": False,
            "notes": [],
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
        made = make(board["head"], sharing="workspace", project=str(board["survey"].id))
        widget = add(board["head"], made["id"])["id"]
        assert value(board["head"], made["id"], widget)["value"] == 1
        assert value(board["handler"], made["id"], widget) | {"widget": None} == {
            "widget": None,
            "kind": "count",
            "measure": "items",
            "value": 0,
            "before": None,
            "compared": False,
            "notes": [],
            "hidden_projects": 1,
            "note": None,
        }
        ProjectMember.objects.filter(project=board["survey"], member=board["head"]).update(is_active=False)
        assert value(board["head"], made["id"], widget)["hidden_projects"] == 1

    def test_a_deleted_project_does_not_break_it(self, board):
        made = make(board["head"], project=str(board["survey"].id))
        widget = add(board["head"], made["id"])["id"]
        Project.all_objects.filter(id=board["survey"].id).update(deleted_at=timezone.now())  # Plane's soft delete
        answer = value(board["head"], made["id"], widget)
        assert (answer["value"], answer["hidden_projects"]) == (0, 1)
        Project.all_objects.filter(id=board["survey"].id).delete()  # gone for good: all the viewer's projects
        assert Dashboard.objects.get(id=made["id"]).project_id is None
        assert value(board["head"], made["id"], widget)["value"] == 3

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
        made = make(board["head"], project=str(board["project"].id))
        widget = add(board["head"], made["id"], config={"period": "30d"})["id"]
        assert value(board["head"], made["id"], widget)["value"] == 2


def figures(someone, kind, config=None, name="Figures", project=None):
    """What a widget of this kind, with these settings, on a dashboard of this project, shows its maker."""
    made = make(someone, name=name, project=str(project.id) if project else None)
    widget = add(someone, made["id"], kind=kind, title=kind, config=config or {})
    return value(someone, made["id"], widget["id"])


def item_key(name):
    issue = Issue.objects.select_related("project").get(name=name)
    return f"{issue.project.identifier}-{issue.sequence_id}"


@pytest.mark.django_db
class TestKinds:
    def test_each_kind_and_its_options(self, board):
        kinds = client_for(board["head"]).get(LIST).json()["kinds"]
        assert [k["kind"] for k in kinds] == ["count", "bar", "line", "table", "list", "leaderboard"]
        bar = next(k for k in kinds if k["kind"] == "bar")
        assert [o["key"] for o in bar["options"]] == ["by", "stack", "limit"]
        assert bar["options"][0]["choices"][0] == {"id": "state_group", "label": "State"}
        assert (bar["width"], bar["height"], bar["filters"]) == (6, 2, True)

    def test_options_are_kept_with_their_defaults(self, board):
        made = make(board["head"])
        widget = add(board["head"], made["id"], kind="bar", title="By", config={"stack": True})
        assert widget["config"]["by"] == "state_group" and widget["config"]["stack"] is True
        assert widget["config"]["limit"] == 10 and widget["config"]["period"] == "all"
        assert (widget["width"], widget["height"]) == (6, 2)

    @pytest.mark.parametrize(
        ("kind", "config", "message"),
        [
            ("bar", {"by": "label"}, "Count by: choose one of state_group, priority, assignee, project."),
            ("bar", {"stack": "yes"}, "Split each bar by state: choose one of false, true."),
            (
                "line",
                {"series": "burn"},
                "Lines: choose one of flow, completed_by_project, average_time, total_time.",
            ),
            ("table", {"rows": "label"}, "A row per: choose one of project, assignee."),
            ("list", {"limit": 7}, "Work items at most: choose one of 5, 10, 20, 50."),
            ("list", {"limit": True}, "Work items at most: choose one of 5, 10, 20, 50."),
            ("list", {"sort": "name"}, "Order: choose one of due, priority, updated, created."),
            ("leaderboard", {"order": "best"}, "Show: choose one of most, least."),
        ],
    )
    def test_refused_options(self, board, kind, config, message):
        made = make(board["head"])
        answer = client_for(board["head"]).post(
            widget_url(made["id"]), {"kind": kind, "title": "T", "config": config}, format="json"
        )
        assert answer.status_code == 400 and answer.json()["error"] == message


@pytest.mark.django_db
class TestBarChart:
    def test_by_state_and_by_priority(self, board):
        by_state = figures(board["head"], "bar", {"stack": True})
        assert [(b["id"], b["label"], b["total"]) for b in by_state["bars"]] == [
            ("backlog", "Backlog", 0),
            ("unstarted", "Todo", 3),
            ("started", "In progress", 0),
            ("completed", "Done", 1),
            ("cancelled", "Cancelled", 0),
        ]
        assert by_state["total"] == 4 and by_state["stack"] is False and by_state["groups"] == []
        by_priority = figures(board["head"], "bar", {"by": "priority"}, name="P")
        assert {b["id"]: b["total"] for b in by_priority["bars"]} == {
            "urgent": 0,
            "high": 1,
            "medium": 0,
            "low": 0,
            "none": 3,
        }

    def test_by_assignee_split_by_state(self, board):
        answer = figures(board["head"], "bar", {"by": "assignee", "stack": True})
        assert [(b["label"], b["total"]) for b in answer["bars"]] == [("Handler", 1), ("Unassigned", 3)]
        assert answer["bars"][1]["counts"] == {
            "backlog": 0,
            "unstarted": 2,
            "started": 0,
            "completed": 1,
            "cancelled": 0,
        }
        assert [g["label"] for g in answer["groups"]] == ["Backlog", "Todo", "In progress", "Done", "Cancelled"]
        assert answer["notes"] == [widgets.TWICE]

    def test_by_project_most_first(self, board):
        answer = figures(board["head"], "bar", {"by": "project", "limit": 5})
        assert [(b["label"], b["total"]) for b in answer["bars"]] == [("Claims", 3), ("Survey", 1)]
        assert answer["more"] == 0 and "counts" not in answer["bars"][0]


@pytest.mark.django_db
class TestLineChart:
    def test_created_and_completed_per_day(self, board):
        answer = figures(board["head"], "line", {"period": "30d"})
        assert answer["unit"] == "day" and len(answer["points"]) == 31
        created, completed = answer["series"]
        assert (created["label"], sum(created["values"]), created["values"][-1]) == ("Created", 4, 4)
        assert (completed["label"], sum(completed["values"])) == ("Completed", 1)

    def test_at_least_a_week_and_months_for_a_long_time(self, board):
        assert len(figures(board["head"], "line", {"period": "7d"})["points"]) == 8
        long_ago = timezone.now() - datetime.timedelta(days=400)
        Issue.objects.filter(name="Survey").update(created_at=long_ago)
        answer = figures(board["head"], "line", {"period": "all"}, name="All")
        assert answer["unit"] == "month"
        assert answer["points"][0] == long_ago.date().replace(day=1).isoformat()
        assert sum(answer["series"][0]["values"]) == 4

    def test_completed_one_line_per_project(self, board, monkeypatch):
        answer = figures(board["head"], "line", {"series": "completed_by_project"})
        assert [(s["label"], sum(s["values"])) for s in answer["series"]] == [("Claims", 1), ("Survey", 0)]
        monkeypatch.setattr(widgets, "MAX_LINES", 1)
        folded = figures(board["head"], "line", {"series": "completed_by_project"}, name="Folded")
        assert [(s["id"], s["label"], sum(s["values"])) for s in folded["series"]] == [("other", "Other projects", 1)]
        assert folded["more"] == 2


@pytest.mark.django_db
class TestTable:
    def test_a_row_per_project_with_a_total(self, board):
        empty = Project.objects.create(name="Empty", identifier="EMP", workspace=board["ws"], created_by=board["admin"])
        ProjectMember.objects.create(project=empty, workspace=board["ws"], member=board["head"], role=20)
        answer = figures(board["head"], "table")
        rows = [
            (r["label"], r["identifier"], r["total"], r["pending"], r["completed"], r["overdue"])
            for r in answer["rows"]
        ]
        assert rows == [("Claims", "CLM", 3, 2, 1, 1), ("Survey", "SRV", 1, 1, 0, 0), ("Empty", "EMP", 0, 0, 0, 0)]
        assert answer["totals"] == {
            "total": 4,
            "pending": 3,
            "started": 0,
            "completed": 1,
            "cancelled": 0,
            "overdue": 1,
        }
        assert [c["label"] for c in answer["columns"]] == [
            "Total",
            "Pending",
            "In progress",
            "Completed",
            "Cancelled",
            "Overdue",
        ]
        alone = figures(board["handler"], "table", name="Handler's")
        assert [r["label"] for r in alone["rows"]] == ["Claims"] and alone["totals"] is None

    def test_a_row_per_assignee_and_the_unassigned(self, board):
        answer = figures(board["head"], "table", {"rows": "assignee"})
        rows = [(r["label"], r["total"], r["pending"], r["completed"], r["overdue"]) for r in answer["rows"]]
        assert rows == [("Handler", 1, 1, 0, 1), ("Unassigned", 3, 2, 1, 0)]
        assert answer["totals"]["total"] == 4 and answer["notes"] == [widgets.TWICE]


@pytest.mark.django_db
class TestWorkItemList:
    def test_the_work_items_soonest_due_first(self, board):
        answer = figures(board["head"], "list")
        assert answer["total"] == 4 and len(answer["items"]) == 4
        first = answer["items"][0]
        assert (first["key"], first["name"], first["priority"], first["overdue"]) == (
            item_key("Late"),
            "Late",
            "high",
            True,
        )
        assert first["assignees"] == ["Handler"] and first["state"] == {"name": "Todo", "group": "unstarted"}
        assert first["target_date"] == "2020-01-01" and first["project"]["identifier"] == "CLM"
        assert all(row["overdue"] is False for row in answer["items"][1:])

    def test_at_most_and_only_what_the_viewer_sees(self, board):
        answer = figures(board["head"], "list", {"limit": 5, "sort": "priority", "state_groups": ["unstarted"]})
        assert answer["total"] == 3 and answer["items"][0]["name"] == "Late"
        guest = figures(board["hr"], "list", name="Guest")
        assert [row["name"] for row in guest["items"]] == ["Guest's"]


@pytest.mark.django_db
class TestLeaderboard:
    def test_most_and_fewest_among_the_members(self, board):
        most = figures(board["head"], "leaderboard")
        # Harper is a guest of Claims, so not on it; Lena has nothing assigned and still counts, with 0.
        assert [(p["name"], p["value"]) for p in most["people"]] == [("Handler", 1), ("Head", 0)]
        assert most["population"] == 2 and most["order"] == "most"
        least = figures(board["head"], "leaderboard", {"order": "least", "limit": 5}, name="Least")
        assert [(p["name"], p["value"]) for p in least["people"]] == [("Head", 0), ("Handler", 1)]

    def test_the_members_of_its_projects_only(self, board):
        answer = figures(board["head"], "leaderboard", project=board["survey"])
        assert [(p["name"], p["value"]) for p in answer["people"]] == [("Head", 0)] and answer["population"] == 1


@pytest.mark.django_db
class TestTemplatesAndCopies:
    def test_started_from_the_work_overview(self, board):
        listed = client_for(board["head"]).get(LIST).json()["templates"]
        assert [(t["id"], t["name"], t["widget_count"]) for t in listed] == [("overview", "Work overview", 11)]
        made = make(board["head"], name="Overview", template="overview")
        assert [(w["kind"], w["title"]) for w in made["widgets"]][:5] == [
            ("count", "Pending work items"),
            ("count", "In progress work items"),
            ("count", "Completed work items"),
            ("count", "Overdue work items"),
            ("bar", "Work items by state"),
        ]
        assert [w["position"] for w in made["widgets"]] == list(range(11))
        assert made["widgets"][4]["config"]["limit"] == 10  # its settings checked, as a widget added by hand
        shown = {w["title"]: value(board["head"], made["id"], w["id"]) for w in made["widgets"]}
        assert shown["Pending work items"]["value"] == 3 and shown["Overdue work items"]["value"] == 1
        assert shown["By project"]["totals"]["total"] == 4
        assert [row["name"] for row in shown["Overdue, the longest overdue first"]["items"]] == ["Late"]

    def test_a_copy_is_its_own(self, board):
        shared = make(board["head"], name="Team", sharing="workspace")
        add(board["head"], shared["id"], title="Open", config={"state_groups": ["unstarted"]})
        add(board["head"], shared["id"], kind="list", title="Late ones", config={"overdue": True})
        copy = make(board["handler"], name="Mine", copy_of=shared["id"])
        assert copy["mine"] and copy["sharing"] == "private"
        assert [(w["kind"], w["title"], w["config"]) for w in copy["widgets"]] == [
            (w.kind, w.title, w.config) for w in Widget.objects.filter(dashboard_id=shared["id"]).order_by("position")
        ]
        client_for(board["handler"]).delete(widget_url(copy["id"], copy["widgets"][0]["id"]))
        assert Widget.objects.filter(dashboard_id=shared["id"]).count() == 2

    @pytest.mark.parametrize(
        ("body", "status", "message"),
        [
            ({"template": "kpi"}, 400, 'There is no template "kpi". The templates are: overview.'),
            (
                {"template": "overview", "copy_of": "x"},
                400,
                "Start from a template or from a copy of a dashboard, not both.",
            ),
            ({"copy_of": "x"}, 400, "Copy of: the id of a dashboard you see."),
        ],
    )
    def test_refused(self, board, body, status, message):
        answer = client_for(board["head"]).post(LIST, {"name": "New", **body}, format="json")
        assert answer.status_code == status and answer.json()["error"] == message
        assert not Dashboard.objects.filter(name="New").exists()

    def test_no_copy_of_someone_elses_private_dashboard(self, board):
        private = make(board["head"], name="Private")
        answer = client_for(board["handler"]).post(LIST, {"name": "Mine", "copy_of": private["id"]}, format="json")
        assert answer.status_code == 404 and answer.json()["error"] == dashboards.NOT_FOUND


# ---- measures: completed, and the time in progress from Plane's record of state changes ------------------------
def ago(days, hours=0.0):
    return timezone.now() - datetime.timedelta(days=days, hours=hours)


@pytest.fixture
def jobs(company):
    """Harbour's Surveys project (SVY): the head its admin, the handler a member, and five work items whose state
    changes Plane recorded, times counted back from now:

    - A (the handler's): Doing for an hour 2 days ago, then Done.
    - B (the handler's): Doing for an hour 3 days ago, back to To do; Doing for half an hour 2 days ago, then Done.
    - C (the head's): Doing for two hours yesterday, then Done.
    - D (the head's): Doing since an hour ago.
    - E (the handler's): made 45 days ago, Doing for half an hour 40 days ago, then Done (the 30 days before).
    """
    ws = company["ws"]
    project = make_project(company, name="Surveys", identifier="SVY")
    for who, role in ((company["head"], 20), (company["handler"], 15)):
        ProjectMember.objects.create(project=project, workspace=ws, member=who, role=role)
    states = {s.name: s for s in State.objects.filter(project=project)}
    todo, doing, done = states["To do"], states["Doing"], states["Done"]

    def item(name, who, made, moves):
        issue = Issue.objects.create(project=project, workspace=ws, name=name, state=todo)
        IssueAssignee.objects.create(issue=issue, assignee=who, project=project, workspace=ws)
        state, completed = todo, None
        for to, at in moves:
            change = IssueActivity.objects.create(
                issue=issue,
                project=project,
                workspace=ws,
                verb="updated",
                field="state",
                old_value=state.name,
                new_value=to.name,
                old_identifier=state.id,
                new_identifier=to.id,
                actor=who,
            )
            IssueActivity.objects.filter(id=change.id).update(created_at=at)
            state, completed = to, (at if to.group == "completed" else None)
        Issue.all_objects.filter(id=issue.id).update(created_at=made, state=state, completed_at=completed)
        return issue

    handler, head = company["handler"], company["head"]
    item("A", handler, ago(5), [(doing, ago(2, 5)), (done, ago(2, 4))])
    item("B", handler, ago(5), [(doing, ago(3, 5)), (todo, ago(3, 4)), (doing, ago(2, 3)), (done, ago(2, 2.5))])
    item("C", head, ago(4), [(doing, ago(1, 4)), (done, ago(1, 2))])
    item("D", head, ago(1), [(doing, ago(0, 1))])
    item("E", handler, ago(45), [(doing, ago(40, 2)), (done, ago(40, 1.5))])
    return {"project": project, **company}


def in_jobs(jobs, **config):
    return {"period": "30d", **config}


@pytest.mark.django_db
class TestMeasures:
    @pytest.mark.parametrize(
        ("measure", "now", "before"),
        [
            ("items", 4, 1),  # created in the period: A to D; E before it
            ("completed", 3, 1),  # A, B and C; E before
            ("average_time", 90, 30),  # A 60, B 60 + 30, C 120; E 30
            ("total_time", 330, 30),  # 60 + 90 + 120, and D's hour so far
        ],
    )
    def test_a_number_against_the_period_before(self, jobs, measure, now, before):
        made = make(jobs["head"], project=str(jobs["project"].id))
        config = in_jobs(jobs, measure=measure, compare=True)
        widget = add(jobs["head"], made["id"], title="T", config=config)
        data = value(jobs["head"], made["id"], widget["id"])
        assert (data["measure"], data["value"], data["before"], data["compared"]) == (measure, now, before, True)

    def test_no_period_before_all_time(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        answer = client_for(jobs["head"]).post(
            widget_url(made["id"]), {"kind": "count", "title": "T", "config": {"compare": True}}, format="json"
        )
        assert answer.status_code == 400
        assert answer.json()["error"] == (
            "Compare with the period before: choose a period; All time has none before it."
        )

    def test_a_leaderboard_by_time(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        board = add(jobs["head"], made["id"], kind="leaderboard", title="L", config=in_jobs(jobs, measure="total_time"))
        people = value(jobs["head"], made["id"], board["id"])["people"]
        assert [(p["id"], p["value"]) for p in people] == [
            (str(jobs["head"].id), 180),
            (str(jobs["handler"].id), 150),
        ]
        board = add(
            jobs["head"], made["id"], kind="leaderboard", title="A", config=in_jobs(jobs, measure="average_time")
        )
        people = value(jobs["head"], made["id"], board["id"])["people"]
        assert [(p["id"], p["value"]) for p in people] == [(str(jobs["head"].id), 120), (str(jobs["handler"].id), 75)]

    def test_a_table_of_measures_with_its_own_labels(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        labels = {"completed": "Surveys", "total_time": "Time on survey", "pending": ""}
        config = in_jobs(jobs, rows="assignee", columns="measures", labels=labels)
        widget = add(jobs["head"], made["id"], kind="table", title="By surveyor", config=config)
        assert widget["config"]["labels"] == {"completed": "Surveys", "total_time": "Time on survey"}
        data = value(jobs["head"], made["id"], widget["id"])
        assert [c["label"] for c in data["columns"]] == ["Surveys", "Average time in progress", "Time on survey"]
        rows = [(r["id"], r["completed"], r["average_time"], r["total_time"]) for r in data["rows"]]
        assert rows == [(str(jobs["handler"].id), 2, 75, 150), (str(jobs["head"].id), 1, 120, 180)]
        assert data["totals"] == {"completed": 3, "average_time": 90, "total_time": 330}

    def test_labels_name_figures_the_kind_has(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        answer = client_for(jobs["head"]).post(
            widget_url(made["id"]),
            {"kind": "table", "title": "T", "config": {"labels": {"speed": "Speed"}}},
            format="json",
        )
        assert answer.json()["error"] == (
            'Labels: there is no figure "speed". The figures are: total, pending, started, completed, cancelled, '
            "overdue, average_time, total_time, counted, field_average, field_total, items, average, team_average, "
            "difference."
        )
        answer = client_for(jobs["head"]).post(
            widget_url(made["id"]),
            {"kind": "table", "title": "T", "config": {"labels": {"total": "x" * 41}}},
            format="json",
        )
        assert answer.json()["error"] == "Labels: each is a text of up to 40 characters."

    def test_a_line_of_time_in_progress(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        config = in_jobs(jobs, series="total_time", period="7d", labels={"total_time": "Time on survey"})
        widget = add(jobs["head"], made["id"], kind="line", title="Time", config=config)
        data = value(jobs["head"], made["id"], widget["id"])
        assert data["minutes"] is True and data["unit"] == "day"
        [line] = data["series"]
        assert line["label"] == "Time on survey" and sum(line["values"]) == 330

    def test_the_figures_a_kind_offers(self, jobs):
        kinds = {k["kind"]: k for k in client_for(jobs["head"]).get(LIST).json()["kinds"]}
        table = {f["id"]: f["when"] for f in kinds["table"]["figures"]}
        assert table["completed"] is None and table["pending"] == {"key": "columns", "value": "states"}
        assert table["average_time"] == {"key": "columns", "value": "measures"}
        assert [o["key"] for o in kinds["count"]["options"]] == ["measure", "compare"]
        assert kinds["count"]["figures"] == [] and kinds["leaderboard"]["options"][0]["key"] == "measure"


# ---- the time between two Date and time fields, and each assignee against the team ------------------------------
@pytest.fixture
def visits(jobs):
    """The Surveys project's work items with Starts at and Ends at (Date and time fields), minutes between them:

    - A 20 and B 10 (the handler's), C 30 (the head's), G 26 (both of theirs), H 25 (Harper's, who is not in the
      project), F 40 (no one's): 151 minutes over 6 work items, 25 on average.
    - D (the head's) has only a start, and I (no one's) ends before it starts: both left out.
    - E (the handler's) took 15, ending 40 days ago: before the last 30 days.
    """
    ws, project = jobs["ws"], jobs["project"]
    starts = Field.objects.create(workspace=ws, key="starts_at", label="Starts at", type="datetime")
    ends = Field.objects.create(workspace=ws, key="ends_at", label="Ends at", type="datetime")
    Field.objects.create(workspace=ws, key="notes", label="Notes", type="text")
    todo = State.objects.get(project=project, name="To do")

    def item(name, *who):
        issue = Issue.objects.create(project=project, workspace=ws, name=name, state=todo)
        for person in who:
            IssueAssignee.objects.create(issue=issue, assignee=person, project=project, workspace=ws)
        return issue

    def times(issue, start, minutes=None):
        FieldValue.objects.create(workspace=ws, issue=issue, field=starts, value_datetime=start)
        if minutes is not None:
            end = start + datetime.timedelta(minutes=minutes)
            FieldValue.objects.create(workspace=ws, issue=issue, field=ends, value_datetime=end)

    issues = {i.name: i for i in Issue.objects.filter(project=project)}
    head, handler, hr = jobs["head"], jobs["handler"], jobs["hr"]
    times(issues["A"], ago(2, 5), 20)
    times(issues["B"], ago(2, 3), 10)
    times(issues["C"], ago(1, 4), 30)
    times(issues["D"], ago(0, 1))
    times(issues["E"], ago(40, 2), 15)
    times(item("F"), ago(3), 40)
    times(item("G", head, handler), ago(4), 26)
    times(item("H", hr), ago(5), 25)
    times(item("I"), ago(6), -5)
    return jobs


BETWEEN = {"start_field": "starts_at", "end_field": "ends_at"}


def on_visits(visits, kind, config, title="T"):
    made = make(visits["head"], project=str(visits["project"].id))
    body = {"kind": kind, "title": title, "config": {"period": "30d", **BETWEEN, **config}}
    answer = client_for(visits["head"]).post(widget_url(made["id"]), body, format="json")
    assert answer.status_code == 201, answer.json()
    return made["id"], answer.json()["widget"]["id"]


LEFT_OUT = '2 work items are left out: missing "Starts at" and "Ends at", or ending before Starts at.'


@pytest.mark.django_db
class TestTimeBetweenFields:
    @pytest.mark.parametrize(("measure", "now", "before"), [("field_average", 25, 15), ("field_total", 151, 15)])
    def test_a_number_against_the_period_before(self, visits, measure, now, before):
        made, widget = on_visits(visits, "count", {"measure": measure, "compare": True})
        data = value(visits["head"], made, widget)
        assert (data["value"], data["before"], data["notes"]) == (now, before, [LEFT_OUT])

    def test_a_leaderboard_of_the_project_members(self, visits):
        made, widget = on_visits(visits, "leaderboard", {"measure": "field_average"})
        people = value(visits["head"], made, widget)["people"]
        assert [(p["id"], p["value"]) for p in people] == [
            (str(visits["head"].id), 28),
            (str(visits["handler"].id), 19),
        ]

    def test_a_table_of_the_times_by_assignee(self, visits):
        made, widget = on_visits(visits, "table", {"rows": "assignee", "columns": "fields"})
        data = value(visits["head"], made, widget)
        assert [c["id"] for c in data["columns"]] == ["counted", "field_average", "field_total"]
        rows = [(r["label"], r["counted"], r["field_average"], r["field_total"]) for r in data["rows"]]
        assert rows == [("Handler", 3, 19, 56), ("Head", 2, 28, 56), ("Hr", 1, 25, 25), ("Unassigned", 1, 40, 40)]
        assert data["totals"] == {"counted": 6, "field_average": 25, "field_total": 151}
        assert data["notes"] == [widgets.TWICE, LEFT_OUT]

    def test_each_assignee_against_the_team(self, visits):
        made, widget = on_visits(visits, "table", {"rows": "assignee", "columns": "compare", "time": "field_average"})
        data = value(visits["head"], made, widget)
        assert [c["label"] for c in data["columns"]] == ["Work items", "Their average", "Team average", "Difference"]
        rows = [
            (r["label"], r["items"], r["average"], r["team_average"], r["difference"], r["verdict"])
            for r in data["rows"]
        ]
        assert rows == [
            ("Head", 2, 28, 25, 3, "slower"),
            ("Hr", 1, 25, 25, 0, "same"),
            ("Handler", 3, 19, 25, 6, "faster"),
            ("Unassigned", 1, 40, 25, 15, "slower"),
        ]
        assert data["totals"] == {
            "id": None,
            "label": "Team",
            "items": 6,
            "average": 25,
            "team_average": 25,
            "difference": None,
            "verdict": None,
        }
        assert "%" not in str(data) and "percent" not in str(data)

    def test_each_assignee_against_the_team_by_time_in_progress(self, jobs):
        made = make(jobs["head"], project=str(jobs["project"].id))
        config = in_jobs(jobs, rows="assignee", columns="compare")
        widget = add(jobs["head"], made["id"], kind="table", title="T", config=config)
        data = value(jobs["head"], made["id"], widget["id"])
        rows = [(r["label"], r["items"], r["average"], r["difference"], r["verdict"]) for r in data["rows"]]
        assert rows == [("Head", 1, 120, 30, "slower"), ("Handler", 2, 75, 15, "faster")]
        assert data["totals"]["average"] == 90 and data["notes"] == [widgets.TWICE]

    @pytest.mark.parametrize(
        ("kind", "config", "message"),
        [
            ("count", {"measure": "field_average"}, "Start field: choose a Date and time field."),
            (
                "count",
                {"measure": "field_total", **BETWEEN, "start_field": "gone"},
                'Start field: this workspace has no field "gone".',
            ),
            (
                "leaderboard",
                {"measure": "field_average", **BETWEEN, "end_field": "notes"},
                'End field: "Notes" is not a Date and time field; choose one that is.',
            ),
            (
                "table",
                {"columns": "fields", "start_field": "ends_at", "end_field": "ends_at"},
                "End field: choose a different field from the start field.",
            ),
            (
                "table",
                {"columns": "compare", "rows": "project", **BETWEEN},
                "Each assignee against the team: choose a row per assignee.",
            ),
        ],
    )
    def test_refused(self, visits, kind, config, message):
        made = make(visits["head"], project=str(visits["project"].id))
        body = {"kind": kind, "title": "T", "config": config}
        answer = client_for(visits["head"]).post(widget_url(made["id"]), body, format="json")
        assert answer.status_code == 400
        assert answer.json()["error"] == message

    def test_a_field_retired_since(self, visits):
        made, widget = on_visits(visits, "count", {"measure": "field_average"})
        Field.objects.filter(key="ends_at").update(retired_at=timezone.now())
        data = value(visits["head"], made, widget)
        assert (data["value"], data["notes"]) == (None, [widgets.FIELDS_GONE])

    def test_the_editor_offers_the_date_and_time_fields(self, visits):
        choices = client_for(visits["head"]).get(LIST).json()
        assert choices["datetime_fields"] == [
            {"key": "ends_at", "label": "Ends at"},
            {"key": "starts_at", "label": "Starts at"},
        ]
        kinds = {k["kind"]: k["fields"] for k in choices["kinds"]}
        assert kinds["count"] and kinds["table"] and kinds["leaderboard"] and not kinds["bar"]
