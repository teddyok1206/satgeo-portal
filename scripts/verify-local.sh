#!/bin/bash
# The live test restarts only the identified portal. It never signals research services.
set -euo pipefail
cd "$(dirname "$0")/.."
failed=0
./portal doctor || failed=1
if ! ./portal status; then ./start.sh; fi
./portal live-test || failed=1
./portal status
./portal browser-test "$@" || failed=1
exit "$failed"
