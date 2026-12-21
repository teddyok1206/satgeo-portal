# PORTAL 실행 환경

기본 위치는 현재 `conda info --base` 아래의 `envs/PORTAL`이다. 설치와 검증 명령은 저장소 루트에서 실행한다. 이 버전은 Apple Silicon용 macOS, Python 3.12와 로컬 Conda 설치를 지원한다. 웹 빌드에는 arm64 Node.js 22.18 이상이 필요하며 24.x를 권장한다.

| 파일 | 역할 |
| --- | --- |
| [environment.yml](environment.yml) | Conda의 Python과 pip, 직접 사용하는 Python 패키지 목록 |
| [environment-osx-arm64.txt](environment-osx-arm64.txt) | conda-forge의 osx-arm64 및 noarch 패키지 빌드와 체크섬 |
| [requirements-pip.txt](requirements-pip.txt) | Conda 패키지를 제외한 Python 배포본의 고정 버전과 전이 의존성 |
| [웹 잠금 파일](../web/package-lock.json) | 로컬 웹 빌드에 필요한 npm 패키지 버전 및 무결성 정보 |

포털 서버와 색인은 FastAPI, Uvicorn, Pydantic, YAML, JSON Schema, psutil, HTTPX, Pillow 등을 쓴다. HTTPX는 독립 앱의 등록된 상태 확인에도 필요하다. pytest, Ruff, Playwright는 테스트와 개발용으로 같은 전용 환경에 둔다. 브라우저 검증에는 별도로 설치된 Google Chrome을 사용한다. 실험을 생성한 연구 환경이나 시뮬레이션 엔진을 가져오지 않는다.

## 명령

| 명령 | 동작 |
| --- | --- |
| `./scripts/environment.sh restore` | 새 PORTAL에서 Conda explicit 잠금과 pip 목록을 복원하고 검증한다. 기본 설치 경로다. |
| `./scripts/environment.sh create` | 새 PORTAL에 직접 의존성 정의를 풀어 설치한다. 의존성 갱신을 검토할 때 사용한다. |
| `./scripts/environment.sh check` | 기존 환경의 Python 버전, 아키텍처, 패키지 의존성 및 import를 검사한다. |
| `./scripts/environment.sh verify` | 기존 환경과 두 잠금 파일을 비교하고 check를 수행한다. |
| `./scripts/environment.sh update` | 포털이 중지된 상태에서 용도를 확인한 PORTAL을 명시적으로 갱신한다. 명시된 Conda 빌드와 pip 버전을 적용하고 verify를 실행한다. 잠금 외 추가 패키지는 임의 삭제하지 않으며 불일치하면 실패한다. |
| `./portal export-environment` | 현재 환경을 검사하고 두 잠금 파일을 갱신한다. 유지보수자가 의도한 변경에만 사용한다. |

`restore`와 `create`는 동일 이름의 기존 경로를 교체하지 않는다. 포털 전용으로 이미 만든 환경은 `./setup.sh --use-existing`으로 검사하고 재사용한다. 다른 용도의 환경이면 작업을 중단하고 별도 Miniforge 설치를 준비한다. 새 설치에 실패했을 때 스크립트가 환경을 삭제하지 않으므로 재시도 전에 실패 단계와 남아 있는 환경을 먼저 확인한다.

`verify`는 현재 설치의 빌드와 버전 대조다. 실제 배포 복원성 시험은 기존 PORTAL이 없는 별도 머신 또는 일회용 CI에서 `restore`부터 수행한다. 잠금에 기록된 패키지를 배포처에서 받을 수 있어야 한다. pip 목록은 버전을 고정하며 개별 wheel 해시까지 보관하지 않는다.

내보내기 전에 전용 환경에 연구별 패키지가 없는지 확인한다. 개인 채널 주소, 인증정보 또는 로컬 경로가 들어간 잠금 파일은 커밋하지 않는다. 변경 차이를 검토하고 `make check`로 예제와 웹 빌드를 함께 확인한다.

## 추가 정적 검사

런타임 잠금과 분리된 `requirements-dev.txt`는 PORTAL Python 3.12 위에 만든 임시 가상환경에서만 사용한다. 설치 루트에서 다음과 같이 검사한다.

```bash
CHECK=$(mktemp -d)
"$(conda info --base)/envs/PORTAL/bin/python" -I -m venv --system-site-packages "$CHECK"
"$CHECK/bin/python" -m pip install --only-binary=:all: -r environment/requirements-dev.txt
"$CHECK/bin/mypy" --ignore-missing-imports app main.py
```

macOS에서 psutil 7.2.2는 한 프로세스가 오래 살아 있는 동안 시스템 시계가 조정되면 표시용 시작 시각도 바꾼다. 이 버전에서만 PID 재사용 검사와 같은 커널 시작 시각을 저장 기록과 대조한다. 다른 버전은 공개 API를 사용한다. 버전을 올릴 때 `tests/test_operational_resilience.py`의 시계 보정과 이전 PID 기록 거부 사례를 새 버전에서 재검증한다. 시각 비교에 임의의 허용 오차를 더하지 않는다.
