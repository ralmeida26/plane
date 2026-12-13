# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Harbour, the company most endpoint tests use (the company fixture in conftest.py), and its helpers."""

import datetime

from django.utils import timezone
from rest_framework.test import APIClient

from plane.db.models import User
from plane.license.models import Instance, InstanceAdmin

LONG_AGO = datetime.date(2020, 1, 1)


def user(name):
    return User.objects.create(email=f"{name}@example.com", username=name, first_name=name.title())


def make_instance_admin(someone):
    """Make someone the instance admin, as God mode's setup form does, in the installation's one Instance."""
    instance = Instance.objects.first() or Instance.objects.create(
        instance_name="", instance_id="teamos-test", current_version="0", last_checked_at=timezone.now()
    )
    InstanceAdmin.objects.get_or_create(instance=instance, user=someone, defaults={"role": 20})


def client_for(someone):
    client = APIClient()
    client.force_authenticate(user=someone)
    return client
