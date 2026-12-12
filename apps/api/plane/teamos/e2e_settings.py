# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Plane's production settings, for the installation of the end-to-end tests only.

teamos/e2e/docker-compose.e2e.yml points the api container at this module (DJANGO_SETTINGS_MODULE, which
Plane's manage.py, wsgi.py, asgi.py and celery.py read only as a default). Plane limits requests without a
sign-in to 30 a minute for each address (DEFAULT_THROTTLE_RATES "anon" in plane/settings/common.py); every
page of the web app asks GET /api/instances/ before anyone signs in, and every scenario comes from the same
address, so the scenarios reach that limit and the web app shows "Looks like Plane didn't start up
correctly!". Here that limit is raised; everything else is Plane's own.
"""

from plane.settings.production import *  # noqa: F403 (Plane's settings, as they are)
from plane.settings.production import REST_FRAMEWORK

REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_RATES": {**REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"], "anon": "6000/minute"},
}
