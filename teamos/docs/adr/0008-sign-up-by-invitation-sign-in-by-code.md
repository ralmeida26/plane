# 0008. Sign up by invitation only, sign in by a unique code

- Status: Accepted
- Date: 2026-12-12

## Context

Each company runs its own installation, with one workspace ([0006](0006-shared-with-other-companies.md)), and only the instance admin creates workspaces ([0007](0007-workspaces-in-god-mode-only.md)). Out of the box, Plane lets anybody sign up, and sign in with a password. An account that is in no workspace can do nothing on such an installation, and a password is one more secret for people to choose, reuse and forget.

Plane has God mode settings for both: "Allow anyone to sign up even without an invite" (`ENABLE_SIGNUP`), "Unique codes" (`ENABLE_MAGIC_LINK_LOGIN`) and "Passwords" (`ENABLE_EMAIL_PASSWORD`). With sign-up off, Plane still mails a code to an address nobody invited and refuses it only once the code is typed, and lets an account that is in no workspace sign in. With passwords off, its email step still sends an account that has a password (the instance admin's) to the password form, and then refuses the password. test-plane fixed both in its proxy (`org/signup.py`).

## Options

- Keep Plane's defaults: anybody signs up, with a password.
- Plane's own settings only, set from the first start.
- Plane's own settings, set from the first start, and the checks Plane leaves out in marked lines of its email step and code request.

## Decision

A TeamOS installation starts with sign-up by invitation only and sign-in by a unique code emailed to the address, with no password in the web app: Plane's own God mode settings, set from `teamos/deploy/docker-compose.teamos.yml` the first time it starts. While sign-up is by invitation only, Plane's email step refuses, with the reason, an address that may not come in, and no code is mailed to it; while codes are the only way in, it sends everybody to the code. The checks are in `apps/api/plane/teamos/signup.py`, called from marked lines of Plane's views.

## Consequences

- Knowing someone's address and guessing a password is not enough to take their account; a code reaches only their mailbox.
- An installation needs email (God mode › Email) before anybody but the instance admin in God mode can sign in. God mode keeps its own password sign-in.
- The instance admin may change the three settings in God mode, as Plane allows; the checks follow them.
- Plane's own tests keep passing: they run with sign-up open.
