# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

# Plane's fixtures live in plane/tests/conftest.py, which pytest applies only to tests in that folder.
# Importing them here lets our tests use the same ones.
from plane.tests.conftest import api_client, create_user, session_client, user_data  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401
