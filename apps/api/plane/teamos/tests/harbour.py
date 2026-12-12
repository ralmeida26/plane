# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Harbour, the company most endpoint tests use (the company fixture in conftest.py), and its helpers."""

import datetime

from rest_framework.test import APIClient

from plane.db.models import User

LONG_AGO = datetime.date(2020, 1, 1)


def user(name):
    return User.objects.create(email=f"{name}@example.com", username=name, first_name=name.title())


def client_for(someone):
    client = APIClient()
    client.force_authenticate(user=someone)
    return client
