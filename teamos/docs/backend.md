# The TeamOS backend

TeamOS's backend is a Django app inside Plane's own backend: `apps/api/plane/teamos/`. It runs in Plane's `api`, `worker`, `beat-worker` and `migrator` containers, from the same backend image, so it adds no service of its own.

## How it joins Plane

Two marked lines in Plane's files:

| Plane file | Line |
| --- | --- |
| `apps/api/plane/settings/common.py` | `"plane.teamos"` in `INSTALLED_APPS` |
| `apps/api/plane/urls.py` | `path("api/teamos/", include("plane.teamos.urls"))`, first in `urlpatterns` so none of Plane's `api/` routes can take our URLs |

The app's label is `teamos`, so a model `Foo` gets the table `teamos_foo` beside Plane's tables. Our migrations live in `apps/api/plane/teamos/migrations/`, are made with Plane's `makemigrations` (which also updates `apps/api/migrations_lockfile.txt`), and touch only `teamos_*` tables.

## The API

Everything is under `/api/teamos/`. Plane's proxy already sends `/api/*` to the `api` container, so nothing changes in the proxy. Our views extend Plane's `BaseAPIView`: a request needs Plane's own session, the one the web app signs in with, and a request without one gets `401`.

| `GET`, `PATCH /api/teamos/workspaces/<slug>/settings/`                                                                | a member of the workspace reads; an admin of the workspace or a role that may edit the org chart changes                                                                    | The workspace's own settings, each with its value, default, label, help and limits, `can_edit` and `terms` (the word for a level); `PATCH` `{key: value}` answers the same with `changed` ([Settings](#settings))                                                                                                                                                         |
| `GET`, `POST /api/teamos/workspaces/<slug>/task-types/`                                                               | a member of the workspace reads; an admin of the workspace or a role that may edit the org chart adds                                                                       | The task types, each with its fields, what follows it and its schedules, `task_count`, `can_edit` and `options` (departments, fields, priorities, triggers, frequencies); `POST` adds one ([Task types and intake templates](#task-types-and-intake-templates))                                                                                                           |
| `PATCH`, `DELETE /api/teamos/workspaces/<slug>/task-types/<id>/`                                                      | an admin of the workspace or a role that may edit the org chart                                                                                                             | Changes a task type (only the keys sent), or retires it                                                                                                                                                                                                                                                                                                                   |
| `GET`, `POST /api/teamos/workspaces/<slug>/intake-templates/`                                                         | a member of the workspace reads; an admin of the workspace or a role that may edit the org chart adds                                                                       | The intake templates, each with its fields and the task types it starts, `can_edit` and `options` (fields, task types); `POST` adds one                                                                                                                                                                                                                                   |
| `PATCH`, `DELETE /api/teamos/workspaces/<slug>/intake-templates/<id>/`                                                | an admin of the workspace or a role that may edit the org chart                                                                                                             | Changes an intake template, or retires it                                                                                                                                                                                                                                                                                                                                 |
| `POST /api/teamos/workspaces/<slug>/rules/run/`                                                                       | an admin of the workspace, or a role that may edit the org chart                                                                                                            | Runs the task rules' jobs now ([The task rules](#the-task-rules)); `{ran, summary, failed}`                                                                                                                                                                                                                                                                               |
| `GET`, `POST /api/teamos/workspaces/<slug>/dashboards/`                                                               | a member of the workspace                                                                                                                                                   | The dashboards they see, their own and those shared with the workspace, with the templates and what the editors offer; `POST {name, description, sharing}` makes one of their own, empty, from a template (`template`) or as a copy of one they see (`copy_of`) ([Dashboards](#dashboards))                                                                               |
| `GET /api/teamos/workspaces/<slug>/tasks/?view=`                                                 | a member of the workspace; only the tasks their role sees                                                                                                    | A list: `view` (`mine`, `team`, `created`, `waiting`, `all`), filtered by `department`, `type`, `status`, `owner`, `q`, `overdue`, `due_from`, `due_to`, `parents`, `parent`, `archived`; each task with `overdue`, `can_edit`, `can_take` and its record; `team` adds the `department`, its `members` and `can_run_queue`                                                |
| `POST /api/teamos/workspaces/<slug>/tasks/bulk-reassign/`                                        | a member of the workspace; only the tickets of the queues their role runs move                                                                               | `{from_user_id, to_user_id, task_ids, handover_note, confirm, dry_run}`: every open ticket of one person, or those chosen, to a new owner or (`to_user_id: null`) back to their department queues; `tasks`, `skipped` with the reason, `moved`, `from_name`, `to_name`                                                                                                    |
| Method and path | Who | Returns |
| --- | --- | --- |
| `GET /api/teamos/` | any signed-in user | `{"name": "TeamOS"}`: shows that TeamOS is installed |

## Tests

Our tests are in `apps/api/plane/teamos/tests/` and run with Plane's, in the same pytest run (`docker-compose-test.yml`). `conftest.py` there imports Plane's fixtures (`session_client`, `api_client`, `create_user`), so our tests sign in the way Plane's do. To run only ours:

```bash
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/teamos
```

To run Plane's and ours together, as CI does:

```bash
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest
```
