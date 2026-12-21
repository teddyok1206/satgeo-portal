#!/bin/bash
# Bootstrap a new checkout without silently claiming an existing environment.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
existing=0
start=0
offline=0
configured=0
mode=(--demo)
npm_options=(--no-fund --no-audit --ignore-scripts --include=dev)
usage() {
  echo 'Usage: ./setup.sh [--use-existing] [--demo | --empty | --root PATH] [--offline] [--start]'
}
fail() { echo "$1" >&2; exit 1; }
while (( $# )); do
  case "$1" in
    --use-existing) existing=1 ;;
    --start) start=1 ;;
    --offline) offline=1; npm_options+=(--offline); export CONDA_OFFLINE=true ;;
    --demo|--empty|--root)
      (( ! configured )) || fail "초기 설정 모드를 하나만 선택하세요."
      configured=1
      mode=("$1")
      if [[ "$1" == --root ]]; then
        (( $# > 1 )) && [[ -n "$2" ]] || fail "--root 뒤에 연구 루트를 지정하세요."
        mode+=("$2")
        shift
      fi ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
  shift
done

[[ "$(uname -sm)" == 'Darwin arm64' ]] || fail '현재 배포 대상은 Apple Silicon macOS입니다.'
for cmd in git conda node npm; do
  command -v "$cmd" >/dev/null || fail "$cmd 명령을 찾을 수 없습니다."
done
node -e 'const [major,minor]=process.versions.node.split(".").map(Number);
  process.exit(process.arch==="arm64" && (major>22 || (major===22 && minor>=18)) ? 0 : 1)' ||
  fail 'arm64 Node.js 22.18 이상이 필요합니다. 24.x를 권장합니다.'
for path in .local .local/config .local/config/portal.yaml web web/dist web/node_modules; do
  [[ ! -L "$path" ]] || fail "설치 경로의 심볼릭 링크를 확인하세요."
done
if [[ -e .local/service.json ]]; then
  fail '실행 중인 포털 또는 이전 프로세스 기록이 있습니다. ./portal status를 확인하세요.'
fi
if [[ -n "${SATGEO_ROOT:-}" ]]; then
  (( ! configured )) || fail '명시적 모드와 SATGEO_ROOT를 동시에 지정할 수 없습니다.'
  mode=(--root "$SATGEO_ROOT")
fi
if (( existing )); then
  ./scripts/environment.sh check
else
  (( ! offline )) || fail '오프라인 설치에는 --use-existing과 준비된 PORTAL 환경이 필요합니다.'
  ./scripts/environment.sh restore
fi
if [[ -f .local/config/portal.yaml ]]; then
  echo '기존 개인 설정을 유지합니다.'
else
  ./portal configure "${mode[@]}"
fi
(
  cd web
  npm ci "${npm_options[@]}"
  npm run build
)
./portal doctor
./version.sh
if (( start )); then
  exec ./start.sh
fi
echo '설치 확인 완료 · ./start.sh 로 실행하세요.'
