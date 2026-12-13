# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Inbound webhooks (intake_hooks.py): a project's hooks, their secret and mapping, deliveries from another
system, which make or update a work item as the System user through the template's rules, and the delivery log."""

import json

import pytest
from rest_framework.test import APIClient

from plane.db.models import Issue
from plane.teamos import intake_hooks
from plane.teamos.models import Audit, FieldValue, IntakeDelivery, IntakeHook
from plane.teamos.system import USERNAME

from .harbour import client_for
from .test_work_item_templates import add as add_template

ALERT = {
    "alert": {
        "id": "A-17",
        "title": "Disk full on web-1",
        "severity": "HIGH",
        "message": "The disk is at 97%.\n\nClean /var/log <now>.",
        "due": "2026-12-20T10:00:00Z",
        "owner": "handler@example.com",
        "place": {"workshop": "Quay"},
        "tags": ["motor", "night"],
    }
}
MAPPING = {
    "name": "{alert.title}",
    "description": "{alert.message}",
    "priority": "{alert.severity}",
    "target_date": "{alert.due}",
    "assignees": "{alert.owner}",
    "external_id": "{alert.id}",
    "fields": {"workshop_name": "{alert.place.workshop}", "cover": "{alert.tags.0}"},
}


def url(claims):
    return f"/api/teamos/workspaces/harbour/projects/{claims['project'].id}/hooks/"


def survey(claims, **changes):
    """The project's default template "Workshop survey": Workshop name (required) and Cover (Motor, Property)."""
    answer = add_template(claims, is_default=True, **changes)
    assert answer.status_code == 201, answer.json()
    return answer.json()


def add(claims, who="head", **changes):
    return client_for(claims[who]).post(
        url(claims), {"name": "Monitoring", "mapping": MAPPING, **changes}, format="json"
    )


def made(claims, **changes):
    survey(claims)
    answer = add(claims, **changes)
    assert answer.status_code == 201, answer.json()
    return answer.json()["hook"], answer.json()["secret"]


def send(hook, body, secret=None, raw=None):
    client = APIClient()
    headers = {"HTTP_AUTHORIZATION": f"Bearer {secret}"} if secret else {}
    if raw is not None:
        return client.post(f"/api/teamos/hooks/{hook['id']}/", raw, content_type="application/json", **headers)
    return client.post(f"/api/teamos/hooks/{hook['id']}/", body, format="json", **headers)


def again(payload, **changes):
    out = json.loads(json.dumps(payload))
    out["alert"].update(changes)
    return out


@pytest.mark.django_db
class TestHooks:
    def test_an_admin_of_the_project_adds_one_and_sees_its_secret_once(self, claims):
        hook, secret = made(claims)
        assert secret.startswith("teamos_hook_") and len(secret) > 40
        assert hook["secret_hint"] == secret[-4:]
        assert hook["url"].endswith(f"/api/teamos/hooks/{hook['id']}/")
        assert hook["mapping"] == MAPPING and hook["paused"] is False and hook["template"] is None
        stored = IntakeHook.objects.get(id=hook["id"])
        assert stored.secret_hash != secret and len(stored.secret_hash) == 64
        listed = client_for(claims["head"]).get(url(claims)).json()
        assert [h["name"] for h in listed["hooks"]] == ["Monitoring"]
        assert secret not in json.dumps(listed)
        assert [t["name"] for t in listed["templates"]] == ["Workshop survey"]
        assert listed["targets"][0] == {"key": "name", "label": "Name"}
        row = Audit.objects.get(action="hook_added")
        assert row.summary == 'Added the hook "Monitoring" to the Claims project'
        assert secret not in json.dumps(row.after)

    def test_only_an_admin_of_the_project_or_of_the_workspace(self, claims):
        survey(claims)
        refused = add(claims, who="handler")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "Only an admin of the Claims project, or of the workspace, sees and changes its hooks."
        )
        assert client_for(claims["handler"]).get(url(claims)).status_code == 403
        assert add(claims, who="admin").status_code == 201

    def test_the_mapping_is_checked_with_the_reason(self, claims):
        survey(claims)
        cases = [
            (
                {"title": "{x}"},
                'The mapping has no "title": it fills name, description, priority, start_date, '
                "target_date, assignees, state, external_id and fields.",
            ),
            ({"name": "{alert.title"}, 'Name: a brace is not closed in "{alert.title".'),
            ({"name": "{ }"}, "Name: name a field of the sender's JSON between the braces, such as {alert.title}."),
            (
                {"name": "{t}", "fields": {"garage": "{g}"}},
                'The template "Workshop survey" has no field "garage". Its fields are: workshop_name, cover.',
            ),
            ("name", 'The mapping must be an object, such as {"name": "{alert.title}"}.'),
        ]
        for mapping, reason in cases:
            answer = add(claims, mapping=mapping)
            assert answer.status_code == 400, mapping
            assert answer.json()["error"] == reason

    def test_a_name_is_needed_unless_the_template_has_a_title(self, claims):
        survey(claims, title=None)
        answer = add(claims, mapping={"external_id": "{id}"})
        assert answer.json()["error"] == (
            "Map the work item's name: where its title is in the sender's JSON, such as {alert.title}. "
            'The template "Workshop survey" has no title to use instead.'
        )

    def test_one_name_per_project(self, claims):
        made(claims)
        answer = add(claims, name="monitoring")
        assert answer.status_code == 409
        assert answer.json()["error"] == 'The Claims project already has a hook called "monitoring".'

    def test_a_new_secret_stops_the_old_one(self, claims):
        hook, old = made(claims)
        answer = client_for(claims["head"]).post(f"{url(claims)}{hook['id']}/secret/")
        assert answer.status_code == 200
        new = answer.json()["secret"]
        assert new != old and answer.json()["hook"]["secret_hint"] == new[-4:]
        refused = send(hook, ALERT, old)
        assert refused.status_code == 403
        assert refused.json()["code"] == "wrong_secret"
        assert send(hook, ALERT, new).status_code == 201
        row = Audit.objects.get(action="hook_secret_replaced")
        assert row.summary.endswith(f"the old one (…{old[-4:]}) no longer works")

    def test_paused_changed_and_removed(self, claims):
        hook, secret = made(claims)
        head = client_for(claims["head"])
        changed = head.patch(f"{url(claims)}{hook['id']}/", {"paused": True, "about": "Grafana"}, format="json")
        assert changed.status_code == 200 and changed.json()["hook"]["paused"] is True
        assert Audit.objects.get(action="hook_changed").summary == (
            'Changed the hook "Monitoring" of the Claims project: what it is for, paused'
        )
        paused = send(hook, ALERT, secret)
        assert paused.status_code == 409
        assert (
            paused.json()["error"]
            == 'The hook "Monitoring" is paused: an admin of the Claims project turns it back on.'
        )
        assert head.delete(f"{url(claims)}{hook['id']}/").status_code == 200
        gone = send(hook, ALERT, secret)
        assert gone.status_code == 404
        assert not Issue.objects.exists()


@pytest.mark.django_db
class TestDeliveries:
    def test_a_delivery_makes_the_work_item_as_the_system_user(self, claims):
        hook, secret = made(claims)
        answer = send(hook, ALERT, secret)
        assert answer.status_code == 201, answer.json()
        body = answer.json()
        assert body["created"] is True and body["work_item"]["key"] == "CLM-1"
        assert body["work_item"]["url"].endswith("/harbour/browse/CLM-1/")
        issue = Issue.objects.get(id=body["work_item"]["id"])
        assert issue.name == "Disk full on web-1" and issue.priority == "high"
        assert str(issue.target_date) == "2026-12-20"
        assert issue.description_html == "<p>The disk is at 97%.</p><p>Clean /var/log &lt;now&gt;.</p>"
        assert issue.created_by.username == USERNAME
        assert list(issue.assignees.values_list("email", flat=True)) == ["handler@example.com"]
        assert (issue.external_source, issue.external_id) == (f"teamos-hook:{hook['id']}", "A-17")
        values = {v.field.key: v for v in FieldValue.objects.filter(issue=issue)}
        assert values["workshop_name"].value_text == "Quay"
        assert values["cover"].value_option.label == "Motor"

    def test_the_same_external_id_updates_it(self, claims):
        hook, secret = made(claims)
        first = send(hook, ALERT, secret).json()["work_item"]
        answer = send(
            hook, again(ALERT, title="Disk full on web-2", owner="head@example.com", place={"workshop": "Pier"}), secret
        )
        assert answer.status_code == 200, answer.json()
        assert answer.json()["created"] is False and answer.json()["work_item"]["id"] == first["id"]
        issue = Issue.objects.get(id=first["id"])
        assert issue.name == "Disk full on web-2"
        assert list(issue.assignees.values_list("email", flat=True)) == ["handler@example.com"]
        assert FieldValue.objects.get(issue=issue, field__key="workshop_name").value_text == "Pier"
        assert Issue.objects.count() == 1
        assert send(hook, again(ALERT, id="A-18"), secret).status_code == 201
        assert Issue.objects.count() == 2

    def test_an_archived_one_is_not_updated(self, claims):
        hook, secret = made(claims)
        first = send(hook, ALERT, secret).json()["work_item"]
        Issue.objects.filter(id=first["id"]).update(archived_at="2026-12-01")
        answer = send(hook, ALERT, secret)
        assert answer.status_code == 409
        assert answer.json()["error"] == (
            'CLM-1, which was made for "A-17", is archived: restore it in Plane for a delivery to update it.'
        )

    def test_without_the_secret_nothing_is_made(self, claims):
        hook, _ = made(claims)
        none = send(hook, ALERT)
        assert none.status_code == 401
        assert none.json()["error"] == (
            'This hook needs its secret: send it as "Authorization: Bearer <secret>" or in the header X-TeamOS-Secret.'
        )
        wrong = send(hook, ALERT, "teamos_hook_not-this-one")
        assert wrong.status_code == 403
        assert wrong.json()["error"].startswith("This is not the hook's secret")
        assert (
            APIClient()
            .post(f"/api/teamos/hooks/{hook['id']}/", ALERT, format="json", HTTP_X_TEAMOS_SECRET="nope")
            .status_code
            == 403
        )
        assert not Issue.objects.exists()

    def test_the_templates_rules_and_fields_hold(self, claims):
        hook, secret = made(claims)
        missing = send(hook, again(ALERT, place={}), secret)
        assert missing.status_code == 400
        assert missing.json()["code"] == "TEMPLATE_RULES"
        assert missing.json()["error"] == (
            'Work item not created: the Claims template "Workshop survey" requires "Workshop name". This delivery '
            'has no value for it: check where the hook "Monitoring" maps it from, and that the sender sends it.'
        )
        wrong = send(hook, again(ALERT, tags=["boat"]), secret)
        assert wrong.status_code == 400 and wrong.json()["code"] == "TEMPLATE_FIELD_INVALID"
        assert not Issue.objects.exists()

    def test_what_does_not_fit_is_refused_with_the_reason(self, claims):
        hook, secret = made(claims)
        cases = [
            (again(ALERT, severity="P1"), 'Priority: "p1" is not one of Plane\'s: urgent, high, medium, low, none.'),
            (again(ALERT, due="soon"), 'Due date: "soon" is not a date; send it as YYYY-MM-DD, or a date and time.'),
            (
                again(ALERT, owner="nobody@example.com"),
                "Assignees: nobody who can be assigned in the Claims project has the address nobody@example.com.",
            ),
        ]
        for payload, reason in cases:
            answer = send(hook, payload, secret)
            assert answer.status_code == 400
            assert answer.json()["error"] == reason
        assert send(hook, None, secret, raw="[1, 2]").json()["error"] == "Send the delivery as a JSON object: {…}."
        assert send(hook, None, secret, raw="{oops").json()["error"].startswith("The delivery is not JSON:")
        assert not Issue.objects.exists()

    def test_the_template_title_names_it_when_no_name_is_mapped(self, claims):
        mapping = {key: value for key, value in MAPPING.items() if key != "name"}
        hook, secret = made(claims, mapping=mapping)
        answer = send(hook, ALERT, secret)
        assert answer.status_code == 201, answer.json()
        assert answer.json()["work_item"]["name"] == "Survey at Quay"

    def test_a_long_name_is_cut(self, claims):
        hook, secret = made(claims)
        answer = send(hook, again(ALERT, title="x" * 300), secret)
        assert answer.status_code == 201
        assert answer.json()["work_item"]["name"] == "x" * 254 + "…"

    def test_too_many_deliveries_wait(self, claims, monkeypatch):
        monkeypatch.setattr(intake_hooks, "RATE", "2/min")
        hook, secret = made(claims)
        for n in range(2):
            assert send(hook, again(ALERT, id=f"R-{n}"), secret).status_code == 201
        slowed = send(hook, again(ALERT, id="R-3"), secret)
        assert slowed.status_code == 429
        assert slowed.json()["error"].startswith(
            "Too many deliveries to this hook: at most 2 a minute from one sender."
        )
        assert int(slowed["Retry-After"]) >= 1


def log(claims, hook, who="head", **query):
    return client_for(claims[who]).get(f"{url(claims)}{hook['id']}/deliveries/", query)


def entry(claims, hook, delivery_id):
    return client_for(claims["head"]).get(f"{url(claims)}{hook['id']}/deliveries/{delivery_id}/")


@pytest.mark.django_db
class TestDeliveryLog:
    def test_each_delivery_is_logged_with_its_result_and_reason(self, claims):
        hook, secret = made(claims)
        made_one = send(hook, ALERT, secret)
        assert made_one.status_code == 201
        assert send(hook, again(ALERT, title="Disk still full"), secret).status_code == 200
        before = Issue.objects.filter(project=claims["project"]).count()
        missing = send(hook, again(ALERT, id="B-1", place={}), secret)
        assert missing.status_code == 400
        assert Issue.objects.filter(project=claims["project"]).count() == before
        assert send(hook, ALERT, "teamos_hook_wrong").status_code == 403
        assert send(hook, ALERT).status_code == 401
        assert send(hook, None, secret, raw="nope").status_code == 400

        answer = log(claims, hook)
        assert answer.status_code == 200
        page = answer.json()
        assert secret not in json.dumps(page)
        assert [(d["result"], d["status"], d["code"]) for d in page["deliveries"]] == [
            ("refused", 400, "not_json"),
            ("refused", 401, "no_secret"),
            ("refused", 403, "wrong_secret"),
            ("refused", 400, missing.json()["code"]),
            ("updated", 200, None),
            ("created", 201, None),
        ]
        assert page["counts"] == {"created": 1, "updated": 1, "refused": 4, "ignored": 0}
        assert page["more"] is False
        refused, updated, created = page["deliveries"][3], page["deliveries"][4], page["deliveries"][5]
        assert refused["reason"] == missing.json()["error"]
        assert refused["external_id"] == "B-1" and refused["work_item"] is None
        key = made_one.json()["work_item"]["key"]
        assert created["work_item"]["key"] == key and updated["work_item"]["key"] == key
        assert created["work_item"]["url"] == f"/harbour/browse/{key}/"
        assert created["work_item"]["name"] == "Disk still full" and created["work_item"]["gone"] is None
        assert created["external_id"] == "A-17" and created["body_kept"] is True and created["size"] > 0

        kept = entry(claims, hook, created["id"]).json()
        assert json.loads(kept["body"]) == ALERT and kept["body_note"] is None
        assert entry(claims, hook, page["deliveries"][0]["id"]).json()["body"] == "nope"
        wrong = entry(claims, hook, page["deliveries"][2]["id"]).json()
        assert (
            wrong["body"] is None
            and wrong["body_note"] == "Not kept: it did not carry the hook's secret, or its signature."
        )
        assert wrong["reason"] == (
            "This is not the hook's secret: it may have been replaced by a new one. Ask an admin of the project for it."
        )

    def test_an_archived_work_item_is_named_in_the_refusal(self, claims):
        hook, secret = made(claims)
        first = send(hook, ALERT, secret).json()["work_item"]
        Issue.objects.filter(id=first["id"]).update(archived_at="2026-12-01")
        assert send(hook, ALERT, secret).status_code == 409
        latest = log(claims, hook).json()["deliveries"][0]
        assert latest["result"] == "refused" and latest["code"] == "archived"
        assert latest["work_item"]["key"] == first["key"] and latest["work_item"]["gone"] == "archived"

    def test_a_large_body_is_not_kept_and_too_large_is_refused_unread(self, claims):
        hook, secret = made(claims)
        long = again(ALERT, message="x" * (70 * 1024))
        assert send(hook, long, secret).status_code == 201
        assert send(hook, None, secret, raw="{" + " " * (300 * 1024) + "}").status_code == 413
        too_large, large = log(claims, hook).json()["deliveries"]
        assert too_large["code"] == "too_large" and too_large["size"] > 300 * 1024
        assert too_large["reason"] == "The delivery is larger than 256 KB."
        note = entry(claims, hook, large["id"]).json()
        assert note["body"] is None and note["body_note"] == "Not kept: it is larger than 64 KB."

    def test_the_rate_limit_and_unknown_addresses_write_nothing(self, claims, monkeypatch):
        monkeypatch.setattr(intake_hooks, "RATE", "1/min")
        hook, secret = made(claims)
        assert send(hook, ALERT, secret).status_code == 201
        assert send(hook, again(ALERT, id="R-2"), secret).status_code == 429
        assert send({"id": "00000000-0000-0000-0000-000000000000"}, ALERT, secret).status_code == 404
        assert IntakeDelivery.objects.count() == 1

    def test_pages_and_filters(self, claims):
        hook, secret = made(claims)
        for n in range(3):
            send(hook, again(ALERT, id=f"P-{n}"), secret)
        send(hook, ALERT)
        assert [d["result"] for d in log(claims, hook, result="refused").json()["deliveries"]] == ["refused"]
        first = log(claims, hook, limit=2).json()
        assert len(first["deliveries"]) == 2 and first["more"] is True
        rest = log(claims, hook, limit=2, before=first["deliveries"][-1]["at"]).json()
        assert [d["external_id"] for d in rest["deliveries"]] == ["P-1", "P-0"] and rest["more"] is False
        assert log(claims, hook, result="lost").json()["error"] == (
            'Result: choose one of created, updated, refused, ignored, not "lost".'
        )
        assert log(claims, hook, before="yesterday").json()["error"] == (
            'Before: "yesterday" is not a time; send a delivery\'s "at" as it came.'
        )

    def test_only_admins_read_it_and_it_goes_with_the_hook(self, claims):
        hook, secret = made(claims)
        send(hook, ALERT, secret)
        refused = log(claims, hook, who="handler")
        assert refused.status_code == 403
        assert refused.json()["error"] == (
            "Only an admin of the Claims project, or of the workspace, sees and changes its hooks."
        )
        listed = client_for(claims["head"]).get(url(claims)).json()["hooks"][0]
        assert listed["last_delivery"]["result"] == "created" and listed["last_delivery"]["status"] == 201
        assert client_for(claims["head"]).delete(f"{url(claims)}{hook['id']}/").status_code == 200
        assert IntakeDelivery.objects.count() == 0
        gone = entry(claims, hook, "00000000-0000-0000-0000-000000000000")
        assert gone.status_code == 404
