# 0004. Keep the company data in tables of our own in Plane's database

- Status: Accepted
- Date: 2026-12-12

## Context

In test-plane the company data sits in Plane's database, in tables named `custom_*`. They are created by a SQL file applied on every start, not by migrations, and some of them hold lists of ids where a foreign key would belong. A database review of them found 15 problems, among them checks re-created on every start and an activity log read in a fixed time window.

## Options

- A separate database, holding a copy of the Plane data the company apps need.
- Tables of our own in Plane's database, beside Plane's.

## Decision

Tables of our own in Plane's database.

- They are named `teamos_*`, defined as Django models in our app, and changed only through our own migrations in `apps/api/plane/teamos/migrations/`. Plane's `makemigrations` adds our app's line to `apps/api/migrations_lockfile.txt`, as it does for Plane's own apps.
- They point at Plane's workspaces, projects, work items and users with foreign keys, and use join tables instead of lists of ids.
- Plane's tables and Plane's migration files are never changed. Extra data about a Plane item goes in a table of ours that points at it.
- Plane's data is never copied. Our code reads it where it is, through Plane's models.
- CI fails any migration of ours that touches a table not named `teamos_*`. Our code uses Plane's database user, so this check takes the place of the separate database role the review asked for.

## Consequences

- Our data and Plane's can be joined, saved in one transaction and backed up together, with nothing to keep in sync.
- One database serves both, so a bad migration of ours could harm Plane's data. The CI check guards it, and every deploy starts with a backup.
- Migrations, Plane's and ours, may not run backwards. Going back to an older version means restoring the backup with the old images.
- A Plane release that drops or renames a table we point at shows up in our migrations and tests when the release is merged.
- test-plane's data is not moved by default. If real data must move at the switch, a one-off import copies it from the `custom_*` tables into the `teamos_*` ones.
