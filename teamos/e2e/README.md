# TeamOS end-to-end scenarios

Playwright scenarios that open TeamOS in a browser as the people of a company, against a running TeamOS installation: the web app's TeamOS pages and God mode's TeamOS settings, as an admin, a member and a guest of the workspace, and as the instance admin. They replace test-plane's `plane-app/mock/scenarios.py`.

Every scenario runs once for each company setup in `companies/`, which differ on purpose, so that nothing passes only because it fits one company. Each makes the workspace and the people it needs, and nothing else is needed in the installation beforehand.

## Running them

On a machine with Docker and Node (the version in `.node-version`), from the top of the repository:

```bash
teamos/deploy/build-images.sh e2e
teamos/e2e/stack.sh up
```

`stack.sh up` starts TeamOS as `teamos/deploy/README.md` runs it, with the images tagged `e2e`, as the Compose project `teamos-e2e` on http://localhost:8180 (`TEAMOS_E2E_PORT` and `TEAMOS_E2E_HTTPS_PORT` change the ports). The first time, it makes `teamos/e2e/.plane.env` with `teamos/deploy/setup.sh`, so the passwords and keys are fresh and printed nowhere, and sets `TEAMOS_E2E=1` there. It waits until the API, the web app and God mode answer.

It differs from a real installation in two ways, both in `docker-compose.e2e.yml`, a third Compose file. It gives the web app and God mode Plane's own Caddyfiles (`apps/web/caddy/Caddyfile`, `apps/admin/caddy/Caddyfile`) less their `rate_limit` block, which allows each address 300 file requests a minute. One page of Plane loads well over a hundred files, and every scenario comes from the same address, so the scenarios reach that limit within a minute and Plane answers 429 Too Many Requests with a blank page. `stack.sh` makes the two files from Plane's each time it starts the installation, into `teamos/e2e/.caddy/`, so they follow Plane's. And it runs the api with `plane.teamos.e2e_settings` (`DJANGO_SETTINGS_MODULE`): Plane's settings with a higher limit of requests without a sign-in. Plane allows each address 30 a minute (`"anon"` in `plane/settings/common.py`), every page asks `GET /api/instances/` before anyone signs in, and the scenarios reach that limit too: the web app then shows "Looks like Plane didn't start up correctly!".

To run the scenarios:

```bash
cd teamos/e2e
pnpm install --ignore-workspace
pnpm exec playwright install chromium
pnpm exec playwright test                    # every scenario, on both company setups
pnpm exec playwright test --project it-desk  # one company setup
```

`teamos/e2e` is a package of its own, outside Plane's pnpm workspace (`--ignore-workspace`, its own `pnpm-lock.yaml`), so Playwright changes nothing of Plane's. `TEAMOS_E2E_URL` and `TEAMOS_E2E_API` point the scenarios at another installation and its api container. `teamos/e2e/stack.sh logs [service …]` shows the installation's logs; `teamos/e2e/stack.sh down` removes it, with its volumes and env file.

## How a scenario gets its workspace and people

`fixtures.ts` reads the project's company file and, once per Playwright worker, runs `python manage.py teamos_scenario setup` in the api container (`docker exec -i`), with a document on standard input: a slug and names with a run id in them, the company's levels, departments and roles, and its people with addresses `<key>-<run id>@e2e.teamos.invalid`. The command (`apps/api/plane/teamos/scenarios.py`) makes, all or nothing:

- the workspace, as God mode makes one, owned by the company's workspace admin;
- each person: a Plane user nobody can sign in to with a password, already onboarded, a member of the workspace with their Plane role, and in the org chart when they have a role there;
- the org chart: levels, departments with their lead roles, roles with whom they report to, settings on levels and roles, and named departments;
- for a person marked `instance_admin`, an instance admin, as God mode's first setup makes one, and the instance's setup done if it was not, with Plane's cached answer about the instance (`GET /api/instances/`, kept for two hours) cleared, as God mode's setup does: until then the web app shows Plane's "Set up your instance" page;
- a fresh session for each person (and a God mode session for an instance admin), whose keys it answers on standard output.

`signedIn(key)` opens a browser with that person's session cookie (`session-id`, or `admin-session-id` for `signedIn(key, "god-mode")`), the cookie Plane's own sign-in leaves.

The command refuses unless the api container has `TEAMOS_E2E=1` (only `stack.sh` sets it: `teamos/deploy/plane.env.example` has `TEAMOS_E2E=0`), a slug starting with `e2e-` and addresses ending with `@e2e.teamos.invalid`, and it says why. Each run's workspaces and people stay in the installation; `stack.sh down` throws them away with it.

The session keys are secrets of that throw-away installation. The fixtures read them and never print them, but a Playwright trace or report of a failed scenario holds the cookies; CI keeps those for 7 days.

## Company setups

A file in `companies/`, one Playwright project each (`playwright.config.ts`):

| File           | Company                                                                                                                                                                                                           |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `claims.json`  | An insurance claims company like test-plane's: a director over a claims department, an HR officer who may edit the chart (a setting on the role), a workspace admin outside the chart, a member outside the chart |
| `it-desk.json` | An IT support desk: the workspace admin is also the head of IT in the chart, a desk lead who may assign to a second department (`assign_scope` `named`), a level that gives reassigning, and a Plane guest        |

`levels`, `departments` and `roles` are the org chart, by name; `people` are the people the scenarios play, each with a `key`, names, a `plane_role` (`admin`, `member` or `guest`), a `role` in the chart or none, `instance_admin`, and `expect`: what the TeamOS home shows them (their Plane role, their place in the chart, each permission as `["yes" | "no", where it comes from]`, whose work they see, whom they may assign work to). `expect` is written by hand from the rules in `teamos/docs/backend.md`, never worked out by the scenario, so a scenario fails when the API's answer changes.

## Scenarios

| File                            | What it checks                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `scenarios/teamos-home.spec.ts` | For each person of the company: Plane's sidebar has "TeamOS", which opens `/<slug>/teamos/` and is then the current page; the page shows "Your access in this workspace" as `expect` says                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| `scenarios/people.spec.ts`      | For each person: Plane's sidebar has "People", which opens `/<slug>/teamos/people/` and lists the people in the chart by name; only those who may edit the org chart get "Add a person"; a person in the chart opens their own profile, which shows their role, their manager and their own email. Then someone who may edit it adds the member outside the chart with a start date 30 days on (so the chart of today, which the other scenarios read, stays as the company file says), checks the review (role, manager), sees the new profile ("Starts …"), renames them through the review ("Their place in the chart stays as it is."), and finds them on the list. Last, the editor plans a role change for someone in the chart 15 days on and gives them a leaving date 60 days on (the review says "as a planned change"; the profile shows "Planned: moves to …", "Leaves …" and the history), cancels the planned change from "Planned changes", and empties the date again, which withdraws it ("Leaves (cancelled)") |
| `scenarios/structure.spec.ts`   | For each person: Plane's sidebar has "Org structure", which opens `/<slug>/teamos/structure/`; the Levels tab lists the company's levels in order and the Departments tab its departments; only those who may edit the org chart (`expect`) get the buttons, and the others read why not. Then someone who may edit it (the HR officer, else the admin) adds a level, a department and a role (the department's lead role), is refused with the reason when retiring a level that still has a role, sets Create projects to No for the role ("No · role"), and retires all three                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `scenarios/god-mode.spec.ts`    | As the instance admin, God mode's menu has "TeamOS", which opens `/god-mode/teamos/` ("Settings of TeamOS for this installation.", tab title "TeamOS Settings - God Mode"); a member who is not an instance admin gets God mode's sign-in page instead                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |

A feature adds its scenarios here, with its pages, and adds to a company file what it needs. A scenario finds the page by what a person sees on it (the role and the name of a link, a heading, a label), not by its classes.

## Nightly in CI

`.github/workflows/teamos-e2e.yml` runs every night at 02:17 UTC, and on demand from the Actions tab: it builds the three images from `main`, starts the installation with `stack.sh up`, checks the scenarios' types, runs them, keeps the report of a failed run, shows the installation's logs, and removes it. GitHub runs a scheduled workflow on the default branch only.
