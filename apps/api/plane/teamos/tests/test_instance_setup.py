# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Only the address in TEAMOS_ADMIN_EMAIL sets up God mode on a new installation (instance_setup.py), through the
marked lines in Plane's setup view (InstanceAdminSignUpEndpoint)."""

import uuid
from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client
from django.utils import timezone

from plane.db.models import User
from plane.license.models import Instance, InstanceAdmin
from plane.teamos import instance_setup

SETUP = "/api/instances/admins/sign-up/"
FORM = {
    "email": "Owner@Example.com",
    "password": "a-Long-and-strong-passphrase-42",
    "first_name": "Olive",
    "last_name": "Owner",
    "company_name": "Harbour",
}


@pytest.fixture
def new_installation(db):
    """An installation nobody has set up yet."""
    Instance.objects.all().delete()
    return Instance.objects.create(
        instance_name="New",
        instance_id=str(uuid.uuid4()),
        current_version="1.5.0",
        domain="http://localhost",
        last_checked_at=timezone.now(),
        is_setup_done=False,
    )


def send(form):
    client = Client(HTTP_USER_AGENT="Mozilla/5.0")
    answer = client.post(SETUP, form, follow=False)
    assert answer.status_code == 302
    return {key: values[0] for key, values in parse_qs(urlparse(answer.url).query).items()}


@pytest.mark.django_db
class TestSetup:
    def test_another_address_is_sent_back_with_the_reason_and_what_was_typed(self, new_installation, monkeypatch):
        monkeypatch.setenv(instance_setup.VARIABLE, " owner@example.com ")
        query = send({**FORM, "email": "someone@example.com"})
        assert query["teamos_refusal"] == instance_setup.NOT_THIS_ADDRESS
        assert query["error_message"] == "INVALID_ADMIN_EMAIL"
        assert query["email"] == "someone@example.com"
        assert query["first_name"] == "Olive" and query["company_name"] == "Harbour"
        assert "password" not in query
        assert "owner@example.com" not in str(query)
        assert not InstanceAdmin.objects.exists()
        assert not User.objects.filter(email="someone@example.com").exists()

    def test_the_address_set_becomes_the_instance_admin(self, new_installation, monkeypatch):
        monkeypatch.setenv(instance_setup.VARIABLE, "owner@example.com")
        query = send(FORM)
        assert "teamos_refusal" not in query and "error_code" not in query
        assert InstanceAdmin.objects.get().user.email == "owner@example.com"

    def test_unset_anyone_may_as_in_plane(self, new_installation, monkeypatch):
        monkeypatch.delenv(instance_setup.VARIABLE, raising=False)
        send({**FORM, "email": "first@example.com"})
        assert InstanceAdmin.objects.get().user.email == "first@example.com"

    def test_a_setting_that_is_not_an_address_lets_nobody_and_is_logged(self, new_installation, monkeypatch, caplog):
        monkeypatch.setenv(instance_setup.VARIABLE, "not an address")
        assert send(FORM)["teamos_refusal"] == instance_setup.BAD_SETTING
        assert not InstanceAdmin.objects.exists()
        assert "TEAMOS_ADMIN_EMAIL is not an email address" in caplog.text

    def test_a_malformed_address_keeps_plane_s_own_refusal(self, new_installation, monkeypatch):
        monkeypatch.setenv(instance_setup.VARIABLE, "owner@example.com")
        query = send({**FORM, "email": "not-an-email"})
        assert query["error_message"] == "INVALID_ADMIN_EMAIL"
        assert "teamos_refusal" not in query
