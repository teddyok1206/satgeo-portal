#!/bin/bash
# All writes are scoped to the dedicated prefix or local export staging files.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
unset PYTHONPATH PYTHONHOME PIP_TARGET PIP_PREFIX PIP_ROOT PIP_USER PYTHONUSERBASE
export PIP_CONFIG_FILE=/dev/null
export PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
fail() { echo "$1" >&2; exit 1; }
command -v conda >/dev/null || fail 'Miniforge의 conda 명령이 필요합니다.'
base="$(conda info --base)"
[[ "$base" == /* && -d "$base" ]] || fail 'Conda 기본 경로를 확인하세요.'
prefix="$base/envs/PORTAL"
python="$prefix/bin/python"
lock=environment/environment-osx-arm64.txt
requirements=environment/requirements-pip.txt
[[ "$(uname -sm)" == 'Darwin arm64' ]] || fail '현재 잠금 파일은 macOS arm64 전용입니다.'
[[ ! -L "$prefix" && ! -L .local && ! -L environment ]] || fail '환경 경로에 링크를 사용할 수 없습니다.'

require_new() {
  [[ ! -e "$prefix" ]] || fail '기존 PORTAL을 변경하지 않았습니다. 포털용인지 확인하고 ./setup.sh --use-existing 을 사용하세요.'
}
require_existing() {
  [[ -x "$python" && -f "$prefix/conda-meta/history" ]] || fail 'PORTAL 환경이 없습니다.'
}
check_runtime() {
  require_existing
  "$python" -I -B -m pip check
  "$python" -I -B - <<'PY'
import platform
import sys
from pathlib import Path

assert Path(sys.prefix).name == "PORTAL"
assert sys.version_info[:2] == (3, 12) and platform.machine() == "arm64"
import fastapi, httpx, jsonschema, markdown_it, numpy, PIL, playwright
import psutil, pydantic, pytest, uvicorn, yaml

print("PORTAL", platform.python_version(), platform.machine())
PY
  "$prefix/bin/ruff" --version
}
cleanup_export() {
  rm -f -- "$temp/environment-osx-arm64.txt" "$temp/requirements-pip.txt"
  rmdir "$temp"
}
export_builds() {
  require_existing
  mkdir -p .local
  temp="$(mktemp -d .local/export.XXXXXX)"
  trap cleanup_export EXIT
  conda list -p "$prefix" --explicit --md5 > "$temp/environment-osx-arm64.txt"
  "$python" -I scripts/pip_records.py "$temp"
}
case "${1:-}" in
  create)
    require_new
    conda env create --prefix "$prefix" --file environment/environment.yml
    check_runtime ;;
  update)
    require_existing
    [[ ! -e .local/service.json ]] || fail '먼저 이 포털의 실행 상태를 확인하세요.'
    conda install --prefix "$prefix" --file "$lock" --copy -y
    "$python" -I -m pip install --no-deps -r "$requirements"
    exec ./scripts/environment.sh verify ;;
  check) check_runtime ;;
  export)
    export_builds
    mv "$temp/environment-osx-arm64.txt" "$lock"
    mv "$temp/requirements-pip.txt" "$requirements" ;;
  verify)
    export_builds
    diff <(grep -v '^#' "$lock") <(grep -v '^#' "$temp/environment-osx-arm64.txt")
    diff "$requirements" "$temp/requirements-pip.txt"
    check_runtime ;;
  restore)
    require_new
    conda create --prefix "$prefix" --file "$lock" --copy -y
    "$python" -I -m pip install --no-deps -r "$requirements"
    exec ./scripts/environment.sh verify ;;
  *) echo 'Usage: scripts/environment.sh {create|update|check|export|restore|verify}'; exit 2 ;;
esac
