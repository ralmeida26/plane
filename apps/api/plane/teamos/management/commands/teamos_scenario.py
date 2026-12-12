# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
"""manage.py teamos_scenario setup: makes one end-to-end scenario's workspace, people and org chart.

The scenario runner (teamos/e2e/) sends its document on standard input and reads the answer, a JSON
document, on standard output: the workspace, and a session key for each person. The keys sign the
browser in; they are secrets of a throw-away installation, so the runner keeps them to itself. A refusal
says why on standard error and exits with 1. See plane/teamos/scenarios.py.
"""

import json
import sys

from django.core.management.base import BaseCommand, CommandError

from plane.teamos.scenarios import ScenarioError, setup


class Command(BaseCommand):
    help = "Make an end-to-end scenario's workspace, people and org chart (only where TEAMOS_E2E=1)."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=["setup"])

    def handle(self, *args, **options):
        try:
            document = json.loads(sys.stdin.read() or "{}")
        except json.JSONDecodeError as error:
            raise CommandError(f"The scenario document is not JSON: {error}.") from error
        try:
            answer = setup(document)
        except ScenarioError as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(answer))
