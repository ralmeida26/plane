# 0010. Dashboards are data, and their widgets read Plane's tables live

- Status: Accepted; amended by [0011](0011-kpis-are-dashboards-of-measures.md)
- Date: 2026-12-13

## Context

test-plane had one Dashboard page, the same for everyone (`static/dashboard.html`). It fetched every work item of the viewer's projects through Plane's API, in the browser, a thousand at a time, and counted them there; a company could not change what it showed. Its Survey KPI page did the same for the surveyors. TeamOS serves many companies ([0006](0006-shared-with-other-companies.md)), each wanting its own figures, and a workspace can hold many more work items than a browser should fetch.

## Options

- Keep fixed pages, rebuilt in the web app, counting in the browser.
- Copy Plane's work items into tables of ours, or keep counts up to date as work items change, and read those.
- Keep each dashboard and its widgets as rows of ours, and count each widget from Plane's own tables when it is shown, with Plane's own rule for what the person looking may read.

## Decision

Dashboards and widgets are data (`teamos_dashboard`, `teamos_widget`): any number per workspace, made, shared and arranged by its people. A widget's figures are a query on Plane's tables when it is shown (`apps/api/plane/teamos/widgets.py`), never stored, and only over the work items the person could open in Plane: those of the projects they are a member of, and in a project where a guest sees only their own, only theirs. A dashboard shared with the workspace shares its layout; each person sees their own figures.

A dashboard counts one project, picked when it is made and changed when it is edited (`teamos_dashboard.project`): every widget counts that project, or, with none, all the projects of whoever is looking. A widget picks no projects of its own. People think of a dashboard as being about a project, and one choice per dashboard cannot leave one widget counting every project by mistake.

## Consequences

- Nothing to keep in step: a widget is as current as Plane, and no copy can leak what someone may not see.
- Each widget costs a query when it is shown. The queries use Plane's own indexes; a company with very many work items may need indexes of ours later, on our tables only ([0004](0004-own-tables-in-plane-database.md)).
- A new kind of widget is a function in `widgets.py` and a component in the web app, not a new page; the old Dashboard becomes a template a company copies, and a KPI such as test-plane's Survey KPI a dashboard of general measures ([0011](0011-kpis-are-dashboards-of-measures.md)).
- Templates are code (`dashboard_templates.py`), not rows: a dashboard made from one, or copied from another, is an ordinary dashboard with its own widgets, so a company changes its copy without changing the template or anyone else's dashboard, and a template that changes in a later release changes no dashboard already made from it. A module may add its own.
- A widget on a project the viewer is not in counts nothing there, and says so without naming it.
- A dashboard cannot mix widgets on different projects: two dashboards do what one mixed dashboard would. A copy starts on the project of the dashboard it copies, when the person is in it, and a project deleted for good in Plane leaves its dashboards on all the viewer's projects, which the page says.
