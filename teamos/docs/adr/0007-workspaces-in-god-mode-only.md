# 0007. Create workspaces in God mode only, so many per installation

- Status: Accepted
- Date: 2026-12-12

## Context

Each company runs its own installation, with one workspace ([0006](0006-shared-with-other-companies.md)). Plane lets every signed-in person create a workspace of their own, and the instance admin create any number in God mode. Plane has one setting about it, "Prevent anyone else from creating a workspace" (`DISABLE_WORKSPACE_CREATION`), kept in its database and switched in God mode, and nothing that limits how many workspaces there are. test-plane enforced both rules in its proxy, in front of Plane, with the limit in an environment variable (`MAX_WORKSPACES`).

Plane's own tests create workspaces through the web app's create request, and they run with ours in CI.

## Options

- Refuse the web app's create request always, in a marked line of Plane's view. Plane's own tests of that request then fail.
- Use Plane's own setting for "God mode only", on from a TeamOS installation's first start, and add the limit as a TeamOS setting that both of Plane's create views check.

## Decision

Workspaces are created in God mode only through Plane's own setting, which a TeamOS installation turns on the first time it starts (`DISABLE_WORKSPACE_CREATION` in `teamos/deploy/docker-compose.teamos.yml`). How many workspaces an installation may hold is a TeamOS setting in God mode (1 unless set; 0 for no limit), kept in a table of ours for settings of the whole installation, `teamos_instance_setting`. Both of Plane's create views check it after their own checks, in marked lines.

## Consequences

- Plane's tests keep passing: they start with Plane's setting off and no workspace.
- The instance admin can switch "God mode only" off again in God mode, as Plane allows; the limit still holds then.
- Settings of the whole installation now have a home: `teamos_instance_setting`, one row per key, set on God mode's TeamOS page.
