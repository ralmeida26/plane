#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Checks the message of each of our commits between <base> and <head> with commitlint, using the rules
# in teamos/ci/commitlint.config.mjs. Plane's own commits are left out (teamos/ci/our-commits.sh).
# Merge commits with git's own message ("Merge branch ...", "Merge tag ...") are skipped by commitlint.
#
# COMMITLINT_DIR is a folder holding commitlint.config.mjs and node_modules with @commitlint/cli and
# @commitlint/config-conventional, as the "Install commitlint" step of .github/workflows/teamos-ci.yml
# makes it.
#
# Usage: COMMITLINT_DIR=<folder> teamos/ci/check-commit-messages.sh <base> <head>
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: COMMITLINT_DIR=<folder> $0 <base> <head>" >&2
  exit 2
fi
if [ ! -x "${COMMITLINT_DIR:-}/node_modules/.bin/commitlint" ]; then
  echo "COMMITLINT_DIR must be a folder with commitlint installed (see .github/workflows/teamos-ci.yml)." >&2
  exit 2
fi

here=$(cd "$(dirname "$0")" && pwd)
# shellcheck disable=SC2046  # the range is several words on purpose
commits=$(git rev-list --reverse $("$here/our-commits.sh" "$1" "$2"))
if [ -z "$commits" ]; then
  echo "No commits of ours to check."
  exit 0
fi

failed=0
checked=0
for sha in $commits; do
  checked=$((checked + 1))
  subject=$(git log -1 --format=%s "$sha")
  if git log -1 --format=%B "$sha" | (cd "$COMMITLINT_DIR" && ./node_modules/.bin/commitlint); then
    echo "ok   ${sha:0:10} $subject"
  else
    echo "::error title=Commit message::${sha:0:10} \"$subject\" does not follow teamos/CONTRIBUTING.md (Commit messages): see commitlint's reason above."
    failed=$((failed + 1))
  fi
done

echo "Checked $checked commit(s) of ours; $failed failed."
[ "$failed" -eq 0 ]
