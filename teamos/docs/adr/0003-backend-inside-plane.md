# 0003. Build the backend as a Django app inside Plane's

- Status: Accepted
- Date: 2026-12-12

## Context

TeamOS needs a backend: its own endpoints, sign-in and permissions, a way to react when a work item changes, background jobs, and mail. As a separate service, it needs its own HTTP server and its own SQL. It has to read Plane's activity table on a timer to see what changed, and re-implement how Plane decrypts its mail password so it can send mail.

Plane's backend is a Django project. It already has sign-in, permissions, a Celery worker and scheduler, mail, and an OpenAPI generator (drf-spectacular, turned on with `ENABLE_DRF_SPECTACULAR=1`).

## Options

- A separate service beside Plane (for example FastAPI), reaching Plane through its API or its database.
- A Django app inside Plane's backend.

## Decision

A Django app, `plane.teamos`, in `apps/api/plane/teamos/`.

- It sits inside `plane/` because Plane's backend image copies only `plane/`, `templates/` and `bin/`, so `Dockerfile.api` stays as it is.
- One marked line adds it to `INSTALLED_APPS` in `plane/settings/common.py`, and one adds its URLs, `/api/teamos/`, to `plane/urls.py`.
- It uses Plane's own session and permission classes: no second sign-in and no API key.
- It reads Plane's data through Plane's models, all from one module, `plane/teamos/plane.py`. It writes Plane's data through Plane's own code (its serializers, and its activity task), so Plane's history and notifications still see the change.
- Background jobs are Celery tasks run by Plane's `worker` and `beat-worker`. Their schedules are rows in django_celery_beat's tables, which Plane's scheduler already reads, so `plane/celery.py` stays as it is.
- To react to a work item change, one marked line at the end of `issue_activity` in `plane/bgtasks/issue_activities_task.py` queues our task with the activity rows Plane has just saved. Django signals would miss them: Plane saves activity with `bulk_create`, which sends none.
- Mail goes through Plane's own mail code.

## Consequences

- No second service to run, secure or deploy, and no copy of Plane's sign-in or permissions.
- Our code runs in Plane's processes, on Plane's Python and Django versions. A slow query or crash of ours affects Plane's `api` and `worker`, so our tests run beside Plane's on every pull request.
- A model or field that Plane renames breaks our code. Keeping every use of Plane's models in one module limits that to one file, and the tests find it before a deploy.
- The API reference for `/api/teamos/` can be generated from Plane's own OpenAPI tooling.
