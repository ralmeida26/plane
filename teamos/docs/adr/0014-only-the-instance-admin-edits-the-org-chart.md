# 0014. Only the instance admin edits the org chart

- Status: Accepted
- Date: 2026-12-13

## Context

The org chart (levels, departments, roles, who reports to whom, and the people in it) decides who sees and assigns whose work. Until now, anyone with "Edit the org chart" changed it: a workspace admin, or a role or level with the setting `can_edit_chart`. The same setting also opened the Admin page, the task types and intake templates, the workspace settings, "Run the rules now" and the audit trail.

The company's tickets (AXX-92 to AXX-94) ask for a super user above the admins who alone changes the structure, refused by the server for anyone else. In a TeamOS installation that person is the instance admin: they set the installation up in God mode, create its workspace ([ADR 0007](0007-workspaces-in-god-mode-only.md)), and their place in it is already locked against the other admins (`members.py`).

## Options

- Keep "Edit the org chart" as a setting each company gives to the roles it chooses.
- Make the org chart the instance admin's alone, and keep the setting for the rest of the company set-up.
- Make everything the setting opens the instance admin's alone.

## Decision

Only the instance admin edits the org chart, whatever their role in the workspace or the chart (`Access.edits_chart`, `require_chart_editor()` in `permissions.py`): every change under `…/structure/` and `…/people/`, and what only an editor of the chart reads (people due to start or who have left, everyone's email and history). A workspace admin, or a role or level with `can_edit_chart`, is refused with `403`: "You may not edit the org chart: only the instance admin changes its levels, departments, roles and people."

`can_edit_chart` stays, under the name "Manage the company set-up": it still opens the Admin page, task types, intake templates, settings, "Run the rules now" and the audit trail, as before. The key keeps its name, so no migration is needed. The instance admin also reads the audit trail, which the Structure page shows them as its Logs.

## Consequences

- Nobody but the instance admin can change who reports to whom, by any route; the Structure and People pages show the others the reason and no edit controls.
- A company that gave "Edit the org chart" to an HR role must now ask the instance admin for every change to the chart. The setting it gave keeps opening the Admin page.
- The instance admin must be a member of the workspace to edit its chart, as they already must be to use God mode › People.
