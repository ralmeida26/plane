# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Fixtures for our tests, which run with Plane's in one pytest run.

Plane's fixtures live in plane/tests/conftest.py, which pytest applies only to tests in that folder;
importing them here lets our tests use the same ones. Each test runs in a transaction that is rolled
back at its end (pytest-django's django_db), so a test leaves no data behind.
"""

import pytest

from plane.db.models import Issue, Project
from plane.tests.conftest import api_client, create_user, session_client, user_data, workspace  # noqa: F401
from plane.tests.conftest_external import mock_celery, mock_redis  # noqa: F401


@pytest.fixture
def project(workspace, create_user):  # noqa: F811 (the fixtures imported above)
    """A project in Plane's test workspace, whose owner is its admin."""
    return Project.objects.create(name="Tasks", identifier="TASK", workspace=workspace, created_by=create_user)


@pytest.fixture
def issue(project, create_user):  # noqa: F811 (the fixtures imported above)
    """A work item in that project."""
    return Issue.objects.create(
        name="Survey the roof",
        project=project,
        workspace=project.workspace,
        created_by=create_user,
        priority="none",
    )
