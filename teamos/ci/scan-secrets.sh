#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Scans the changes in our commits between <base> and <head> for secrets (API keys, tokens, passwords,
# private keys) with gitleaks and its default rules. Plane's own commits are left out
# (teamos/ci/our-commits.sh). Findings are printed redacted, so a secret never lands in the CI log.
#
# Uses GITLEAKS, or gitleaks on the PATH; on Linux x64 without either, it downloads the pinned release
# below and checks its SHA-256 first. On a Mac: brew install gitleaks.
#
# Usage: teamos/ci/scan-secrets.sh <base> <head>
set -euo pipefail

VERSION=8.30.1
LINUX_X64_SHA256=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb

if [ $# -ne 2 ]; then
  echo "usage: $0 <base> <head>" >&2
  exit 2
fi

gitleaks=${GITLEAKS:-$(command -v gitleaks || true)}
if [ -z "$gitleaks" ]; then
  if [ "$(uname -s)-$(uname -m)" != "Linux-x86_64" ]; then
    echo "gitleaks not found: install it (on a Mac, brew install gitleaks) or set GITLEAKS." >&2
    exit 2
  fi
  dir=$(mktemp -d)
  trap 'rm -rf "$dir"' EXIT
  url="https://github.com/gitleaks/gitleaks/releases/download/v$VERSION/gitleaks_${VERSION}_linux_x64.tar.gz"
  curl -fsSL -o "$dir/gitleaks.tar.gz" "$url"
  echo "$LINUX_X64_SHA256  $dir/gitleaks.tar.gz" | sha256sum --check --quiet
  tar -xzf "$dir/gitleaks.tar.gz" -C "$dir" gitleaks
  gitleaks="$dir/gitleaks"
fi

here=$(cd "$(dirname "$0")" && pwd)
range=$("$here/our-commits.sh" "$1" "$2")
echo "Scanning git log $range with $("$gitleaks" version)"
"$gitleaks" git --no-banner --redact --verbose --log-opts="$range" .
