# The TeamOS backend

TeamOS's backend is a Django app inside Plane's own backend: `apps/api/plane/teamos/`. It runs in Plane's `api`, `worker`, `beat-worker` and `migrator` containers, from the same backend image, so it adds no service of its own.

## How it joins Plane

Four marked lines in Plane's files:

| Plane file                                        | Line                                                                                                                                                                                                              |
| ------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `apps/api/plane/settings/common.py`               | `"plane.teamos"` in `INSTALLED_APPS`                                                                                                                                                                              |
| `apps/api/plane/urls.py`                          | `path("api/teamos/", include("plane.teamos.urls"))`, first in `urlpatterns` so none of Plane's `api/` routes can take our URLs                                                                                    |
| `apps/api/plane/bgtasks/issue_activities_task.py` | `from plane.teamos.hooks import activity_saved`, and at the end of `issue_activity`, `activity_saved(type, issue_id, issue_activities_created)` ([Reacting to work item changes](#reacting-to-work-item-changes)) |

The app's label is `teamos`, so a model `Foo` gets the table `teamos_foo` beside Plane's tables. Our migrations live in `apps/api/plane/teamos/migrations/`, are made with Plane's `makemigrations` (which also updates `apps/api/migrations_lockfile.txt`), and touch only `teamos_*` tables. Plane's `makemigrations` rewrites the lockfile whole, so it cannot carry a `TEAMOS:` marker; it is listed in `teamos/ci/unmarked-files.txt`.

## Tables

The models are in `apps/api/plane/teamos/models/`, one file per area. Migration `0001_initial` is test-plane's `custom_*` tables (`plane-app/org/schema.sql`), rebuilt as Django models. Migration `0002_shaped_for_any_company` reshapes tasks and templates so that any company's process fits ([ADR 0006](adr/0006-shared-with-other-companies.md)); see [Shaped for any company](#shaped-for-any-company). Migration `0003_rule_reasons` gives every rule its reason ([Errors](#errors)); it changes no table.

What changed from test-plane's tables:

- Each `custom_x` table is now `teamos_x`.
- An id that points at a row of Plane's (a workspace, project, work item, label, state or user) or of ours is a foreign key, so the database checks it.
- A list of ids in a `uuid[]` column is now a join table, as the table below shows.
- `created_at` and `updated_at` are set by Django on every save (test-plane set `updated_at` by hand, and missed it in places).
- Every row has a random `id`, except `teamos_task`, whose key is the Plane work item. A table that had a two-column key (`custom_setting`, `custom_notification_pref`, `custom_manager_snapshot`) has an `id` and a unique constraint on those columns.
- `custom_audit.at` is now `created_at`.
- Each check and partial unique index of `schema.sql` is a named constraint (`teamos_<table>_..._check`, `..._unique`). A refused write names it in its error.

| Area (file)                                    | Tables                                                                                                                                                                                     |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Role map (`org.py`)                            | `teamos_level`, `teamos_level_assign_department`, `teamos_department`, `teamos_role`, `teamos_role_assign_department`, `teamos_person`, `teamos_person_history`, `teamos_manager_snapshot` |
| Tasks (`tasks.py`)                             | `teamos_task_type`, `teamos_task_type_field`, `teamos_intake_template`, `teamos_intake_template_field`, `teamos_intake_template_first_type`, `teamos_task`                                 |
| Fields (`fields.py`)                           | `teamos_field`, `teamos_field_option`, `teamos_field_value`                                                                                                                                |
| Task flow (`flow.py`)                          | `teamos_task_type_transition`, `teamos_task_schedule`, `teamos_escalation_step`                                                                                                            |
| Work item templates (`templates.py`)           | `teamos_work_item_template`, `teamos_work_item_template_field`, `teamos_work_item_template_label`, `teamos_work_item_template_assignee`, `teamos_work_item_template_assignee_role`         |
| Audit, settings, notifications (`activity.py`) | `teamos_audit`, `teamos_setting`, `teamos_saved_filter`, `teamos_notification`, `teamos_notification_pref`                                                                                 |

The join tables that replace id lists:

| Was                                                                        | Now                                                                                                                |
| -------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| `custom_level.assign_departments`, `custom_role.assign_departments`        | `teamos_level_assign_department`, `teamos_role_assign_department`                                                  |
| `custom_intake_template.first_type_ids`                                    | `teamos_intake_template_first_type`, with a `position` for the order                                               |
| `custom_work_item_template.label_ids`, `assignee_ids`, `assignee_role_ids` | `teamos_work_item_template_label`, `teamos_work_item_template_assignee`, `teamos_work_item_template_assignee_role` |

Not carried over:

- `custom_setup_invitation`: Plane's own invitations take its place (phase 4).
- `custom_org_chart`: test-plane no longer reads it.
- `custom_processed_activity` and `custom_activity_watermark`: they come back with the hook in Plane's activity task, in a later migration.

### Shaped for any company

test-plane's tasks and templates followed one company's process. Migration `0002` replaces each of those parts with rows a company sets:

| test-plane had                                                                                                                                                                            | TeamOS has                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Three field lists in JSON: `custom_intake_template.fields`, `custom_work_item_template.fields`, and the values in `custom_task.intake_data` or as `Label: value` lines in the description | One field list per workspace, `teamos_field` (with `teamos_field_option` for a choice field). Task types, intake templates and work item templates each name the fields they ask for, with `required` and `position` (`teamos_task_type_field`, `teamos_intake_template_field`, `teamos_work_item_template_field`). A value is a `teamos_field_value` row on the work item, in the column for its type (`value_text`, `value_number`, `value_date`, `value_option`, `value_user`, `value_bool`), so it can be searched and sorted. |
| `custom_task_type.next_type`: one type follows another                                                                                                                                    | `teamos_task_type_transition`: when a task is completed (or cancelled), a task of each matching transition's type is made, so a flow can branch. `when_option` limits a transition to tasks whose choice field has that option. A task names its `previous_issue` and the `transition` that made it, and the same transition never makes a second task after the same one.                                                                                                                                                         |
| `custom_task_type.recurrence`: `weekly` or `monthly`                                                                                                                                      | `teamos_task_schedule`: every `interval` days, weeks, months or years from `starts_on`, weekly on chosen `weekdays` (0 Monday to 6 Sunday), monthly on a `month_day` (-1 the last). A task made by a schedule names it and its date (`scheduled_for`), one task per date.                                                                                                                                                                                                                                                          |
| The `escalation_days` setting: the team lead after N working days overdue, the role above after 2N                                                                                        | `teamos_escalation_step`: steps in order of `position`, each after a number of working days overdue, to the team lead, the role above, or a named role, and optionally a new priority. A task type can have its own steps; the workspace's apply to the others. `teamos_task.escalation_level` is the position of the last step taken.                                                                                                                                                                                             |

The rules that read these rows come with the features in phase 4. The database already refuses rows that could not run: a weekly schedule with no weekdays, a type that follows itself with no condition, a role step with no role, a value in two columns.

### Plane's models

Our code reaches Plane's models only through `apps/api/plane/teamos/plane.py`, so a Plane release that renames or moves one breaks that file and its tests, not every file of ours. Users are referred to with `settings.AUTH_USER_MODEL`, as Plane does.

A link from one of our tables to one of Plane's has `related_name="+"`:

- Plane's models get no new attribute.
- Plane's soft delete (setting `deleted_at`, then `soft_delete_related_objects` in `plane/bgtasks/deletion_task.py`) does not reach our rows.
- Only when Plane deletes a row for good does its `on_delete` act on ours, as test-plane's foreign keys did: a task goes with its work item (`CASCADE`), and a notification keeps its row with the work item emptied (`SET_NULL`).

## The API

Everything is under `/api/teamos/`. Plane's proxy already sends `/api/*` to the `api` container, so nothing changes in the proxy. Our views extend `TeamosView` (`views.py`), which extends Plane's `BaseAPIView`: a request needs Plane's own session, the one the web app signs in with, and a request without one gets `401`. Every error comes back in one shape ([Errors](#errors)).

| Method and path                                                            | Who                                               | Returns                                                                                                                                    |
| -------------------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `GET /api/teamos/`                                                         | any signed-in user                                | `{"name": "TeamOS"}`: shows that TeamOS is installed                                                                                       |
| `GET /api/teamos/workspaces/<slug>/me/`                                    | an active member of the workspace                 | What the user may do there (below), so a page shows only what they can use                                                                 |
| `GET /api/teamos/workspaces/<slug>/audit/`                                 | whoever may edit the org chart (`can_edit_chart`) | The audit trail, newest first ([Audit trail](#audit-trail))                                                                                |
| `GET /api/teamos/workspaces/<slug>/structure/`                             | an active member of the workspace                 | The levels, departments and roles, and what each may do ([Structure](#structure))                                                          |
| `POST`, `PATCH`, `DELETE` under `/api/teamos/workspaces/<slug>/structure/` | whoever may edit the org chart (`can_edit_chart`) | The structure as it is after the change ([Structure](#structure))                                                                          |
| `GET /api/teamos/workspaces/<slug>/people/`, `GET …/people/<id>/`          | an active member of the workspace                 | The people in the chart, and a person's profile ([People](#people))                                                                        |
| `POST …/people/`, `PATCH …/people/<id>/`                                   | whoever may edit the org chart (`can_edit_chart`) | The person's profile after the change, or with `?review=1` the review ([People](#people))                                                  |
| Any other address under `/api/teamos/`                                     | any signed-in user                                | `404` with "There is no TeamOS API at this address.", or, when only the last slash is missing, "Add a slash at the end of the address: …/" |

A view under `/api/teamos/workspaces/<slug>/` extends `WorkspaceEndpoint` (`views.py`): only active members of that workspace get in. Anyone else, and a slug that does not exist, gets `403` with `{"error": "You are not a member of this workspace.", "code": "not_a_member"}`.

## Permissions

Who may do what comes from two places (`permissions.py`, `rolemap.py`):

- **Plane's workspace role.** A workspace admin (Plane's role 20) may do everything. Members (15) and guests (5) get what the role map gives them.
- **The role map.** The person linked to the user's login, while they are in the chart today (from `start_date`, until the day before `end_date`, in the workspace's time zone), gets each permission from their role's own setting, else their level's, else what the chart implies:
  - Whoever leads others (another role reports to theirs, or it is a department's lead role) may assign and reassign in their own department, and sees it and every department below.
  - The top of the chart, a role that leads others and reports to no one, sees and assigns everywhere.
  - Everybody may create tickets and projects, as any Plane member may. Editing the chart is never automatic.
- **Not in the chart.** A member with no person, or whose person has left or not started, may create tickets and projects, sees only their own work, and assigns nothing.

A role with named departments (`assign_scope` `named`) uses its own list from `teamos_role_assign_department` when it has one, else its level's.

The rules read positions in the chart and the order of the levels, never a name, so they hold for any company's chart. `test_rolemap.py` runs them on two companies of different shapes.

`Access` (`permissions.py`) holds one user's access to one workspace. A view checks a permission with `access.can("can_assign")`, or refuses with `access.require("can_assign")`: `403`, code `not_allowed`, and the reason `access.refusal("can_assign")` gives: "You may not assign work: your role, Handler, does not allow it." or "You may not assign work: you are not in this workspace's org chart."

`GET /api/teamos/workspaces/<slug>/me/` returns:

| Key                      | What it holds                                                                                                                                         |
| ------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| `plane_role`             | `admin`, `member` or `guest`                                                                                                                          |
| `person`                 | The user's person in the chart, with `role` and `department`, or `null`                                                                               |
| `permissions`            | `can_create_tickets`, `can_create_projects`, `can_assign`, `can_reassign`, `can_edit_chart`, `assign_scope`, `assign_departments`, `visibility_scope` |
| `sources`                | Where each permission comes from: `role`, `level`, `auto`, `admin` or `not_in_chart`                                                                  |
| `visible_departments`    | The departments whose work and people the user may see; `null` means all                                                                              |
| `assignable_departments` | The departments whose members the user may assign work to; `null` means any                                                                           |

## Structure

`structure.py` serves a company's levels, departments and roles, and what each level and role may do, rebuilt from the levels, departments and roles endpoints of test-plane's `org/orgchart.py`. Every member reads it; a change needs "Edit the org chart" (`can_edit_chart`, from the person's role or level, or being a workspace admin), and anyone else gets `403` with the reason from [Permissions](#permissions).

| Method and path under `…/structure/` | Body                                                                                                     | Does                                                                                                                                                            |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET ` (the address itself)          |                                                                                                          | Levels top first, departments and roles by name, the people in the chart today, `can_edit` and `edit_refusal` (why the user may not change it, or `null`)       |
| `POST levels/`                       | `name`, `position` (1 is the top; the bottom when left out), any settings                                | Adds a level                                                                                                                                                    |
| `PATCH levels/<id>/`                 | `name`, any settings                                                                                     | Renames it, or changes its settings                                                                                                                             |
| `DELETE levels/<id>/`                |                                                                                                          | Retires it, once no role is on it                                                                                                                               |
| `POST levels/order/`                 | `order`: every level's id, top first                                                                     | Puts the ladder in that order                                                                                                                                   |
| `POST levels/ladder/`                | `line`: `Director > Manager > Staff` (also `→`, `->`, commas or one per line)                            | Adds the levels that do not exist yet, at the bottom; when the line names every level, also puts the ladder in its order                                        |
| `POST departments/`                  | `name`                                                                                                   | Adds a department                                                                                                                                               |
| `PATCH departments/<id>/`            | `name`, `lead_role_id` (one of its own roles, or `null`)                                                 | Renames it, or chooses its lead role                                                                                                                            |
| `DELETE departments/<id>/`           |                                                                                                          | Retires it, once no role belongs to it                                                                                                                          |
| `POST departments/<id>/merge/`       | `into_department_id`                                                                                     | Moves its roles, and the people in them, into the other department, and retires it; `merged_into` remembers where it went                                       |
| `POST departments/<id>/split/`       | `name`, `role_ids` (some of its roles), `lead_role_id` (one of them, or `null`)                          | Moves those roles into a new department                                                                                                                         |
| `POST roles/`                        | `name`, `department_id`, `level_id`, `reports_to_role_id`, `acting_person_id`, `make_lead`, any settings | Adds a role. A department's first role becomes its lead role                                                                                                    |
| `PATCH roles/<id>/`                  | any of those                                                                                             | Changes it. A lead role that moves to another department leads its old one no more                                                                              |
| `DELETE roles/<id>/`                 |                                                                                                          | Retires it, once nobody holds it, nobody is due to start in it and no role reports to it. A person whose own reporting line named it follows the role map again |

The settings of a level or a role are `can_create_tickets`, `can_create_projects`, `can_assign`, `can_reassign`, `can_edit_chart` (`true`, `false`, or `null` for not set here), `assign_scope` (`own`, `named`, `any`), `visibility_scope` (`self`, `own`, `below`, `all`) and `assign_departments` (the departments, besides its own, a holder may assign to with `named`; `null` or `[]` clears it). A role's `null` takes its level's value; a level's `null` leaves it to the role map ([Permissions](#permissions)). In the answer, each level and role has its own `settings`, and each role also has `permissions` and `sources`: what a holder may do and where each value comes from (`role`, `level`, `auto`).

- **Checked first.** Before anything is saved, the role map checks the change (the `check_*` methods of `RoleMap` in `rolemap.py`, ported from test-plane's `org/rolemap.py`): a role reports to a role on a higher level, never to itself or to a role below it; a role that moves to another level stays above the roles that report to it; a new order of the ladder keeps every role below the role it reports to; a level, department or role is retired only when nothing uses it. A broken rule is refused with `409`, code `breaks_the_chart`, and the reason, for example `1 role is still on this level ("Claims Handler"): move them to another level first.` A name already used (levels in the workspace, departments in the workspace, roles in their department, case ignored) is `409`, code `conflict`; an input that is not valid is `400` with `fields`.
- **Nothing is deleted.** Retiring sets `retired_at`, so earlier records still name it, and the name is free for a new one (the unique rules count only rows that are not retired).
- **One transaction, one audit row.** Each change is saved with its audit row (area `chart`, actions such as `level_added`, `levels_reordered`, `department_merged`, `role_changed`, `role_retired`) in one transaction, so a refused change leaves nothing behind, and the answer is `{"structure": …}`, the whole structure as it now is (with `id` for what was added, `added` for a typed ladder, `moved` for a merge or a split), so the page redraws from it.
- **Not here yet.** What a company calls a level (test-plane's `level_term` setting, "Band" for example) comes with the settings; test-plane's "Rename all" of numbered steps comes with it. The reactions to a merge (test-plane moved the merged department's task routing) come with tasks.

## People

`people.py` serves who is in the company's org chart, in which role, and who their manager is, rebuilt from the people endpoints of test-plane's `org/orgchart.py` and `preview_person` of its `org/rolemap.py`. Every member reads the people in the chart today and their profiles; who is due to start (or has left) only whoever may edit the chart, and the person themself. Adding and changing people needs "Edit the org chart".

| Method and path under `…/people/` | Body                                                                                                                                                                                           | Does                                                                                                                                                                                                                                                                                                     |
| --------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET ` (the address itself)       |                                                                                                                                                                                                | The people, by name, each with their role, department, level, reporting role, manager, start date, status (`active`, `upcoming`, `left`) and picture; `can_edit` and `edit_refusal`; for an editor also `roles` (for the form) and `can_be_added`: the members of the workspace who are not in the chart |
| `GET <id>/`                       |                                                                                                                                                                                                | A profile: the person, `department_path`, `reports` (who reports to them) and `team` (the others in their department)                                                                                                                                                                                    |
| `POST `                           | `user_id` (a member not in the chart), `full_name` (their name in Plane when left out), `role_id`, `reports_to_role_id` (only to differ from the role map), `start_date` (today when left out) | Adds them, with their Plane login linked at once                                                                                                                                                                                                                                                         |
| `PATCH <id>/`                     | any of `full_name`, `start_date`, `role_id`, `reports_to_role_id`, `effective_date`, `end_date`                                                                                                | Changes them. A new role or reporting role is a move: on `effective_date` (today when left out) or earlier it applies now, on a later day it is kept as a planned move. A new role alone follows the role map. `end_date` is the first day they are no longer in the chart; `null` brings them back      |
| `DELETE <id>/planned-move/`       |                                                                                                                                                                                                | Cancels their planned move                                                                                                                                                                                                                                                                               |

- **The review step.** The same `POST` or `PATCH` with `?review=1` checks everything the save would check and answers `{"review": …}`: the role, level, department (with its path), the role they report to, their manager, and notes such as `The role "Claims Manager" is vacant, so they report to Dana Director (Operations Director) until it is filled.`; for an add `starts_on` (when it is after today), for a change `moving`. Nothing is saved.
- **The manager** is whoever holds the role they report to: their own reporting role when they have one, else the role map's. When that role is vacant, its acting holder, else whoever answers for the role above it (`RoleMap.resolve_holder`). A reporting role that says what the role map says is stored as none, so the person keeps following the role map.
- **Checked first.** A person's own reporting role must be on a higher level than their role (`RoleMap.check_person_reports_to`), refused with `409`, code `breaks_the_chart`, and the reason. Someone who is not a member of the workspace is refused with `400` ("That account is not a member of this workspace: invite them in Plane's workspace settings (Members) first, and add them once they have joined."); a member already in the chart with `409`, code `conflict`.
- **The picture** is the profile picture of the person's Plane login (`User.avatar_url`): there is no picture of our own to upload or keep. Without one, the pages show their initials, as Plane does.
- **Emails.** A person's email (their Plane login's) is shown to whoever may edit the chart, and to the person themself; Plane shows members' emails only to workspace admins.
- **One transaction.** A save writes the person, a row of their history (`teamos_person_history`: `join` when added, `move` when moved, `leave` when given an end date, `return` when it is cleared after they had left, with the role and department names as they were) and an audit row (area `chart`, `person_added` or `person_changed`, for example `Added Olly Outsider as "Claims Handler" in "Claims", manager Max Manager`). Someone who now holds a role stops being its acting holder, and so does someone who leaves today or earlier.
- **Planned moves.** A move dated after today is a `move` row with no `applied_at`: the person keeps their role until that day. A new planned move cancels the earlier one (`cancelled_at`); `DELETE …/planned-move/` cancels it (`move_cancelled`). The scheduled job "apply planned moves" makes each one on its day, oldest first, as the System user (`move_applied`, `Planned role change of Hugo took effect: "HR Officer" in "People"`); one whose role has been retired since, or whose person has left by then, is cancelled instead, with the reason. An end date cancels the planned moves on or after it.
- **End dates and returns.** A person is in the chart from `start_date` until the day before `end_date`. After that the list shows them, as "Left", only to editors. A new end date withdraws one still to come (its `leave` row is cancelled), and clearing one still to come only withdraws it. Clearing it after they have left brings them back in their role (`return`); if that role has been retired since, the change is refused until they are given another one (`Hugo's role has been retired since they left: give them a role to bring them back.`). An end date before the start date is refused.
- **The history** of a person, newest first (date, change: "Joined", "Role change", "Leaves", "Returned"; `done`, `planned` (a move not made yet, or a leaving date to come) or `cancelled`; role, department, and who changed it, or "System"), and their planned move, are in the profile for the person themself, for whoever is above them in the chart, and for whoever may edit it; for anyone else they are `null`. The list gives an editor `planned_moves`.
- **The review** of a change also answers `effective_date`, `applies_now` and `end_date`. For someone whose role has been retired since they left, it has no place (`role` and the others are `null`) and says so in its notes.
- **Not here yet.** Adding someone whose invitation is still pending, linking a login when they join, and a login that leaves the workspace come with logins. test-plane's "Your manager is now …" notification, which keeps each person's manager in `teamos_manager_snapshot`, comes with notifications.

## Audit trail

Every change made through TeamOS writes one `teamos_audit` row (`audit.py`): who made it, the area (`chart`, `tickets`, `settings`, `workspace`, `project`), the action, the kind and id of the thing changed, a one-line summary, and the values before and after.

- **Writing a row.** A view calls `access.record(area, action, entity_type, entity_id, summary, before=…, after=…)`, inside the change's own `transaction.atomic()`, so the row is saved only if the change is. `audit.snapshot(obj, "name", "rank")` gives the values of a row, a foreign key as its id. TeamOS itself (its jobs and reactions, later) calls `audit.record(workspace, None, …)`, and the trail names it "System", the [system user](#the-system-user)'s name.
- **The actor's name is kept** (`actor_name`), as Plane shows it (display name, else first and last name), so the row still reads right after the login is gone.
- **Values are stored as JSON can hold them:** ids, dates and decimals become text. A summary is cut at 1000 characters.
- **The time is the clock at each save** (`created_at`), so several rows from one request keep their order.

`GET /api/teamos/workspaces/<slug>/audit/` returns `{"entries": [...], "next_before": …}`, newest first. Each entry has `id`, `at`, `actor` (`id`, `name`), `area`, `action`, `entity_type`, `entity_id`, `summary`, `before` and `after`. Its query:

| Parameter    | What it does                                                                                                               |
| ------------ | -------------------------------------------------------------------------------------------------------------------------- |
| `area`       | Only this area                                                                                                             |
| `entity`     | Only rows about this id                                                                                                    |
| `from`, `to` | Dates (`YYYY-MM-DD`), in the workspace's time zone, both included                                                          |
| `q`          | Words that must each be in the summary or the actor's name, in any case                                                    |
| `before`     | The `next_before` of the page above: the next page. `next_before` is a UTC time ending in `Z`, and `null` on the last page |
| `limit`      | Rows per page, 1 to 300; 100 when not given                                                                                |

A bad value is refused with `400` and says which and why, such as "from must be a date (YYYY-MM-DD)." with `fields`. test-plane's audit page also showed Plane's own work item history from its `TSK` project; that comes with the activity hook, for the Tasks project each company picks.

## Reacting to work item changes

TeamOS reacts to a change of a work item whoever made it and wherever: our pages, Plane's own screens, Plane's API (`hooks.py`). This replaces test-plane's polling of Plane's activity table every 15 seconds (`org/rules.py`, `custom_activity_watermark`, `custom_processed_activity`): no watermark, no table of handled rows, and nothing read twice.

- **Where it starts.** Plane writes a work item's history (`IssueActivity` rows) in its Celery task `issue_activity`. At its end, after Plane's own notifications are queued, a marked line calls `hooks.activity_saved()` with the rows Plane just saved. Django signals would miss them: Plane saves them with `bulk_create`, which sends none. Plane saves the "created the work item" row on its own, so for a new work item the hook also names the work item, and that row is read too.
- **It never gets in Plane's way.** `activity_saved()` queues our task once the rows are committed, and never raises: if anything goes wrong, even a broker that is down, it is logged and Plane's task carries on as if TeamOS were not there.
- **Our task.** `plane.teamos.tasks.on_activity` reads the rows, oldest first, and hands them, with their workspace, to every reaction registered with `@on_activity("name")`. Each feature brings its own reactions; none is registered yet. test-plane's (a finished task starts the next one, the start date follows "In progress", one owner, the team follows the owner, and the inbox messages) come with the task rules.
- **Each reaction runs in its own transaction.** One that fails rolls back only its own changes and is queued again, alone, after 1, 5, 15 and 40 minutes (`hooks.RETRY_DELAYS`), about an hour in all, as test-plane retried. After that it is logged as given up.
- **A reaction leaves alone the changes TeamOS made itself.** `hooks.load()` drops the rows whose actor is the [system user](#the-system-user), so TeamOS never answers its own changes. When every row is one of those, no reaction runs.

## The system user

TeamOS makes its own changes, in its jobs and its reactions, as one Plane user named "System" (`system.py`), so Plane's activity log shows "System" as their author, not a person and not nobody. It replaces test-plane's `org/bootstrap_system.py` and `org/setup-system.sh`, which made a bot per workspace with an API token for `org-api`; our code runs inside Plane and needs no token.

- **Made after every `migrate`.** `apps.py` runs `system.ensure_system_user()` on `post_migrate`, as it writes the beat schedule, so a new installation has the user before its first workspace: username `teamos_system`, address `system@teamos.invalid`, bot type `TEAMOS_SYSTEM`. It is not made by a migration, because a migration of ours touches only `teamos_*` tables ([ADR 0004](adr/0004-own-tables-in-plane-database.md)), and the user is a row of Plane's.
- **A Plane bot.** It has `is_bot` set, as Plane's own bots do. Plane's members API still lists it, so the web app can show its name on what it did, but the web app's member store (`workspace-member.store.ts`) leaves bots out of every member list and picker, Plane's member counts leave them out, and God mode refuses them. Plane's web app names a bot by its first name and "Bot": a link it added shows "by System Bot", and a comment "SystemBot", without the space.
- **Nobody can sign in as it.** Its password is unusable, and its address is in `.invalid`, which receives no mail, so no sign-in code can reach it.
- **Its notifications are off.** Plane's own signal makes no preference row for a bot, so `system_user()` makes one with everything off. Plane's notification task reads the row of every project member subscribed to a work item, and fails for all of them when one has none.
- **Found, and repaired, by `system_user()`.** It returns the user and puts back what someone changed: a deleted user is made again, and `is_bot`, `is_active`, the bot type, the unusable password and the notification row are set back. `system_user(workspace)` also makes it an active member of the workspace (Plane's member role), which a job or reaction asks for before it changes anything there. It joins no project: our code writes through Plane's models, not Plane's API, so it needs no project role.

## End-to-end scenarios

`manage.py teamos_scenario setup` (`management/commands/teamos_scenario.py`, with the work in `scenarios.py`) makes what one end-to-end scenario needs, from a JSON document on standard input: a workspace, made as God mode makes one; its people, as Plane users nobody can sign in to with a password, already onboarded, each a member with a Plane role and in the org chart when they have a role there; the org chart (levels, departments, roles, their settings and named departments); for a person marked as one, an instance admin, with the instance's setup done if it was not and Plane's cached `GET /api/instances/` cleared, as God mode's first setup does (otherwise the web app shows "Set up your instance" for up to two hours). It answers, on standard output, a fresh session key for each person (and a God mode one for an instance admin), which the scenario runner puts in the browser ([teamos/e2e/README.md](../e2e/README.md)). All or nothing: a refusal leaves no row.

It refuses, with the reason, unless the api container has `TEAMOS_E2E=1` (only the installation of the end-to-end tests has it: `teamos/e2e/stack.sh`), unless the slug starts with `e2e-` and every address ends with `@e2e.teamos.invalid`, when the slug or an address is taken, when no person is the workspace admin, and when the company names a level, a department or a role it does not define.

## Background jobs

TeamOS runs its scheduled jobs in Plane's own Celery worker (`jobs.py`, `tasks.py`). They replace test-plane's scheduler thread inside `org-api` (`org/rules.py`), so there is no thread and no container of our own.

- **The task.** `plane.teamos.tasks.run_jobs` runs every job for every workspace. Plane's Celery app finds `tasks.py` by itself (`autodiscover_tasks()` looks in each installed app), so `plane/celery.py` stays as Plane ships it. Work tasks, the company's, are `models/tasks.py`; the two are not related.
- **The schedule.** Beat queues `run_jobs` every 5 minutes, as test-plane's slow pass ran. The schedule is a `django_celery_beat` row named "teamos: run the scheduled jobs", which Plane's `beat-worker` already reads (its `DatabaseScheduler`). `jobs.ensure_schedules()` writes our rows after every `migrate` (`apps.py`, `post_migrate`), and the migrator runs `migrate` on each deploy. It adds or updates each entry of `jobs.SCHEDULES`, removes a row of ours (named "teamos: …") that the code no longer has, keeps an operator's enabled or disabled, and leaves Plane's own rows alone.
- **A job** is a function of one workspace and its today (in the workspace's time zone), registered with `@job("name")`. Each feature brings its own jobs, in its own module, which `tasks.py` imports so that Plane's worker has them. Today there is one: "apply planned moves" ([People](#people)). test-plane's due, escalate, archive, recurring and manager-change jobs come with the task rules, and its pruning with the retention jobs.
- **A pass** (`jobs.run_for`) runs each job in its own transaction. A job that fails rolls back only its own changes, is logged, and shows as "failed: <the reason>" in the pass's result, with the reason the API would give ([Errors](#errors)). The other jobs still run, and the next pass tries again.
- **One pass per workspace at a time.** A pass holds a Postgres advisory lock (`JOB_LOCK`, with the workspace id) while it runs. A second pass, from another worker or a later "Run the rules now", gets `None` and does nothing.

## Errors

Every error from `/api/teamos/` has one shape, so a page shows the real reason as it is (CONTRIBUTING.md, rule 6). `TeamosView.handle_exception` builds it with `errors.py`:

```json
{ "error": "A level with this name already exists.", "code": "conflict", "rule": "teamos_level_name_unique" }
```

- `error`: the reason, in words the person can act on. Always there.
- `code`: what kind of error, for code that reacts to it. Always there.
- `fields`: for an input error, `{field: reason}` for each field.
- `rule`: for a refusal by a database rule, the constraint's name.

| What went wrong                                        | Status                        | `code`                   | `error`                                                                                                                                                                  |
| ------------------------------------------------------ | ----------------------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| A view raised `TeamosError(message, code=…, status=…)` | as given, else `400`          | as given, else `invalid` | the message; any other keyword is added to the body                                                                                                                      |
| Not signed in                                          | `401`, as Plane's own handler | `not_authenticated`      | "Sign in to Plane first."                                                                                                                                                |
| Not an active member of the workspace                  | `403`                         | `not_a_member`           | "You are not a member of this workspace."                                                                                                                                |
| `access.require()` refused                             | `403`                         | `not_allowed`            | "You may not assign work: your role, Handler, does not allow it."                                                                                                        |
| A DRF or Django validation error                       | `400`                         | `invalid`                | "name: This field is required.", with `fields`                                                                                                                           |
| A unique rule                                          | `409`                         | `conflict`               | the rule's reason, with `rule`                                                                                                                                           |
| A check rule                                           | `400`                         | `invalid`                | the rule's reason, with `rule`                                                                                                                                           |
| A required column left empty                           | `400`                         | `invalid`                | "<column> is required."                                                                                                                                                  |
| A reference to a row that does not exist               | `400`                         | `invalid`                | "It refers to a department that does not exist."                                                                                                                         |
| A delete that `RESTRICT` or `PROTECT` stops            | `409`                         | `in_use`                 | "It cannot be deleted while 2 task type fields still use it."                                                                                                            |
| `Model.DoesNotExist`                                   | `404`                         | `not_found`              | "This role does not exist, or it has been deleted."                                                                                                                      |
| Any other DRF error                                    | its own                       | DRF's code               | DRF's message; "Not found." and the generic permission message get plain words                                                                                           |
| Anything else                                          | `500`                         | `server_error`           | "TeamOS could not finish this because of an unexpected error (KeyError). It has been logged." The exception goes to Plane's `plane.exception` log; its text is not shown |

**Each rule's reason is written next to the rule**, as its `violation_error_message` in the models, so Django's own model validation shows the same words. `one_of()` writes it for a choice ("assign*scope must be one of: own, named, any."). Postgres's own check on a positive number column (`<table>*<column>\_check`) reads "Turnaround days cannot be negative.". `test_errors.py` fails when a new rule has no reason of its own.

## Tests

Our tests are in `apps/api/plane/teamos/tests/` and run with Plane's, in the same pytest run (`docker-compose-test.yml`). `conftest.py` there imports Plane's fixtures (`session_client`, `api_client`, `create_user`, and `workspace`, whose owner is its admin), so our tests sign in and set up the way Plane's do, and adds `project` and `issue` (a project and a work item in that workspace) and `company`: Harbour (`harbour.py`), a head of claims over a handler, an HR officer who may edit the chart, and a member outside it, for the endpoint tests. Each test runs in a transaction that is rolled back at its end, so it leaves nothing behind; the second database session in `test_jobs.py` only takes a lock. CI's API tests job runs one `pytest` for Plane's tests and ours: `pytest.ini` names no test folder, so pytest finds `plane/teamos/tests` by itself. `test_models.py` checks, in the database, each rule the tables carry over from test-plane: unique names, checks, `RESTRICT`, the join tables, and that Plane's soft delete leaves a task in place. `test_any_company.py` checks fields, flows, schedules and escalation with a company unlike test-plane's, an IT support desk. `test_rolemap.py` checks the role map without a database, `test_permissions.py` checks `Access` and the `me` endpoint, `test_structure.py` checks each check of a change to the chart on plain data, and each structure endpoint: who may read and change it, the refusals and their reasons, the audit rows, and that a refused merge changes nothing, `test_people.py` checks the review of where a person lands on plain data, and each people endpoint: the list and the profile for a reader and an editor, the picture, adding and moving with the review first, planned moves and the job that makes them, end dates, withdrawn leaving dates and returns, who sees a history, and each refusal, `test_errors.py` checks the error shape, each kind of error and that every rule has its reason, `test_audit.py` checks writing the trail and reading it, `test_jobs.py` checks the beat row, that Plane's worker knows the task, and a pass: each job in its own transaction, and one pass per workspace at a time. `test_hooks.py` calls Plane's own `issue_activity` and checks what our task is queued with, that a failure of ours never reaches Plane, and the reactions and their retries. `test_system.py` checks the system user: that `migrate` makes it, that `system_user()` makes it again or repairs it, its membership, that Plane's members API marks it as a bot, and that the hook skips its changes. `test_scenarios.py` checks the setup of an end-to-end scenario: what it makes, that its session keys sign in to the web app and God mode, and each refusal. To run only ours:

```bash
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/teamos
```

To run Plane's and ours together, as CI does:

```bash
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest
```
