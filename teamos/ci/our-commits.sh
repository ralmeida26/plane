#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Prints the git log range of our own commits between <base> and <head>: everything in <base>..<head>
# except Plane's commits, which are those reachable from the upstream branch (Plane's releases as
# published). A pull request that merges a Plane release then leaves only the merge commit and our
# own fixes to check.
#
# Usage: teamos/ci/our-commits.sh <base> <head>
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 <base> <head>" >&2
  exit 2
fi

range="$1..$2"
for ref in refs/remotes/origin/upstream refs/heads/upstream; do
  if git rev-parse --verify --quiet "$ref" > /dev/null; then
    echo "$range ^$ref"
    exit 0
  fi
done

echo "No upstream branch: every commit in $range counts as ours." >&2
echo "$range"
