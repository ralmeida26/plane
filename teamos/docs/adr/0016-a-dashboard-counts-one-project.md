# 0016. A dashboard counts one project, picked when it is made

- Status: Accepted
- Date: 2026-12-13
- Amends: [0009](0009-dashboards-read-plane-live.md) (each widget picking its own projects)

## Context

Each widget had its own list of projects (`config.projects`), picked in its editor. Making a dashboard about one project, such as the Survey KPI, meant ticking the same project in every widget, and one missed widget silently counted every project. People think of a dashboard as being about a project, not of each widget as being about one.

## Decision

The project is the dashboard's (`teamos_dashboard.project`), picked first in New dashboard and changed in Edit the dashboard: one project every widget counts, or none, all the projects of whoever is looking. A widget's editor no longer offers projects, and the server drops any it is sent. The person picks a project they are a member of; an admin keeping a shared dashboard may leave its project as it is. Migration `0011_dashboard_project` gives each dashboard whose widgets all named the same one project that project, and drops the widgets' lists.

## Consequences

- One choice per dashboard instead of one per widget; the dashboard's page says which project it counts.
- A dashboard can no longer mix widgets on different projects: one whose widgets named different projects now counts all the viewer's projects. Two dashboards do what one mixed dashboard did.
- A copy starts on the project of the dashboard it copies, when the person is in it.
- A project deleted for good in Plane leaves its dashboards on all the viewer's projects (the link is set to null), and the page then says so.
