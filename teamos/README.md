# TeamOS

TeamOS is a set of company apps (the org chart, tasks and tickets, work item templates, the task rules, notifications, the dashboard and surveyor jobs), built into this copy of Plane Community Edition by Axxion. People use one app: the TeamOS pages sit in Plane's own sidebar and use Plane's own sign-in.

TeamOS is shared with other companies ([ADR 0006](docs/adr/0006-shared-with-other-companies.md)). Each company runs its own installation, with one workspace, and sets up its own role map, task types, templates and projects there. Nothing in the code belongs to one company, and a feature only some companies need, such as surveyor jobs, is a module each company turns on.

This repository is Plane's code with our changes on top. Everything that is ours is either in a `teamos` folder or is a small change to one of Plane's files, marked `TEAMOS:`.

Each feature is rebuilt from the apps Axxion runs today (the test-plane repository). Those stay the reference for how a feature behaves until TeamOS replaces them; their fixed projects (`TSK`, `SRV`) become one company's setup, not code.

## Where TeamOS code lives

- `apps/api/plane/teamos/`: the Django app, with its models, its migrations, the API under `/api/teamos/` and its Celery tasks. It sits inside `plane/` because Plane's backend image copies only that folder.
- `apps/web/teamos/`: the TeamOS pages in Plane's web app, listed in `apps/web/app/routes/extended.ts`.
- `apps/admin/teamos/`: the TeamOS settings in God mode.
- `teamos/` (this folder): the docs ([docs/api.md](docs/api.md) says how another system creates work items), decision records, deploy files ([deploy/README.md](deploy/README.md) says how to run TeamOS), the end-to-end scenarios ([e2e/README.md](e2e/README.md)) the scripts our CI runs (`teamos/ci/`), and tools for people (`teamos/tools/survey.sh`, survey jobs from a terminal).
- `.github/workflows/teamos-*.yml`: our CI. GitHub reads workflows only from `.github/workflows/`.

The company data goes in tables of our own, named `teamos_*`, in Plane's database. Plane's tables are never changed.

## Branches

- `upstream`: Plane's releases exactly as Plane publishes them (tags from makeplane/plane). Nobody commits to it.
- `main`: Plane plus TeamOS. Changes arrive through pull requests.

## Plane's own guides still apply

Plane's `README.md`, `CONTRIBUTING.md` and `AGENTS.md`, at the top of the repository, say how to run, build and test Plane. TeamOS code follows them too: oxfmt and OxLint for TypeScript, ruff and uv for Python, and tests for every feature. Where TeamOS works differently, [CONTRIBUTING.md](CONTRIBUTING.md) in this folder says so.

## Upgrading Plane

1. When ([ADR 0005](docs/adr/0005-merge-plane-releases-before-go-live.md)): `main` stays on Plane v1.5.0 while TeamOS is built (phases 0 to 5). In phase 6, before anyone uses TeamOS, merge every release published since, one at a time and in order (v1.5.1 before v1.5.2). After go-live, merge each new release within about two weeks of its release, and security fixes as soon as Plane publishes them.
2. Move `upstream` to the release tag: `git branch -f upstream vX.Y.Z`, then `git push origin upstream`. `upstream` holds only Plane's releases as published: never commit to it.
3. Open a pull request that merges `upstream` into `main`. If GitHub reports conflicts, don't fix them on `upstream`: make a branch `teamos/merge-plane-vX.Y.Z` from `main`, run `git merge origin/upstream` there, fix the conflicts, and open the pull request from that branch instead. Conflicts can only be in lines marked `TEAMOS:`. Read Plane's release notes, and drop any TeamOS feature Plane now does itself.
4. Merge with a merge commit, never a squash or a rebase, so the repository keeps Plane's history as Plane published it.
5. Back up the database before deploying. Going back means restoring that backup with the old images, because Plane's migrations and ours may not run backwards.

## Licence

Plane is licensed under AGPL-3.0, and so is this copy with our changes. Everyone who uses a TeamOS installation, staff included, must be able to get its source code. Take any licensing question to whoever owns licensing at Axxion.
