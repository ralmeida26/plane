# Creating work items from another system

Another system (a form on a website, a monitoring tool, a partner's software, a script) creates work items in TeamOS through **Plane's own public API**, `/api/v1/`, with an API key. Nothing of ours needs to be called: TeamOS checks the request inside Plane's create view, as it checks the web app's ([backend.md](backend.md#create-rules)), and keeps the values of the company's fields ([backend.md](backend.md#a-work-items-fields)). It works for any project of any workspace, and for any sender that has a key.

test-plane had no such way in: work items came from its own pages, through its proxy. A sender that posts its own JSON, not Plane's, uses an inbound webhook of the project instead ([backend.md](backend.md#inbound-webhooks)); this page is for senders that shape their request as Plane's API takes it.

The scenario `teamos/e2e/scenarios/public-api.spec.ts` sends the requests below, as a sender would, and checks each answer quoted here.

## What a sender needs

- **A person, and their key.** A Plane API key belongs to a person, not to a workspace or a project. Plane calls them access tokens: Profile settings › Personal Access Tokens (`/settings/profile/api-tokens`), "Add access token", a title, a description and an expiry (1 week, 1 month, 3 months, 1 year, a date of its own, or "Never expires"), then "Generate token". Plane shows the token once and never again; keep it in the sender's own secret store, never in code, a document or a ticket. Whatever the sender creates is the key's person's doing: they are its creator, Plane's activity says so, and the org chart's rules are theirs.
- **Give each sender a person of its own** (an account such as "Website form", invited to the workspace like anyone else), so its work items say where they came from, its rights are only what it needs, and its key can be withdrawn without touching anyone's. Make it a **member** (or admin) of each project it writes to: Plane refuses a guest of the project, or someone not in it ([Refusals](#refusals)). If its role on the company's org chart says "Create tickets: No", it may not create; someone not on the chart may.
- **The ids it sends**, from the same API with the same key:
  - the workspace's slug, from its URL (`/claims-company/…`);
  - the project: `GET /api/v1/workspaces/<slug>/projects/` (each with `id`, `name` and `identifier`);
  - states, labels and members of a project: `GET /api/v1/workspaces/<slug>/projects/<project_id>/states/`, `…/labels/` and `…/members/`.
- **The company's fields**, when the project has work item templates ([web.md](web.md#templates)). A field's key is its name in lower case, with `_` for spaces and signs (Policy number → `policy_number`), unique in the workspace; the template editor's Title hint lists the keys of the template's fields ("Name a field in braces to put its value in the title: {policy_number}, …"). A template's id is needed only to use one that is not the project's default; someone signed in to the web app reads the project's templates, with their ids and their fields' keys, at `/api/teamos/workspaces/<slug>/projects/<project_id>/templates/` (our API takes a signed-in session, not a key).

## The request

```bash
curl -sS -X POST "https://plane.example.com/api/v1/workspaces/claims-company/projects/$PROJECT_ID/work-items/" \
  -H "X-API-Key: $PLANE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Survey at Harbour Motors",
    "description_html": "<p>Sent by the website form.</p>",
    "priority": "high",
    "assignees": ["<a member id>"],
    "labels": ["<a label id>"],
    "target_date": "2026-12-20",
    "external_source": "website-form",
    "external_id": "form-48213",
    "teamos": {
      "values": { "workshop_name": "Harbour Motors", "cover": "Property" }
    }
  }'
```

- `PLANE_API_KEY` and `PROJECT_ID` are the sender's own; the address is the installation's (`WEB_URL` in its env file). `/issues/` is the same endpoint under Plane's older name.
- Plane's own fields: `name` (required), `description_html`, `state` (a state's id; none: the project's default state), `priority` (`urgent`, `high`, `medium`, `low`, `none`), `assignees` and `labels` (ids; no assignee: the project's default assignee, if it has one), `start_date` and `target_date` (`YYYY-MM-DD`), `parent` (a work item's id), `external_source` and `external_id`.
- **`teamos`**, ours: `{"template_id": "<a template of the project>", "values": {"<field key>": <value>, …}}`, the same object Plane's create form sends. No `template_id`: the project's default template applies, as for a quick add; a project with no template has no fields, and values sent to it are refused. Each value as its field's type takes it: text, up to 2000 characters; a number, or a string of one; a date, `YYYY-MM-DD`; a choice, an option's label in any case, or its id; a person, a member's id; a checkbox, `true` or `false`. `""` or `null` leaves a field empty.
- **The answer** is Plane's: `201` with the work item (its `id`, `sequence_id`, `created_by` and the rest). Its fields are kept as data, searchable and shown on the work item ([backend.md](backend.md#a-work-items-fields)).

## Sending again without making two

A sender that may send the same thing twice (a retry after a timeout, a form submitted again) gives each work item its own `external_source` and `external_id`, both. Plane then refuses a second `POST` with the same pair in that project: `409` `{"error": "Issue with the same external id and external source already exists", "id": "<the work item's id>"}`, so the sender knows it is there and which it is.

To change a work item afterwards, `PATCH /api/v1/workspaces/<slug>/projects/<project_id>/work-items/<id>/` with Plane's fields (`200`). Its `teamos` values are not changed there ([Not here](#not-here)).

## Refusals

Plane's refusals say why in `detail`; ours in `error`, with `error_code`. Nothing is created when a request is refused.

| Status | When                                                                                                                                                          | The reason (examples)                                                                                                                                                               |
| ------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `401`  | No key                                                                                                                                                        | `detail`: "Authentication credentials were not provided."                                                                                                                           |
| `403`  | A wrong key, an expired or deleted one, or its person's account is deactivated                                                                                | `detail`: "Given API token is not valid"                                                                                                                                            |
| `403`  | The key's person is a guest of the project, or not in it                                                                                                      | `detail`: "You do not have permission to perform this action."                                                                                                                      |
| `403`  | `MAY_NOT_CREATE`: the org chart says "Create tickets: No" for their role                                                                                      | `Work item not created: you may not create tickets: your role, Handler, does not allow it.`                                                                                         |
| `400`  | `TEMPLATE_FIELD_INVALID`: a value that does not fit its field, a field the template does not have, or values for a project with no template                   | `Work item not created: Estimate: type a number. Visit: type a date as YYYY-MM-DD.` · `The template "Workshop survey" has no field "garage". Its fields are: workshop_name, cover.` |
| `400`  | `TEMPLATE_RULES`: a required field left out, or the template's assignee rule not met (`missing` lists the fields)                                             | `Work item not created: the Claims template "Workshop survey" requires "Workshop name". Fill it in the create form. It must also be assigned to the Handler (Hugo).`                |
| `400`  | `SURVEY_NO_PRIORITY`: a priority other than None for a work item of the project that holds survey jobs, when the company has turned them on (also on `PATCH`) | `Work item not created: survey jobs of the Surveys project (SRV) have no priority, and this one was given High. Set Priority to None and save again.`                               |
| `409`  | The same `external_source` and `external_id` again                                                                                                            | `error`, with the existing work item's `id` ([above](#sending-again-without-making-two))                                                                                            |
| `429`  | More than the key's rate (`API_KEY_RATE_LIMIT` in the env file; Plane's default is 60 a minute)                                                               | Plane's own; wait and send again                                                                                                                                                    |

## Keys over time

- **Rotate** by adding a new key for the sender's person, moving the sender to it, then deleting the old one (Profile settings › Personal Access Tokens). A deleted or expired key is refused at once (`403`).
- **Withdraw a sender** by deleting its key; its work items stay, with its person as their creator.
- Plane keeps when each key was last used, shown in the tokens page's "Last used" column.

## Not here

- **Senders that post their own JSON** (a monitoring tool's alert, a form service's submission), which cannot be shaped as Plane's API takes it: an inbound webhook of the project, with its own address and secret, maps the sender's JSON to a work item and the company's fields ([backend.md](backend.md#inbound-webhooks)).
- **Sources that update a work item later, or that TeamOS should read itself**: a time clock's clock-in and clock-out, a Notion database, an API polled on a schedule. Hooks with a mode and a shared match key, the Notion adapter and pulls do these ([backend.md](backend.md#sources-modes-match-keys-adapters-and-pulls)).
- **Changing a work item's fields after it is made**, through the API: our fields endpoint takes a signed-in session only, so a sender sets them when it creates.
- **Plane's own `PUT`** for creating or updating by external id is not served: Plane's routes take `GET` and `POST` on the list address, and `GET`, `PATCH` and `DELETE` on a work item's.
- Plane's Intake, and its bulk and duplicate operations, are not checked by TeamOS ([backend.md](backend.md#create-rules)).
