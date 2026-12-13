# 0013. Retention: a setting per kind of row, removed by a daily cut, the audit trail kept unless an admin says

- Status: Accepted
- Date: 2026-12-13

## Context

test-plane's scheduler pruned one table: the activity ids it had handled (`custom_processed_activity`), after `KEEP_PROCESSED`, longer than any read reached back (`org/rules.py`, `prune_processed`). TeamOS keeps no such ids: Plane's activity task hands the rows to our reactions ([backend.md](../backend.md#reacting-to-work-item-changes)). What grows every day in TeamOS's own tables is the audit trail (each row an event: who changed what), the inbox's notifications, and the intake hooks' delivery logs, each with what was sent. The plan's row asks for retention jobs for events, notifications and logs. Plane removes its own logs (API activity, webhook deliveries, email) after the days in its environment.

## Options

- Fixed times in code, as test-plane's `KEEP_PROCESSED`.
- A workspace setting per kind of row, in days, with 0 for "kept for ever", removed by a scheduled job per kind.
- One setting for everything.

## Decision

A setting per kind (`workspace_settings.py`): `notification_days` (90), `delivery_days` (30) and `audit_days` (0, kept for ever). Three jobs of their own (`retention.py`): "remove old notifications", "remove old deliveries", "remove old audit rows", each in its own transaction, as every job ([backend.md](../backend.md#background-jobs)).

Settled without the owner:

- **The audit trail is kept by default**, and only an admin of the workspace changes `audit_days` (the settings' `admin_only`): it is the company's record of who changed what, and a role that may manage the company set-up, who changes the other settings, should not be able to erase it. Removing audit rows writes one audit row, by the System, saying how many and from when.
- **The cut is the start of the workspace's day**, `days` days back, so a row is kept for whole days and the five-minute passes of one day all cut at the same moment: the first removes what came of age, the rest find nothing, and the audit trail gets at most one "Removed …" row a day once the backlog is gone. A pass removes at most `BATCH` (5000) rows of each kind; the rest go on the next pass.
- **An overdue notice is kept while its work item is open.** The overdue rule tells once per task and deadline by finding its notification; removed while the task is still overdue, it would tell again. Every other kind is sent once, by an event or on one day, so its removal sends nothing again.
- **Read or not**, a notification goes at its age.
- **Plane's own logs are left to Plane** (`API_ACTIVITY_LOG_RETENTION_DAYS`, `WEBHOOK_LOG_RETENTION_DAYS`, `EMAIL_LOG_RETENTION_DAYS`).

## Consequences

- Each company sets how long it keeps what, on the Admin page's Retention group; nothing is removed from the audit trail until an admin asks for it.
- A notification older than its days is gone from the inbox and its unread count; the work item it was about stays, with Plane's own history.
- A hook's delivery log shows the last `delivery_days` days; the work items the deliveries made stay, with their external ids, so a resend still updates rather than duplicates.
- No migration: the settings are rows of `teamos_setting`, and the jobs delete rows of our own tables only. Plane's tables are not touched.
