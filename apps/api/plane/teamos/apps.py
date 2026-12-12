# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.apps import AppConfig


class TeamosConfig(AppConfig):
    # The label names our tables: a model Foo gets the table teamos_foo, beside Plane's own.
    name = "plane.teamos"
    label = "teamos"
    verbose_name = "TeamOS"
