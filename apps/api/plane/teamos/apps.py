# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

from django.apps import AppConfig


class TeamosConfig(AppConfig):
    # The label names our tables: a model Foo gets the table teamos_foo, beside Plane's own.
    name = "plane.teamos"
    label = "teamos"
    verbose_name = "TeamOS"

    def ready(self):
        from django.db.models.signals import post_migrate

        from .jobs import ensure_schedules
        from .system import ensure_system_user
        from .workspaces import refresh_instance

        # Our beat rows (jobs.SCHEDULES), written after every migrate, as the migrator runs on each deploy.
        post_migrate.connect(ensure_schedules, sender=self, dispatch_uid="teamos-ensure-schedules")
        # The system user, made or repaired the same way: a migration of ours touches only teamos_* tables.
        post_migrate.connect(ensure_system_user, sender=self, dispatch_uid="teamos-system-user")
        # Plane keeps its instance answer for two hours; a new TEAMOS_MAX_WORKSPACES shows at once after a deploy.
        post_migrate.connect(refresh_instance, sender=self, dispatch_uid="teamos-refresh-instance")
