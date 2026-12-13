# 0011. A KPI is a dashboard of general measures, not widgets of its own

- Status: Accepted
- Date: 2026-12-13
- Amends: [0010](0010-dashboards-read-plane-live.md) (no KPI is a template with widgets of its own)

## Context

test-plane had a Survey KPI page (`static/blank.html`): who is on a survey now, the average time per survey, the surveys completed and the time on survey against the previous period, the most and least busy surveyors, and a table of every surveyor, all read from the visits' comments. It could have become a template, with widgets of its own. TeamOS is shared with other companies ([0006](0006-shared-with-other-companies.md)), each with its own lines of work and its own KPIs: claims handled, tickets closed, inspections done. A widget per KPI, and a template per KPI, is code for every company and every KPI, and it never ends.

## Options

- Survey widgets and a Survey KPI template, counted from a table of survey visits. Exactly test-plane's figures, including idle time and working days; a new KPI is new code.
- General measures on the existing widgets, counted from Plane's own record of state changes: how many work items, how many completed, the average and total time in progress. Any project's work items have them; a KPI is a dashboard a company makes and names in its own words.

## Decision

The second. A widget's figure is a measure (`widgets.MEASURES`): `items` (created in the period), `completed` (completed in it), `average_time` (of those completed in it, the mean time each spent in progress) and `total_time` (the time spent in progress during it). In progress is a state of the started group; the stretches come from Plane's `issue_activities` rows for `state`, so nothing is copied and no table is added. The Number takes a measure and compares it with the same length of time just before the period; the Leaderboard ranks people by a measure; the Table has a column per measure; the Line chart draws the time measures. Every figure a widget shows can be renamed for its readers (`config.labels`, a label per figure id), besides the widget's own title.

A KPI such as test-plane's Survey KPI is then a dashboard an admin makes on the project it is about and shares; there is no template for it.

## Consequences

- A new KPI is a dashboard, not code: any company builds its own from the same widgets, in its own words, and shares it; its people copy it if they want their own.
- Time in progress is attributed to a work item's assignees now, so time spent while nobody was assigned counts as unassigned, and an average counts the whole time in progress of each work item completed, including stretches when it was handed back.
- test-plane's idle time per day and working days, which only make sense for clocked work, are not offered.
- Plane writes a state change's activity in its worker, so a time in progress can show a few seconds after the change.
