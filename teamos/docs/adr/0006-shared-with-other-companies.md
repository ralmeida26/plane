# 0006. Share TeamOS with other companies, each on its own installation

- Status: Accepted
- Date: 2026-12-12

## Context

TeamOS was first planned for one company: the apps in test-plane, rebuilt inside our copy of Plane ([0001](0001-build-inside-our-own-copy-of-plane.md)). It will be shared with other companies too, and each of them has its own people, task types, templates and projects.

test-plane was written for one company, and parts of it show it. The pages and the backend find their projects by fixed identifiers (`TSK` for tasks, `SRV` for surveyor jobs). Surveyor jobs and the Survey KPI page belong to one company's line of work. Tasks and templates follow one company's process: a task type has one next type, recurrence is weekly or monthly, escalation follows one fixed recipe, and fields live in two separate JSON lists.

Plane Community Edition keeps its sign-in methods, mail and God mode settings per installation, not per workspace.

## Options

- Each company runs its own installation, with one workspace.
- One installation that we host, with a workspace for each company.
- Support both.

## Decision

Each company runs its own installation of TeamOS, with one workspace, and nothing in the code belongs to one company.

- A company's role map, task types, templates, projects, limits and wording are data in its own workspace, set on its pages. The code names no company, project identifier or line of work.
- A feature that only some companies need, such as surveyor jobs, is a module each company turns on or leaves off.
- A new installation starts empty. A page that needs something not set up yet says what is missing instead of failing.

## Consequences

- Companies stay apart without extra work: each has its own database, and Plane's instance settings stay each company's own.
- The task and template tables are reshaped before any installation holds data, so that any company's process fits: one table of field definitions with typed values, transitions between task types that can branch, recurrence rules, and escalation steps each company sets.
- Tests and end-to-end scenarios run on at least two different company setups, so a feature cannot work for one company only.
- Each company upgrades its own installation, so a fix reaches a company only when it upgrades. Releases are tagged with notes on what an upgrade does, and every migration has to work on an installation that holds data, not only on a fresh one.
- Other companies need an install and upgrade guide, and docs written for any company.
- Plane is AGPL-3.0, so a company that gets TeamOS gets its source under the same licence, and may change it and pass it on. TeamOS cannot be sold as closed software.
- A hosted installation for many companies is not supported. Moving to one later would need per-company settings in place of Plane's instance settings, and a check that no company sees another's data.
