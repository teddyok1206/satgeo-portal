# 업데이트와 이전 버전 사용

## 설치 유형 확인

[GUI Pass 01](baseline-gui-pass-01.md) 고정 복원본은 태그를 유지한다. 개인 진입점이 지문을 고정한 배포 폴더로 연결되는 경우 그 설치의 전환 도구와 복귀 기록을 사용한다. 해당 진입 폴더나 운영 배포 폴더에서 일반 업데이트를 실행하지 않는다. 아래 절차는 독립적으로 설치한 main용이다.

## 업데이트 확인

설치 폴더의 독립 Git 저장소에서만 실행한다. `origin`은 사용자가 신뢰하는 저장소여야 한다. 확인 명령은 해당 저장소의 `main`을 fetch하고 커밋과 변경 요약을 보여준다. 작업 파일, 패키지, 서버 상태는 변경하지 않는다. 포털 기동이나 탐색 중 자동 업데이트는 없다.

```sh
./version.sh
git status --short
./update.sh --check
git diff HEAD FETCH_HEAD -- CHANGELOG.md schemas environment web/package-lock.json
```

미커밋 변경, 불분명한 Git 루트, 다른 브랜치, 분기된 이력이 있으면 업데이트를 거부한다. 개인 설정과 파생물은 `.local/`에 둔다. 변경된 코드를 먼저 검토한다. 별도 사용자의 실험 원본이나 장비 운영 파일은 이 저장소의 관리 대상에 넣지 않는다.

## 적용

```sh
./portal stop
./update.sh --apply
./start.sh
```

GUI Pass 01부터 정상 종료를 기다린 실행기는 잠금을 유지한 채 종료한 포털과 정확히 일치하는 기록만 정리한다. 이전 버전에서 종료 후에도 설치가 차단되면 `./portal status`와 해당 포트의 소유자를 대조한다. 불명확한 기록을 지우거나 종료 검사를 우회하지 않는다. 기존 설치는 보존하고 [고정 기준선](baseline-gui-pass-01.md)을 별도 폴더에 복원한다.

Python 환경 정의가 달라지면 자동 갱신을 중단한다. 전용 환경의 용도와 잠금 변경을 확인하고, 이 환경을 공유하는 다른 체크아웃도 중지한 상태에서 `./update.sh --apply --update-environment`를 명시한다. 새 버전도 기존 환경의 패키지를 불필요하게 삭제하지 않는다. `./scripts/environment.sh verify`로 잠금과 현재 빌드가 일치하는지 확인한다.

업데이트는 다시 fetch한 시점의 `origin/main`으로만 fast-forward한다. 기존 개인 설정을 보존하고 웹을 재설치·빌드한다. 색인은 원본을 다시 읽어 재생성하고 진단한다. 포털, 수집기, 시뮬레이터를 자동으로 재기동하지 않는다. 오류가 나면 적용 시점에 따라 코드가 이미 새 커밋일 수 있다. 출력된 이전 커밋을 보관한다.

## 호환성과 이행

릴리스 버전은 [VERSION](../VERSION)을 기준으로 하며, [변경 기록](../CHANGELOG.md)에 지원 스키마와 이행 절차를 남긴다. 이번 버전에는 기존 원본을 변환하는 이행 단계가 없다. 기존 연구별 형식은 어댑터를 통해 읽는다. 지원하지 않는 형식이 있으면 자동 수정하지 않고 진단한다. 향후 호환성이 깨지는 변경은 새 버전의 안내에 따라 복사본에서 먼저 검증한다.

## 이전 버전 확인

기존 체크아웃을 보존하고, 업데이트 전에 기록한 커밋을 `PREVIOUS_COMMIT`에 지정한다. 다른 체크아웃에서 같은 포트를 사용 중이면 서버를 함께 실행하지 않는다.

```sh
git worktree add --detach ../satgeo-portal-previous "$PREVIOUS_COMMIT"
cd ../satgeo-portal-previous
./setup.sh --use-existing --demo
./scripts/environment.sh verify
./doctor.sh
./start.sh
```

위 절차는 현재 PORTAL이 이전 버전과 호환되는 경우에만 사용한다. 빌드가 다르면 별도 Miniforge 설치 또는 다른 머신에서 이전 잠금으로 새 PORTAL을 복원한다. 기존 환경을 삭제하거나 강제로 덮어쓰지 않는다. 데모가 정상일 때 필요한 연구 루트와 서비스 등록만 이전 버전의 규격에 맞게 지정한다. 최신 환경과 함께 쓰던 인덱스, 런타임 기록, 개인 설정 전체를 복사할 필요가 없다.

## 배포 전 확인

`make check`는 로컬 검증의 기본 명령이다. TypeScript는 strict 모드로 타입을 확인하며 Python은 Ruff의 형식·린트·함수 주석 규칙과 pytest를 적용한다. `make format`은 소스 파일을 변경하므로 개발 중에만 사용한다. [GitHub Actions](../.github/workflows/ci.yml)는 macOS 단일 작업으로 구성했다. Actions에서 사용자가 직접 실행하며, 실행 전 해당 계정의 사용량 한도를 확인한다. 원격으로 연구 데이터나 개인 설정을 보낼 필요가 없다.

`update.sh`는 태그와 개발 브랜치에서 main으로 자동 전환하지 않는다. [설치](installation.md)와 [전환 절차](migration.md)를 확인한다. 업데이트가 관리 중인 서비스의 실행 계약을 바꾸는지 확인하고 각 서비스의 소유권 기록을 보존한다.
