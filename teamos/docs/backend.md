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

| Method and path | Who | Returns |
| --- | --- | --- |
| `GET /api/teamos/` | any signed-in user | `{"name": "TeamOS"}`: shows that TeamOS is installed |

## Tests

Our tests are in `apps/api/plane/teamos/tests/` and run with Plane's, in the same pytest run (`docker-compose-test.yml`). `conftest.py` there imports Plane's fixtures (`session_client`, `api_client`, `create_user`), so our tests sign in the way Plane's do. To run only ours:

```bash
docker compose -f docker-compose-test.yml run --rm --build api-tests pytest plane/teamos
```
