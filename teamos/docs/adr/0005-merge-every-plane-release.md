# 0005. Merge every Plane release within about two weeks

- Status: Proposed
- Date: 2026-12-12

## Context

The rebuild takes about four months for one developer. Plane keeps releasing meanwhile: v1.5.1 and v1.5.2-rc1 are already tagged after v1.5.0, which this copy starts from.

Every change of ours to one of Plane's files can conflict when a release is merged ([0001](0001-build-inside-our-own-copy-of-plane.md)). The longer a copy waits, the larger each merge gets. Pi-Plane, a public fork that branched near v1.3.1, now copies Plane's later fixes over by hand, a batch at a time.

## Options

- Freeze at v1.5.0 until the rebuild is done, then upgrade.
- Keep upgrading during the rebuild, one release at a time.

## Decision

Keep upgrading during the rebuild.

- Merge each Plane release within about two weeks of its release, one at a time and in order (v1.5.1 before v1.6.0). Security fixes go in as soon as Plane publishes them.
- The first is v1.5.1, once Plane runs from our own images.
- Each release goes in the same way ([README.md](../../README.md#upgrading-plane)): move `upstream` to the release tag, open a pull request that merges `upstream` into `main`, fix conflicts in the marked lines, read Plane's release notes, and merge with a merge commit, never a squash or a rebase. CI builds the images and runs Plane's tests, ours and the end-to-end scenarios. Back up the database before deploying.

## Consequences

- Plane's security fixes and features arrive within weeks, and each merge stays small.
- Every release takes some time from feature work, and has to be planned for.
- It keeps the pressure on to change Plane's files as little as possible. The number of marked lines is worth watching: a rising count makes every merge dearer.
- A company feature that Plane starts to offer itself can be dropped at the merge that brings it.
