#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
printf 'SATGEO Research Portal v%s' "$(cat VERSION)"
if [[ -d .git || -f .git ]] && revision="$(git --no-optional-locks rev-parse --short=12 HEAD 2>/dev/null)"; then
  printf ' (%s)' "$revision"
fi
printf '\n'
