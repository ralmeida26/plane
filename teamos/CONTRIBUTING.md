# Contributing to TeamOS

Read this before changing anything in this repository. It covers what Plane's own `CONTRIBUTING.md` does not: where TeamOS code goes, how to change one of Plane's files, and how to write commits.

## The rules

1. **Our code goes in our own folders**, listed in [README.md](README.md#where-teamos-code-lives).
2. **Change Plane's own files only where TeamOS needs it, and mark every change** with `TEAMOS:` (below).
3. **Never change Plane's tables or Plane's migration files.** TeamOS data goes in tables of our own, named `teamos_*`, made by migrations in `apps/api/plane/teamos/migrations/`. Extra data about a Plane item (a work item, a project, a member) goes in our own table that points at it.
4. **Never copy Plane's data.** Read it where it is, through Plane's models. Every use of Plane's models goes through one module, `apps/api/plane/teamos/plane.py`, so a model or field that Plane renames breaks one file.
5. **Write Plane's data through Plane's own code** (its serializers, and its activity task queued after the commit), so Plane's activity log and notifications still see the change.
6. **Show the real reason for a refusal** on screen, never a generic error.
7. **No secrets in the repository.** Keep them in env files that git ignores, and put only the variable's name in the example file.
8. **Tests and docs go in the same pull request** as the change they describe.

## Marking a change to a Plane file

Every line we add or change in a file outside our folders carries `TEAMOS:` in a comment, followed by the reason. A merge of Plane's next release can only conflict on those lines, so the marker tells the person merging what is ours and why.

One line: the marker at the end of it.

```python
INSTALLED_APPS = [
    # ... Plane's apps ...
    "plane.teamos",  # TEAMOS: the TeamOS Django app
]
```

Several lines: a block between `TEAMOS: begin (reason)` and `TEAMOS: end`.

```tsx
{/* TEAMOS: begin (the TeamOS pages in Plane's sidebar) */}
<TeamosSidebarItems />
{/* TEAMOS: end */}
```

A line of Plane's that we change: comment it out inside a block and put ours under it, so the next merge shows both.

```python
# TEAMOS: begin (TeamOS shows 50 items, not 20)
# PAGE_SIZE = 20
PAGE_SIZE = 50
# TEAMOS: end
```

Keep each change small. When a screen needs a lot of new behaviour, put it in a component or function in our folder and call it from one marked line, instead of growing Plane's file.

A file that cannot hold a comment (JSON, for example), or that a tool rewrites, cannot carry the marker: list it, with the reason, in `teamos/ci/unmarked-files.txt`.

CI checks all of this (`teamos/ci/check-markers.py`). It compares the whole repository with the Plane release `main` is built on, not just the pull request, so a marker lost in a merge is caught too. It also prints how many marked lines each Plane file has: keep that number small, because every one of them can conflict when a Plane release is merged.

## New files of ours

New `.py`, `.ts` and `.tsx` files in our folders start with this header, in the file's comment style:

```
Copyright (c) 2026-present Axxion and contributors
SPDX-License-Identifier: AGPL-3.0-only
```

Plane's own files keep Plane's header (`COPYRIGHT.txt`). Plane's copyright check runs only on pull requests to `preview`, so it does not check ours.

## Branches and pull requests

- Branch from `main`, and name the branch `teamos/<short-description>`: 2 to 5 words in kebab-case about the outcome, for example `teamos/add-org-chart-models`. Plane's own branches never start with `teamos/`.
- Open the pull request against `main`. Plane's own work goes to `preview`; ours never does.
- A branch holds a stretch of related work, such as one phase of the plan, as several commits. Add each commit to the branch in progress; don't start a branch per commit.
- Our pull requests are merged with **Rebase and merge**, so every commit lands on `main` as it is, never squashed. Keep each commit to one change that makes sense on its own, with a message in the format below.
- A pull request that merges a Plane release is merged with **Create a merge commit**, never squashed or rebased, so Plane's history stays as Plane published it (see [Upgrading Plane](README.md#upgrading-plane)).
- The repository allows only these two ways to merge; squash merging is turned off.

## Checks on every pull request

`.github/workflows/teamos-ci.yml` runs these on every pull request into `main`, and all of them must pass before it is merged.

- The commit message and secret checks look only at our own commits: Plane's, brought in from the `upstream` branch, are left out (`teamos/ci/our-commits.sh`). So `upstream` must exist before the first Plane release is merged.
- The other checks run on the pull request as it would be merged into `main`. They run Plane's own test stack, type checks and Dockerfiles, so a change of ours that breaks Plane fails here, and so does a Plane release that breaks ours.

| Check           | What fails it                                                                                                                   | Run it yourself                                                                                                                                                 |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Commit messages | A commit message that does not follow [Commit messages](#commit-messages)                                                       | `teamos/ci/check-commit-messages.sh main HEAD`, with `COMMITLINT_DIR` set up as the workflow's install step does it                                             |
| Secrets         | A secret (an API key, a token, a password, a private key) in the changes, found by gitleaks                                     | `teamos/ci/scan-secrets.sh main HEAD`, with gitleaks installed (`brew install gitleaks` on a Mac)                                                               |
| TEAMOS markers  | A line added to or removed from a Plane file without a `TEAMOS:` marker ([Marking a change](#marking-a-change-to-a-plane-file)) | `python3 teamos/ci/check-markers.py`                                                                                                                            |
| API tests       | A failing test in Plane's API suite or in ours (pytest, in Plane's `docker-compose-test.yml` stack)                             | `cp apps/api/.env.example apps/api/.env` once, then `docker compose -f docker-compose-test.yml up --build --abort-on-container-exit --exit-code-from api-tests` |
| Type checks     | A TypeScript error in `web` or `admin`, or in a package they use                                                                | `pnpm install`, then `pnpm turbo run check:types --filter=web --filter=admin`                                                                                   |
| Images          | The web, admin or backend image no longer builds from Plane's Dockerfiles                                                       | `docker build -f apps/web/Dockerfile.web .` (admin: `apps/admin/Dockerfile.admin`; backend: `docker build -f apps/api/Dockerfile.api apps/api`)                 |

gitleaks prints what it finds with the secret itself hidden. A secret that reached a commit is no longer secret, even after the commit is changed: replace it where it is used, then remove it from the branch.

## Commit messages

We use [Conventional Commits](https://www.conventionalcommits.org/): `type(scope): subject`.

- **Subject:** an imperative verb in lower case, no full stop at the end, at most 72 characters, one change per commit.
- **Body** (optional): what changed and why, wrapped at 72 characters, after a blank line.
- **Types:** `feat`, `fix`, `docs`, `test`, `build`, `ci`, `chore`, `refactor`, `perf`, `revert`.
- **Scopes:** `api`, `web`, `admin`, `deploy`, `e2e`, `adr`, `db`, `tools`, or a feature area: `org`, `gov`, `templates`, `tasks`, `rules`, `notify`, `settings`, `dashboard`, `surveyor`, `kpi`. Leave the scope out for a change across several areas.

Examples:

```
feat(api): add the teamos Django app with its own URLs
feat(org): add and edit people with a review step, profile and image
fix(rules): keep the scheduler's place across restarts
docs(adr): record the decisions made so far
```

These rules apply to our commits only. Plane's history, merged from `upstream`, keeps Plane's own messages. CI checks them with commitlint; the types and scopes are in `teamos/ci/commitlint.config.mjs`, so change that file and this list together.
