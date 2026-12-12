# 0005. Merge Plane's releases after the last phase, before go-live

- Status: Accepted
- Date: 2026-12-12

## Context

The rebuild takes about four months for one developer. Plane keeps releasing meanwhile: v1.5.1 and v1.5.2-rc1 are already tagged after v1.5.0, which this copy starts from.

Every change of ours to one of Plane's files can conflict when a release is merged ([0001](0001-build-inside-our-own-copy-of-plane.md)). The longer a copy waits, the larger each merge gets. Pi-Plane, a public fork that branched near v1.3.1, now copies Plane's later fixes over by hand, a batch at a time.

Nobody uses TeamOS until the switch-over in phase 6, so the fixes in a Plane release, its security fixes included, only matter to us from then on. A trial merge of v1.5.1 into phase 1 merged cleanly, and Plane's API tests passed on it.

## Options

- Freeze at v1.5.0 until the rebuild is done, then upgrade.
- Keep upgrading during the rebuild, one release at a time.

## Decision

Freeze at v1.5.0 during the rebuild, and catch up before go-live.

- Phases 0 to 5 build on Plane v1.5.0. No Plane release is merged meanwhile.
- In phase 6, before anyone starts using TeamOS, merge every Plane release published since v1.5.0, one at a time and in order (v1.5.1, then v1.5.2, and so on). Each goes in as [README.md](../../README.md#upgrading-plane) says: move `upstream` to the release tag, merge it into `main` through a pull request with a merge commit, never a squash or a rebase, and let CI run Plane's tests, ours and the end-to-end scenarios.
- After go-live, merge each new release within about two weeks of its release, and security fixes as soon as Plane publishes them.

## Consequences

- Plane's releases don't interrupt the feature work during the rebuild.
- The catch-up before go-live is one larger piece of work, made against every marked change by then. It is more likely to have conflicts to fix by hand, and a Plane change that breaks our code shows up late. Phase 6 has to plan time for it.
- Until then TeamOS lacks the fixes in v1.5.1 and later, security fixes included. That is acceptable only while nobody uses it: no real users before the catch-up merge.
- It keeps the pressure on to change Plane's files as little as possible: the number of marked lines decides how hard the catch-up merge is.
- A company feature that Plane starts to offer itself can be dropped at the merge that brings it.
