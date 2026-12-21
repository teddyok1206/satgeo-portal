#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./version.sh
./scripts/environment.sh check
./portal validate-view views/default.yaml
./portal validate-services
./portal doctor
