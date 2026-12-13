# 0015. Inbound webhooks are the one way in for outside sources, pushed or pulled

- Status: Accepted
- Date: 2026-12-13

## Context

Companies want work items set from other systems in more shapes than one alert making one work item: a time clock that starts a shift on clock-in and finishes it on clock-out, a Notion database whose rows should become work items and stay current, a list of records in one request. Each could be its own feature with its own endpoint, settings and log; then every new source would add another. Inbound webhooks ([ADR 0010](0010-inbound-webhooks.md)) already map any JSON to a work item, check it as Plane's create views do, and log every delivery.

## Decision

Grow the hook into a standard pipeline (`intake_sources.py`, `intake_hooks.py`, `intake_pull.py`) instead of adding features beside it: records come in (pushed to the hook's address, or pulled by the hook on a schedule), an adapter makes them plain (`json` as sent, `notion` for Notion pages), and each record goes through the same mapping, template checks and log. A hook's `mode` (upsert, create or update) and its `match_key` (hooks that share one find each other's work items by external id) let two hooks work on one work item, as a clock-in and a clock-out do. Mappings may set the state, take times (and `{$now}`), and fill a new field type, Date and time. A sender that cannot send our header signs its body instead (HMAC-SHA256, Notion's and GitHub's way). A new source is a new adapter, not a new feature.

## Consequences

- Push and pull, one record or many, end in the same checks and the same delivery log (with its channel), so an admin reads one place to see why a record was refused.
- A hook now keeps secrets it must use, not just check: a signing key and the credentials it fetches with. They are encrypted with Plane's own key (`SECRET_KEY`, as Plane keeps its instance secrets), never shown again, and changing `SECRET_KEY` makes them unreadable: an admin enters them again. ADR 0010's "a hook cannot check a signature" no longer holds for a hook given a signing key; the bearer secret is still kept as a hash only.
- Pulling makes TeamOS call out to addresses an admin of a project chooses. Every fetch goes through Plane's SSRF-safe `pinned_fetch`, so the network inside is out of reach unless the operator allows it (`WEBHOOK_ALLOWED_IPS`, `WEBHOOK_ALLOWED_HOSTS`).
- Notion's webhooks carry no data, so each event costs a fetch of the page with the hook's token; a pull every 15 minutes is the simpler choice where minutes do not matter.
- Plane's dates have no time of day, so a time is kept in a Date and time field and its day in the work item's dates.
