#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Builds the TeamOS images from this repository with Plane's own Dockerfiles, the same ones CI builds
# (.github/workflows/teamos-ci.yml), and tags them as teamos/deploy/docker-compose.teamos.yml expects:
#
#   web      apps/web/Dockerfile.web      (context: the repository)  -> $TEAMOS_REGISTRY/teamos-web:<release>
#   admin    apps/admin/Dockerfile.admin  (context: the repository)  -> $TEAMOS_REGISTRY/teamos-admin:<release>
#   backend  apps/api/Dockerfile.api      (context: apps/api)        -> $TEAMOS_REGISTRY/teamos-backend:<release>
#
# The backend image runs api, worker, beat-worker and migrator. TEAMOS_REGISTRY defaults to "local".
#
# Usage: teamos/deploy/build-images.sh [release] [web|admin|backend ...]
#   teamos/deploy/build-images.sh                 all three, tagged dev
#   teamos/deploy/build-images.sh dev backend     only the backend image
set -euo pipefail

release=${1:-dev}
shift || true
images=("$@")
[ ${#images[@]} -gt 0 ] || images=(web admin backend)
registry=${TEAMOS_REGISTRY:-local}

cd "$(git rev-parse --show-toplevel)"
for image in "${images[@]}"; do
  case "$image" in
    web) dockerfile=apps/web/Dockerfile.web context=. ;;
    admin) dockerfile=apps/admin/Dockerfile.admin context=. ;;
    backend) dockerfile=apps/api/Dockerfile.api context=apps/api ;;
    *)
      echo "Unknown image \"$image\": use web, admin or backend." >&2
      exit 2
      ;;
  esac
  tag="$registry/teamos-$image:$release"
  echo "Building $tag from $dockerfile"
  docker build --file "$dockerfile" --tag "$tag" "$context"
done
