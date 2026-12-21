#!/bin/bash
# Fetch on request. Never discard local edits or touch another checkout.
set -euo pipefail
cd "$(dirname "$0")"
fail() { echo "$1" >&2; exit 1; }
apply=0
environment=0
case "${1:---check}" in
  --check) (( $# <= 1 )) || fail '확인에는 다른 옵션을 함께 사용할 수 없습니다.' ;;
  --apply)
    apply=1
    if [[ "${2:-}" == --update-environment ]]; then
      environment=1
    elif (( $# > 1 )); then
      fail '환경을 변경하려면 --update-environment를 명시하세요.'
    fi
    (( $# <= 2 )) || fail '옵션을 확인하세요.' ;;
  *) echo 'Usage: ./update.sh [--check | --apply [--update-environment]]'; exit 2 ;;
esac

[[ -d .git || -f .git ]] || fail '독립 Git 체크아웃에서 실행하세요.'
[[ "$(git rev-parse --show-toplevel)" == "$(pwd -P)" ]] || fail 'Git 루트가 다릅니다.'
[[ "$(git symbolic-ref --quiet --short HEAD)" == main ]] || fail 'main 브랜치에서 실행하세요.'
git remote get-url origin >/dev/null 2>&1 || fail '등록된 origin이 없습니다.'
./version.sh
changes="$(git --no-optional-locks status --porcelain --untracked-files=normal)"
[[ -z "$changes" ]] || fail '커밋하지 않은 변경이 있습니다. 현재 작업을 먼저 보존하세요.'
old="$(git rev-parse HEAD)"
git fetch --quiet --no-tags --no-recurse-submodules origin refs/heads/main
new="$(git rev-parse --verify 'FETCH_HEAD^{commit}')"
if [[ "$old" == "$new" ]]; then echo '이미 최신 버전입니다.'; exit 0; fi
git merge-base --is-ancestor "$old" "$new" || fail 'Fast-forward가 불가능합니다. 이력 차이를 검토하세요.'
# An ignored local file must never become a release asset.
reserved="$(git ls-tree -r --name-only "$new" -- .local registry view-snapshots service-logs views/projects web/dist web/node_modules web/src/.registered web/src/registry.generated.ts config/portal.yaml config/services.yaml config/storage.yaml .env)"
[[ -z "$reserved" ]] || fail '대상 버전에 개인 설정 또는 생성물 경로가 포함되어 있습니다.'
printf '현재 %s\n대상 %s\n' "$old" "$new"
git diff --stat "$old" "$new"
needs_env=0
if ! git diff --quiet "$old" "$new" -- environment/environment.yml environment/environment-osx-arm64.txt environment/requirements-pip.txt; then
  needs_env=1
  echo 'Python 의존성 변경 · 적용에는 --apply --update-environment가 필요합니다.'
fi
if ! git diff --quiet "$old" "$new" -- web/package.json web/package-lock.json; then
  echo '웹 의존성 변경 · 적용 시 잠금 파일을 사용해 다시 설치합니다.'
fi
if ! git diff --quiet "$old" "$new" -- schemas; then
  echo '스키마 변경 · 적용 전에 CHANGELOG.md와 새 버전의 이행 절차를 확인하세요.'
fi
if (( ! apply )); then echo '확인만 마쳤습니다. 적용하려면 --apply를 지정하세요.'; exit 0; fi
(( ! needs_env || environment )) || fail '환경 변경을 승인하지 않아 적용을 중단합니다.'
[[ ! -e .local/service.json ]] || fail '이 체크아웃의 포털 상태를 확인하고 먼저 종료하세요.'
[[ -z "${SATGEO_ROOT:-}" ]] || fail '업데이트 중에는 일시적인 SATGEO_ROOT 지정을 해제하세요.'
[[ "$(git rev-parse HEAD)" == "$old" ]] || fail '확인 도중 현재 커밋이 바뀌었습니다.'
changes="$(git --no-optional-locks status --porcelain --untracked-files=normal)"
[[ -z "$changes" ]] || fail '확인 도중 작업 파일이 바뀌었습니다.'
git merge --ff-only --no-overwrite-ignore --no-edit "$new"
trap 'echo "적용 후 검증 실패 · 이전 커밋 $old · docs/updating.md를 확인하세요." >&2' ERR
if (( needs_env )); then ./scripts/environment.sh update; fi
./setup.sh --use-existing
./portal reindex
./doctor.sh
echo '업데이트 완료 · 기존 앱은 그대로 두었습니다. ./start.sh 로 포털을 실행하세요.'
