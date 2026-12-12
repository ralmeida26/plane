# The TeamOS backend

TeamOS's backend is a Django app inside Plane's own backend: `apps/api/plane/teamos/`. It runs in Plane's `api`, `worker`, `beat-worker` and `migrator` containers, from the same backend image, so it adds no service of its own.

## How it joins Plane

Two marked lines in Plane's files:

| Plane file | Line |
| --- | --- |
| `apps/api/plane/settings/common.py` | `"plane.teamos"` in `INSTALLED_APPS` |
| `apps/api/plane/urls.py` | `path("api/teamos/", include("plane.teamos.urls"))`, first in `urlpatterns` so none of Plane's `api/` routes can take our URLs |

The app's label is `teamos`, so a model `Foo` gets the table `teamos_foo` beside Plane's tables. Our migrations live in `apps/api/plane/teamos/migrations/`, are made with Plane's `makemigrations` (which also updates `apps/api/migrations_lockfile.txt`), and touch only `teamos_*` tables. Plane's `makemigrations` rewrites the lockfile whole, so it cannot carry a `TEAMOS:` marker; it is listed in `teamos/ci/unmarked-files.txt`.

## Tables

The models are in `apps/api/plane/teamos/models/`, one file per area. Migration `0001_initial` is the starting schema: test-plane's `custom_*` tables (`plane-app/org/schema.sql`), rebuilt as Django models.

What changed from test-plane's tables:

- Each `custom_x` table is now `teamos_x`.
- An id that points at a row of Plane's (a workspace, project, work item, label, state or user) or of ours is a foreign key, so the database checks it.
- A list of ids in a `uuid[]` column is now a join table, as the table below shows.
- `created_at` and `updated_at` are set by Django on every save (test-plane set `updated_at` by hand, and missed it in places).
- Every row has a random `id`, except `teamos_task`, whose key is the Plane work item. A table that had a two-column key (`custom_setting`, `custom_notification_pref`, `custom_manager_snapshot`) has an `id` and a unique constraint on those columns.
- `custom_audit.at` is now `created_at`.
- Each check and partial unique index of `schema.sql` is a named constraint (`teamos_<table>_..._check`, `..._unique`). A refused write names it in its error.

| Area (file) | Tables |
| --- | --- |
| Role map (`org.py`) | `teamos_level`, `teamos_level_assign_department`, `teamos_department`, `teamos_role`, `teamos_role_assign_department`, `teamos_person`, `teamos_person_history`, `teamos_manager_snapshot` |
| Tasks (`tasks.py`) | `teamos_task_type`, `teamos_intake_template`, `teamos_intake_template_first_type`, `teamos_task` |
| Work item templates (`templates.py`) | `teamos_work_item_template`, `teamos_work_item_template_label`, `teamos_work_item_template_assignee`, `teamos_work_item_template_assignee_role` |
| Audit, settings, notifications (`activity.py`) | `teamos_audit`, `teamos_setting`, `teamos_saved_filter`, `teamos_notification`, `teamos_notification_pref` |

The join tables that replace id lists:

| Was | Now |
| --- | --- |
| `custom_level.assign_departments`, `custom_role.assign_departments` | `teamos_level_assign_department`, `teamos_role_assign_department` |
| `custom_intake_template.first_type_ids` | `teamos_intake_template_first_type`, with a `position` for the order |
| `custom_work_item_template.label_ids`, `assignee_ids`, `assignee_role_ids` | `teamos_work_item_template_label`, `teamos_work_item_template_assignee`, `teamos_work_item_template_assignee_role` |

Not carried over:

- `custom_setup_invitation`: Plane's own invitations take its place (phase 4).
- `custom_org_chart`: test-plane no longer reads it.
- `custom_processed_activity` and `custom_activity_watermark`: they come back with the hook in Plane's activity task, in a later migration.

### Plane's models

Our code reaches Plane's models only through `apps/api/plane/teamos/plane.py`, so a Plane release that renames or moves one breaks that file and its tests, not every file of ours. Users are referred to with `settings.AUTH_USER_MODEL`, as Plane does.

A link from one of our tables to one of Plane's has `related_name="+"`:

- Plane's models get no new attribute.
- Plane's soft delete (setting `deleted_at`, then `soft_delete_related_objects` in `plane/bgtasks/deletion_task.py`) does not reach our rows.
- Only when Plane deletes a row for good does its `on_delete` act on ours, as test-plane's foreign keys did: a task goes with its work item (`CASCADE`), and a notification keeps its row with the work item emptied (`SET_NULL`).

## The API

Everything is under `/api/teamos/`. Plane's proxy already sends `/api/*` to the `api` container, so nothing changes in the proxy. Our views extend Plane's `BaseAPIView`: a request needs Plane's own session, the one the web app signs in with, and a request without one gets `401`.

| Method and path | Who | Returns |
| --- | --- | --- |
| `GET /api/teamos/` | any signed-in user | `{"name": "TeamOS"}`: shows that TeamOS is installed |

## Tests

Our tests are in `apps/api/plane/teamos/tests/` and run with Plane's, in the same pytest run (`docker-compose-test.yml`). `conftest.py` there imports Plane's fixtures (`session_client`, `api_client`, `create_user`), so our tests sign in the way Plane's do. `test_models.py` checks, in the database, each rule the tables carry over from test-plane: unique names, checks, `RESTRICT`, the join tables, and that Plane's soft delete leaves a task in place. To run only ours:

```bash
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/teamos
```
