# 0.2 개발 후보 검증 절차

검증한 지원 범위는 Apple Silicon macOS와 PORTAL Python 3.12다. 현재 사용자의 실제 연구 관련 결과와 캡처는 개인 설치에만 보관한다. 원격 CI는 수동 실행 방식이다.

| 명령 | 검증하는 범위 |
| --- | --- |
| `make check` | 빌드·Ruff·타입 주석·Prettier·TypeScript·규격·Python 및 웹 테스트·Git 경계·진단 |
| `./scripts/environment.sh verify` | 실제 Conda 빌드와 pip 기록, 의존성 무결성과 핵심 import |
| `./portal audit --tracked` | Git 인덱스와 이력의 경로, 파일 모드, 크기, 비밀 패턴 |
| `./portal browser-test` | 실행 중인 데모에서 Chrome으로 탐색·비교·시각화·서비스 회귀 확인 |
| `./portal live-test` | 식별한 포털만 한 번 재시작하고 격리 서비스의 충돌·지연·독립성·종료 검증 |
| `python -I scripts/workflow_check.py` | 포털 포트가 비어 있을 때 합성 프로젝트·자동 갱신·논문 연결과 실제 관리 프로세스 재연결을 Chrome으로 검증 |
| `python -I scripts/managed_check.py` | 임시 서비스의 신원·충돌·중복·예전 제어 요청·로그와 이력 확인 |
| `python -I scripts/managed_check.py --launchd` | 승인된 macOS GUI 사용자 세션에서 임시 에이전트 등록·자동 복구·일시 정지·해제 |
| `python -I scripts/extension_check.py` | 격리한 두 설치에서 개인 모듈, 5단계 설정, 경로 이동, 신뢰 재설정과 Chrome 패널 격리 |
| `python -I scripts/benchmark.py` | 작은 선언 100·1,000·10,000개의 전체·부분·무변경 확인과 응답 크기 |
| `python -I scripts/scale_browser.py` | 같은 규모에서 임시 포트와 실제 Chrome을 사용한 목록·필터·상세·비교·그래프 검증 |

Python 명령은 `conda activate PORTAL` 후 실행한다. UI 시험은 깨끗한 체크아웃에서 의존성을 설치하고 공통 모듈만으로 빌드한 뒤 수행한다. 전용 모듈 시험은 npm 오프라인 캐시가 필요하다. 임시 서비스와 launchd 시험은 운영 등록을 사용하지 않는다. 실제 장비의 승인, 실제 로그인과 전원 재기동, 외부 데이터의 읽기 성능, 다른 플랫폼의 설치는 별도로 검증해야 한다.

## 두 번째 수정 후보의 격리 검사

독립된 데모 복제본과 별도 HOME, TMPDIR, 사전 준비된 npm 캐시에서 수행한다. 운영 포털이나 기존 에이전트의 수명에 개입하지 않는다. `make check` 뒤에 다음을 실행한다.

```sh
python -IB scripts/isolated_check.py
python -IB scripts/rc2_browser.py
python -B -m pytest -v -s -W error tests
```

첫 검사는 동적 루프백 포트와 테스트 전용 진입점으로 기존 데모 일곱 그룹, 실험 생성과 자동 편입, 실제 합성 자식의 재연결·종료를 검사한다. 두 번째는 요약 경계와 인용 복구, 상태 표시와 합성 웹 셸을 검사한다. 실제 운영 앱의 선택적 브라우저 검사는 별개다.
