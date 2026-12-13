# Decision records

Each file here records one decision about TeamOS: what we knew, what we chose, and what follows from it. Read them to learn why the repository is the way it is, before changing something that looks odd.

| No.                                                         | Decision                                                                                                | Status   |
| ----------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | -------- |
| [0001](0001-build-inside-our-own-copy-of-plane.md)          | Build TeamOS inside our own copy of Plane                                                               | Accepted |
| [0002](0002-one-private-repository.md)                      | Keep our copy of Plane in one private repository                                                        | Accepted |
| [0003](0003-backend-inside-plane.md)                        | Build the backend as a Django app inside Plane's                                                        | Accepted |
| [0004](0004-own-tables-in-plane-database.md)                | Keep the company data in tables of our own in Plane's database                                          | Accepted |
| [0005](0005-merge-plane-releases-before-go-live.md)         | Merge Plane's releases after the last phase, before go-live                                             | Accepted |
| [0006](0006-shared-with-other-companies.md)                 | Share TeamOS with other companies, each on its own installation                                         | Accepted |
| [0007](0007-workspaces-in-god-mode-only.md)                 | Create workspaces in God mode only, so many per installation                                            | Accepted |
| [0008](0008-sign-up-by-invitation-sign-in-by-code.md)       | Sign up by invitation only, sign in by a unique code                                                    | Accepted |
| [0009](0009-dashboards-read-plane-live.md)                  | Dashboards are data, and their widgets read Plane's tables live                                         | Accepted |
| [0010](0010-inbound-webhooks.md)                            | Inbound webhooks take the sender's own JSON, with a secret per hook                                     | Accepted |
| [0011](0011-survey-jobs-module.md)                          | Survey jobs are a module, off until a company turns it on, with visits as rows                          | Accepted |
| [0012](0012-kpis-are-dashboards-of-measures.md)             | A KPI is a dashboard of general measures, not widgets of its own                                        | Accepted |
| [0013](0013-retention.md)                                   | Retention: a setting per kind of row, removed by a daily cut, the audit trail kept unless an admin says | Accepted |
| [0014](0014-only-the-instance-admin-edits-the-org-chart.md) | Only the instance admin edits the org chart                                                             | Accepted |
| [0015](0015-one-way-in-for-outside-sources.md)              | Inbound webhooks are the one way in for outside sources, pushed or pulled                               | Accepted |
| [0016](0016-a-dashboard-counts-one-project.md)              | A dashboard counts one project, picked when it is made                                                  | Accepted |

## Adding one

1. Copy the template below into a new file with the next number and a few words of the title: `0007-short-title.md`.
2. Write it in plain words, and keep it short: a page at most.
3. Add it to the table above, and open a pull request.

A record is never rewritten once it is accepted. When a decision changes, write a new record, and set the old one's status to "Superseded by 00NN".

Status is one of: **Proposed** (written, not yet agreed), **Accepted**, **Superseded by 00NN**.

## Template

```markdown
# 00NN. Title: the decision, in a few words

- Status: Proposed
- Date: YYYY-MM-DD

## Context

What we knew when we decided, and what forced a choice.

## Options

- Option one
- Option two

## Decision

What we chose, stated as a rule someone can follow.

## Consequences

What gets easier, what gets harder, and what we now have to do.
```
