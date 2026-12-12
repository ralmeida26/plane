# 0001. Build TeamOS inside our own copy of Plane

- Status: Accepted
- Date: 2026-12-12

## Context

The company needs its own apps on top of Plane Community Edition v1.5.0. Built beside a stock Plane, they are static pages and a separate Python service, and people move between two apps. Every Plane change the company needs is then a patch on top of Plane rather than a change to it: a script that changes Plane's screens from the browser after they load, or a rule in the proxy that blocks some of Plane's requests.

The company wants one app: its pages in Plane's own sidebar, changes on any Plane screen where the company needs them, and its data beside Plane's without a copy.

Plane's public ways in are the REST API v1 with API keys, webhooks, and the Node and Python SDKs. None of them can change Plane's screens. OAuth "Plane apps" are in beta and are not in the v1.5.0 Community Edition source.

## Options

- Build beside Plane, through its API and webhooks, with our own service and a copy of Plane's data.
- Build inside our own copy of Plane, changing Plane's code where the company needs it.

## Decision

Build inside our own copy of Plane Community Edition (this repository).

- Our code goes in our own `teamos` folders inside Plane's backend, web app and God mode (listed in [README.md](../../README.md#where-teamos-code-lives)).
- Plane's own screens are changed in place where the company needs it. Each change to one of Plane's files is small and marked `TEAMOS:` ([CONTRIBUTING.md](../../CONTRIBUTING.md#marking-a-change-to-a-plane-file)).
- The installation keeps Plane's 13 containers, with no service of ours beside them. We build three images: web, admin, and the backend that runs `api`, `worker`, `beat-worker` and `migrator`. The other seven stay as Plane ships them.

## Consequences

- One app, one sign-in, and any screen can change.
- Every Plane release has to be merged into our copy ([0005](0005-merge-plane-releases-before-go-live.md)). Each marked change can conflict, so the fewer and smaller they are, the cheaper an upgrade. Public forks that fell behind, such as Pi-Plane, now copy Plane's fixes over by hand.
- A release can rename a model, field or component we use without any merge conflict. Plane's tests, ours, the image build and the end-to-end scenarios have to catch it before a deploy.
- Plane is licensed under AGPL-3.0, and we change it, so everyone who uses the installation, staff included, must be able to get the changed source. Go-live adds a link to it; the approach is to be confirmed with whoever owns licensing.
- Nothing changes Plane's screens from the browser or blocks its requests in the proxy: each such change is a marked change in Plane's code or a page of ours.
