# 0010. Inbound webhooks take the sender's own JSON, with a secret per hook

- Status: Accepted
- Date: 2026-12-13

## Context

Work reaches a company from other systems: a monitoring tool's alert, a form service's submission, a partner's software. test-plane had one way in of this kind, an intake template's key (`X-Intake-Key` in `org/tasks.py`), for its Tasks project only, and the sender had to send test-plane's shape. Plane's public API ([api.md](../api.md)) takes any project, but only a sender that can shape its request as Plane's and hold a person's key. Many senders post their own JSON to a URL and let people set a header; few can do more.

## Options

- Plane's own public API only, with a key per sender's person: the sender reshapes its JSON, or a script in between does.
- Plane's Intake, which takes requests into a project's triage: it has no mapping from another shape, and its requests are not checked by TeamOS.
- Hooks of ours: each with its own address and secret, a mapping from the sender's JSON to the work item and the company's fields, kept as rows, checked by the same rules as Plane's create views.

## Decision

Hooks of ours (`teamos_intake_hook`, `apps/api/plane/teamos/intake_hooks.py`). Any project has as many as it needs. A hook's mapping places each part of the work item by a path into the sender's JSON (`{alert.title}`); its secret is sent as a header (`Authorization: Bearer`, or `X-TeamOS-Secret`), and only its SHA-256 is kept, as test-plane kept its intake keys. The System user makes the work item, through Plane's own create code and the same checks as Plane's create views. With an external id, a delivery of an id the hook made before updates that work item instead of making another. The delivery view sets its own sign-in (the secret; no session, no CSRF) and its own rate limit, per hook and sender, so neither Plane's session rule nor its limit for anyone not signed in applies.

## Consequences

- A sender needs no person of its own in the workspace and no key of Plane's: the hook's secret is the only thing it holds, and making a new one cuts off the old at once.
- The secret travels in a header, never in the address, so it is in no proxy or request log. A sender that cannot set any header cannot use a hook.
- Since only a hash is kept, a hook cannot sign or check a signature (an HMAC of the body needs the secret itself); a sender proves itself by sending the secret, so an installation that takes deliveries from outside must be on HTTPS.
- What a hook makes is the System user's doing; its external source (`teamos-hook:<id>`) and the hook's delivery log say which hook, and which delivery, it came from.
- Each delivery is logged with its answer, after its own transaction, so an admin sees why one was refused without asking the sender. A delivery without the hook's secret is logged without its body, and the rate limit's refusals are not logged, so nobody without the secret can fill the log.
- The mapping is checked when it is saved against the template's fields; a template changed later can make deliveries fail, with the reason.
