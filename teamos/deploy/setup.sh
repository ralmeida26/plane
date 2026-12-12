#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Makes teamos/deploy/plane.env (or the file named) from teamos/deploy/plane.env.example, for a new installation:
#   - APP_RELEASE: the Plane version this repository is built on (package.json), so space, live and
#     proxy run the same Plane release as our images;
#   - SECRET_KEY, LIVE_SERVER_SECRET_KEY, POSTGRES_PASSWORD, RABBITMQ_PASSWORD, AWS_ACCESS_KEY_ID and
#     AWS_SECRET_ACCESS_KEY: fresh random values.
# It refuses to overwrite an existing file, whose passwords the database and queue already use,
# writes the file readable by its owner only, and prints no secret.
#
# Usage: teamos/deploy/setup.sh [env file]
#   teamos/deploy/setup.sh                    teamos/deploy/plane.env
#   teamos/deploy/setup.sh teamos/e2e/.plane.env   the installation of the end-to-end tests (teamos/e2e/stack.sh)
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
example="$here/plane.env.example"
target=${1:-"$here/plane.env"}
shown=${1:-teamos/deploy/plane.env}
plane_vars="$root/deployments/cli/community/variables.env"

if [ -f "$target" ]; then
  echo "$shown already exists. Its passwords are in use by the database and the queue:" >&2
  echo "move it away first only if you are making a new installation." >&2
  exit 1
fi
if ! command -v openssl > /dev/null; then
  echo "openssl is needed to make the passwords and keys." >&2
  exit 1
fi
version=$(sed -nE 's/^  "version": "([^"]+)".*/\1/p' "$root/package.json" | head -n 1)
if [ -z "$version" ]; then
  echo "No \"version\" found in package.json, so APP_RELEASE cannot be set." >&2
  exit 1
fi

gen() { openssl rand -hex "$1"; }
umask 077
tmp=$(mktemp "$(dirname "$target")/.plane.env.XXXXXX")
trap 'rm -f "$tmp"' EXIT
sed -e "s|__APP_RELEASE__|v$version|" \
  -e "s|__SECRET_KEY__|$(gen 32)|" \
  -e "s|__LIVE_SERVER_SECRET_KEY__|$(gen 32)|" \
  -e "s|__POSTGRES_PASSWORD__|$(gen 24)|" \
  -e "s|__RABBITMQ_PASSWORD__|$(gen 24)|" \
  -e "s|__AWS_ACCESS_KEY_ID__|$(gen 10)|" \
  -e "s|__AWS_SECRET_ACCESS_KEY__|$(gen 20)|" \
  "$example" > "$tmp"
if grep -nE '^[^#]*__[A-Z_]+__' "$tmp" >&2; then
  echo "A placeholder above was left unfilled: add it to teamos/deploy/setup.sh." >&2
  exit 1
fi
mv "$tmp" "$target"
trap - EXIT

missing=$(comm -23 <(grep -oE '^[A-Z_]+' "$plane_vars" | sort -u) <(grep -oE '^[A-Z_]+' "$example" | sort -u))
if [ -n "$missing" ]; then
  echo "Warning: Plane's variables.env has variables that teamos/deploy/plane.env.example lacks:" $missing >&2
  echo "add them to plane.env.example (and to $shown, if this installation needs them)." >&2
fi

release=$(sed -nE 's/^TEAMOS_RELEASE=(.*)/\1/p' "$target")
echo "Wrote $shown: APP_RELEASE=v$version, TEAMOS_RELEASE=$release, new passwords and keys."
echo "Next, as teamos/deploy/README.md says: set APP_DOMAIN and WEB_URL in it, build or pull the images, and start"
echo "  docker compose -f deployments/cli/community/docker-compose.yml -f teamos/deploy/docker-compose.teamos.yml \\"
echo "    --env-file $shown up -d"
