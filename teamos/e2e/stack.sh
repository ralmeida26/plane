#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# The installation the end-to-end scenarios run against: TeamOS as teamos/deploy/README.md runs it (Plane's
# compose file and ours, Plane's 13 containers), as the Compose project teamos-e2e, on
# http://localhost:$TEAMOS_E2E_PORT (8180), with TEAMOS_E2E=1 so that manage.py teamos_scenario may make
# workspaces and people in it, and without the limit Plane's web and God mode images put on requests from
# one address (docker-compose.e2e.yml). It uses the images tagged $TEAMOS_RELEASE (e2e):
#   teamos/deploy/build-images.sh e2e
#
# Usage: teamos/e2e/stack.sh up|down|logs [service ...]
#   up     makes teamos/e2e/.plane.env the first time (teamos/deploy/setup.sh: fresh passwords and keys,
#          printed nowhere), starts the installation and waits until the API, the web app and God mode answer
#   down   removes the installation: its containers, its volumes (every workspace the scenarios made) and
#          its env file
#   logs   the last 200 lines of each service's log, or of the services named
set -euo pipefail
umask 077

root=$(cd "$(dirname "$0")/../.." && pwd)
env_file="$root/teamos/e2e/.plane.env"
export TEAMOS_E2E_CADDY="$root/teamos/e2e/.caddy"
port=${TEAMOS_E2E_PORT:-8180}
https_port=${TEAMOS_E2E_HTTPS_PORT:-8543}
release=${TEAMOS_RELEASE:-e2e}
url="http://localhost:$port"

compose() {
  docker compose -p teamos-e2e -f "$root/deployments/cli/community/docker-compose.yml" \
    -f "$root/teamos/deploy/docker-compose.teamos.yml" -f "$root/teamos/e2e/docker-compose.e2e.yml" \
    --env-file "$env_file" "$@"
}

# Plane's Caddyfiles of web and God mode, less their rate_limit block (docker-compose.e2e.yml).
make_caddyfiles() {
  mkdir -p "$TEAMOS_E2E_CADDY"
  local app
  for app in web admin; do
    awk '
      /^[[:space:]]*rate_limit[[:space:]]*\{/ { skip = 1; depth = 0 }
      skip { depth += gsub(/\{/, "{") - gsub(/\}/, "}"); if (depth == 0) skip = 0; next }
      { print }
    ' "$root/apps/$app/caddy/Caddyfile" > "$TEAMOS_E2E_CADDY/$app.Caddyfile"
  done
}

# Sets NAME=value in the env file, replacing its line or adding one.
set_var() {
  local tmp
  tmp=$(mktemp "$env_file.XXXXXX")
  awk -v name="$1" -v value="$2" '
    index($0, name "=") == 1 { print name "=" value; done = 1; next }
    { print }
    END { if (!done) print name "=" value }
  ' "$env_file" > "$tmp"
  mv "$tmp" "$env_file"
}

# Waits until the address answers 200, for up to five minutes.
wait_for() {
  local what=$1 address=$2 tries=0
  until [ "$(curl -s -o /dev/null -w '%{http_code}' "$address")" = "200" ]; do
    tries=$((tries + 1))
    if [ "$tries" -gt 150 ]; then
      echo "$what did not answer at $address after five minutes: see the logs with" >&2
      echo "  teamos/e2e/stack.sh logs" >&2
      exit 1
    fi
    sleep 2
  done
  echo "$what answers at $address"
}

case "${1:-}" in
  up)
    if [ ! -f "$env_file" ]; then
      "$root/teamos/deploy/setup.sh" "$env_file" > /dev/null
      set_var TEAMOS_E2E 1
      set_var TEAMOS_RELEASE "$release"
      set_var LISTEN_HTTP_PORT "$port"
      set_var LISTEN_HTTPS_PORT "$https_port"
      set_var WEB_URL "$url"
      set_var CORS_ALLOWED_ORIGINS "$url"
      echo "Made teamos/e2e/.plane.env for $url (TEAMOS_E2E=1, images tagged $release)"
    fi
    make_caddyfiles
    compose up -d
    wait_for "The API" "$url/api/instances/"
    wait_for "The web app" "$url/"
    wait_for "God mode" "$url/god-mode/"
    ;;
  down)
    if [ -f "$env_file" ]; then
      compose down --volumes --remove-orphans
      rm -f "$env_file"
      rm -rf "$TEAMOS_E2E_CADDY"
    else
      echo "No teamos/e2e/.plane.env: nothing to remove."
    fi
    ;;
  logs)
    compose logs --no-color --tail 200 "${@:2}"
    ;;
  *)
    echo "Usage: teamos/e2e/stack.sh up|down|logs [service ...]" >&2
    exit 2
    ;;
esac
