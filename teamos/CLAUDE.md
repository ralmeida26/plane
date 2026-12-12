# TeamOS: working rules for Claude

This repository is Plane Community Edition with TeamOS built into it. The three files below hold what TeamOS is, where its code goes and how to change Plane's files (README and CONTRIBUTING in this folder), and how to run, build and test Plane (Plane's `AGENTS.md`). Read them as part of these rules.

@README.md
@CONTRIBUTING.md
@../AGENTS.md

## Before any change

- Know whose file it is. A file in a `teamos` folder is ours. Any other file is Plane's: change it only where TeamOS needs it, keep the change small, and mark every changed line with `TEAMOS:` and the reason. Then run `python3 teamos/ci/check-markers.py`, the check CI runs.
- Never change Plane's tables or Plane's migration files. A migration of ours touches only tables named `teamos_*`.
- The current apps, in the test-plane repository, are the reference for how a feature behaves. Read them; never change them from work in this repository.

## Git and GitHub

- `origin` is our repository. `upstream` is makeplane/plane, and its push URL is disabled on purpose: never push to makeplane/plane, and never open a pull request or an issue there unless the user asks for it.
- This repository is a GitHub fork, so `gh pr create` opens the pull request against makeplane/plane unless told otherwise. Always pass `--repo` with origin's owner and name, and `--base main`.
- Plane's own skills in `.claude/skills/` (`branch-name`, `create-pull-request`) are written for Plane's work: work item IDs and pull requests to `preview`. Do not use them for TeamOS work; follow CONTRIBUTING.md instead.
- Branch from `main` as `teamos/<short-description>`, and add the next commit to the branch in progress rather than starting a branch per commit. Commit or push only when the user asks.
- Every commit lands on `main` as it is (Rebase and merge), so each one is one change with a message that passes the commit message check.
- Never commit to the `upstream` branch. Merge a Plane release with a merge commit, never a squash or a rebase.

## Every change

- Tests go in the same change and pass before you say it works: our Python tests with pytest, beside Plane's (`docker-compose-test.yml`, as `AGENTS.md` says), and the web checks with `pnpm check`.
- A change in behaviour updates its page under `teamos/docs/` in the same change. A decision gets a short record in `teamos/docs/adr/` (context, decision, consequences).
- Make our migrations with Plane's `makemigrations`: it also rewrites `apps/api/migrations_lockfile.txt`, which is committed with the migration and never edited by hand.
- New `.py`, `.ts` and `.tsx` files in our folders start with the TeamOS header from CONTRIBUTING.md, not Plane's.
- Plane's `.gitignore` ignores every file named `CLAUDE.md` and every folder named `scripts/`, `build/` or `temp/`. Use other folder names in our code; a new CLAUDE.md of ours needs a marked exception in `.gitignore`, as this one has.

## Secrets

- Never put a secret in code, docs, a commit or a pull request: no values from env files, no passwords, no API keys or tokens. Name the file, not its contents.
- Never print a password or a generated secret in command output.

## A new TeamOS code folder

Claude Code reads a folder's CLAUDE.md only when it works in that folder. Give each new TeamOS code folder a CLAUDE.md that imports this file, for example `apps/api/plane/teamos/CLAUDE.md` holding the single line `@../../../../teamos/CLAUDE.md`, and add it to the `.gitignore` exception if the pattern there does not already cover it.
