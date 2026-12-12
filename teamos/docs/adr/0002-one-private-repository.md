# 0002. Keep our copy of Plane in one private repository

- Status: Accepted
- Date: 2026-12-12

## Context

This repository started as a public GitHub fork of makeplane/plane. Company code must not be public, and GitHub won't make a fork of a public repository private.

The work could also happen in test-plane, refactoring the current apps step by step. But test-plane is a stock Plane install with the company apps beside it, not Plane's source, so it cannot hold changes to Plane's code.

## Options

- Refactor test-plane step by step.
- Rebuild in this repository, made private.

## Decision

Rebuild in this repository, moved to a private repository with the same history.

- It is a plain private repository, not a GitHub fork. Plane's releases still come from makeplane/plane, added as the `upstream` remote; nothing is ever pushed there.
- It has two long-lived branches:
  - `upstream`: Plane's releases exactly as Plane publishes them. Nobody commits to it.
  - `main`: Plane plus TeamOS. It is protected: changes arrive through pull requests, and CI must pass first.
- test-plane is not changed by this work. It keeps running, and it is the reference for how each feature behaves, until the switch.

## Consequences

- Company code stays private, and Plane's full history stays, so each upgrade is an ordinary git merge.
- GitHub's fork features go: no "Sync fork" button, and pull requests no longer default to makeplane/plane. Releases are fetched from the `upstream` remote.
- Until the move, only what may be public is pushed to the fork.
- Being private does not change the licence: the people who use the installation must still be able to get its source ([0001](0001-build-inside-our-own-copy-of-plane.md)).
- Two systems run side by side until the switch. The parity scenarios, one per row of test-plane's feature inventory, say when this one is ready.
