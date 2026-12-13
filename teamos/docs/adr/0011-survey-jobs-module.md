# 0011. Survey jobs are a module: off until turned on, on a project the company picks, with visits as rows

- Status: Accepted
- Date: 2026-12-13

## Context

test-plane had a Surveyor project (identifier `SRV`) whose work items were survey jobs. A surveyor clocked in and out of a job with `plane-app/surveyor/survey.sh`, through Plane's public API: pick (assign, In survey, a "Clocked in" comment), submit (a "Clocked out" comment, Submitted) and release (back to the queue). A visit was a pair of comments with external ids, and its times were the comments' times. Its proxy (`org/surveyor.py`) refused any priority on the project's work items. Its Survey KPI page read the visits back from the comments. TeamOS is shared with other companies ([ADR 0006](0006-shared-with-other-companies.md)), and most of them have no surveyors.

## Options

- Rebuild it as it was: a fixed `SRV` identifier, the script calling Plane's public API, visits as comments.
- A module of ours: off until a company turns it on for a project it picks; the rules in the backend, behind endpoints that take a session or a person's API key; each visit a row, with the comments still written for people to read.
- Leave it out, and let a company keep its own script.

## Decision

A module of ours (`apps/api/plane/teamos/surveys.py`, `teamos_survey_visit`). It is off until an admin of the workspace picks its project in Admin › Set up (a `teamos_setting` row, as for the Tasks project), never by identifier. Pick, submit, release and show are endpoints with survey.sh's rules, its states found by group and its refusals in words, taking Plane's session or a person's key (`X-Api-Key`, Plane's own key check and limit), so a page, a phone or `teamos/tools/survey.sh` uses the same rules. Each visit is a row with its start and end; the "Clocked in by @name." comments are still written through Plane's own comment code. The no-priority rule is checked where Plane takes a work item's priority: TeamOS's create check, marked lines in Plane's update views (`PATCH`, `PUT`, the public API's `PATCH`) and an inbound webhook's delivery, refused with `SURVEY_NO_PRIORITY` and the reason, which Plane's pages show through marked lines.

Settled without the owner: clocking in someone else is for an admin of the project (survey.sh let any key holder name anyone); submit and release are for the visit's surveyor or an admin of the project (survey.sh let any key holder end any visit); the start date is set only when the job has none (survey.sh set today at every pick); a job is "ready for survey" in the project's Unstarted state, so Admin › Set up says so when Plane's default for new work items is still Backlog.

## Consequences

- A company without surveyors sees nothing of it: no buttons, no rule, no table rows.
- A visit is a row, not comments, so it does not depend on comments anybody may edit or delete; a comment deleted by hand no longer loses a visit. (The Survey KPI turned out a dashboard of general measures, which read Plane's record of state changes instead: [0012](0012-kpis-are-dashboards-of-measures.md).)
- A visit can only be open once per job (a database constraint), and two picks at the same moment take turns (the job is locked while it changes), where survey.sh relied on Plane refusing a second comment with the same external id.
- The priority rule adds marked lines to two of Plane's update views and five places in Plane's pages that now show the server's reason; a Plane release that moves them breaks the marker check or the e2e scenario, not silently the rule. Plane's Intake and bulk operations are not checked.
- Visits made by test-plane's script (comments) are not carried over; TeamOS starts with no visits.
