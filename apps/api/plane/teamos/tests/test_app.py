# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

import pytest
from django.apps import apps
from django.urls import resolve, reverse
from rest_framework import status

from plane.teamos.views import TeamosEndpoint


@pytest.mark.unit
def test_app_is_installed_with_the_teamos_label():
    config = apps.get_app_config("teamos")
    assert config.name == "plane.teamos"


@pytest.mark.unit
def test_api_is_served_under_api_teamos():
    assert reverse("teamos") == "/api/teamos/"
    assert resolve("/api/teamos/").func.view_class is TeamosEndpoint


@pytest.mark.contract
@pytest.mark.django_db
def test_signed_in_user_reaches_the_api(session_client):
    response = session_client.get("/api/teamos/")
    assert response.status_code == status.HTTP_200_OK
    assert response.data == {"name": "TeamOS"}


@pytest.mark.contract
@pytest.mark.django_db
def test_signed_out_request_is_refused(api_client):
    response = api_client.get("/api/teamos/")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
