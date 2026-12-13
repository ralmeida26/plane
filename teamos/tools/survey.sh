#!/usr/bin/env bash
# Copyright (c) 2026-present Axxion and contributors
# SPDX-License-Identifier: AGPL-3.0-only
#
# Survey jobs from a terminal, with a person's Plane API key (Profile settings, API tokens):
#
#   export TEAMOS_API_KEY=...       # never stored in a file
#   teamos/tools/survey.sh pick    SRV-12 [surveyor@example.com]   # clock in (an admin of the project may name someone)
#   teamos/tools/survey.sh submit  SRV-12                          # clock out: assessment submitted
#   teamos/tools/survey.sh release SRV-12                          # clock out: back to the queue
#   teamos/tools/survey.sh show    SRV-12                          # state, surveyor, assignees, visits and their times
#
# TEAMOS_WORKSPACE (the workspace's slug, its address in the browser) and TEAMOS_URL (default http://localhost)
# choose where. The rules are the server's (apps/api/plane/teamos/surveys.py): this script only sends the request and
# prints the answer, or the reason it was refused. It replaces test-plane's plane-app/surveyor/survey.sh.
set -euo pipefail

TEAMOS_URL="${TEAMOS_URL:-http://localhost}"

die() { echo "survey.sh: $*" >&2; exit 1; }
usage() { sed -n '5,11p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

command -v curl >/dev/null || die "curl is not installed"
command -v jq >/dev/null || die "jq is not installed"

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT

# call METHOD PATH [JSON]: sets CODE and BODY. The key reaches curl through a config on a pipe, so it is never on a
# command line (where ps would show it).
call() {
  local method=$1 path=$2 data=${3:-}
  local args=(-sS -X "$method" -H "Accept: application/json" -o "$tmp" -w '%{http_code}')
  [[ -n $data ]] && args+=(-H "Content-Type: application/json" --data-binary "$data")
  CODE=$(curl -K <(printf 'header = "X-Api-Key: %s"\n' "$TEAMOS_API_KEY") "${args[@]}" "${TEAMOS_URL%/}$path") \
    || die "cannot reach $TEAMOS_URL"
  BODY=$(cat "$tmp")
}

# need WHAT: stop with the server's own reason unless the last call succeeded.
need() {
  [[ $CODE == 2* ]] && return 0
  local why
  why=$(jq -r 'if type == "object" then (.error // .detail // tostring) else tostring end' <<<"$BODY" 2>/dev/null || true)
  [[ $CODE == 401 ]] && why="${why:-not signed in}. Check TEAMOS_API_KEY"
  [[ $CODE == 429 ]] && why="${why:-too many calls}: wait a minute"
  die "$1: HTTP $CODE${why:+: $why}"
}

local_time() {  # ISO time -> local "YYYY-MM-DD HH:MM"
  [[ -z $1 || $1 == null ]] && { echo "-"; return; }
  local s; s=$(jq -rn --arg t "$1" '$t | sub("\\.[0-9]+"; "") | sub("\\+00:00$"; "Z") | fromdateiso8601')
  date -r "$s" '+%Y-%m-%d %H:%M' 2>/dev/null || date -d "@$s" '+%Y-%m-%d %H:%M'
}
hm() { printf '%dh %02dm' $(( $1 / 60 )) $(( $1 % 60 )); }

show() {
  jq -r '"\(.key)  \(.name)",
         "state: \(.state.name // "-")   surveyor: \(.surveyor.name // "-")   assignees: \([.assignees[].name] | join(", ") | if . == "" then "nobody" else . end)   start: \(.start_date // "-")   due: \(.target_date // "-")"' <<<"$1"
  local completed; completed=$(jq -r '.completed_at // ""' <<<"$1")
  [[ -n $completed ]] && echo "completed: $(local_time "$completed")"
  [[ $(jq '.visits | length' <<<"$1") -gt 0 ]] || { echo "no visits yet"; return 0; }
  local n who in out minutes how
  while IFS=$'\t' read -r n who in out minutes how; do
    printf 'visit %s  %s  in %s  out %s  %s%s\n' "$n" "$who" "$(local_time "$in")" "$(local_time "$out")" \
      "$([[ $minutes != null ]] && hm "$minutes" || echo open)" "$([[ $how == released ]] && echo " (released)" || true)"
  done < <(jq -r '.visits[] | [.number, (.surveyor.name // "?"), .started_at, (.ended_at // "null"), (.minutes // "null"), (.ended_how // "")] | @tsv' <<<"$1")
  echo "on survey: $(hm "$(jq '.minutes_on_survey' <<<"$1")")"
}

[[ $# -ge 1 ]] || usage
action=$1; shift
case "$action" in -h|--help|help) usage ;; esac
[[ -n ${TEAMOS_API_KEY:-} ]] || die "set TEAMOS_API_KEY to an API token (Plane: Profile settings, API tokens)"
[[ -n ${TEAMOS_WORKSPACE:-} ]] || die "set TEAMOS_WORKSPACE to the workspace's slug (its address in the browser)"
case "$action" in
  pick) [[ $# -eq 1 || $# -eq 2 ]] || usage ;;
  submit|release|show) [[ $# -eq 1 ]] || usage ;;
  *) die "unknown action '$action' (pick, submit, release, show)" ;;
esac
job=$(tr '[:lower:]' '[:upper:]' <<<"$1")
[[ $job =~ ^[A-Z0-9]+-[0-9]+$ ]] || die "'$1' is not a work item key such as SRV-12"
base="/api/teamos/workspaces/$TEAMOS_WORKSPACE/surveys/jobs/$job"

case "$action" in
  show)
    call GET "$base/"
    need "could not read $job"
    show "$BODY"
    ;;
  *)
    body='{}'
    [[ $action == pick && $# -eq 2 ]] && body=$(jq -nc --arg s "$2" '{surveyor: $s}')
    call POST "$base/$action/" "$body"
    need "$action $job"
    jq -r '.message' <<<"$BODY"
    ;;
esac
