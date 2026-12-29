# SATGEO Research Portal

실험 기록과 기존 연구 앱을 한 화면에서 탐색하는 로컬 포털이다. 프로젝트가 보관하는 파일을 읽고 검색 가능한 색인을 다시 만든다. 연구 코드는 포털 없이 실행하고 결과를 보존할 수 있다.

프로젝트의 [논문 초안](docs/project-frame.md)은 `frame.md` 한 파일로 유지한다. 프로젝트 화면에서 같은 원고를 열고 변경 내용을 확인한다. 연구 에이전트가 실험 기록과 원고를 갱신하는 절차는 [시작 안내](docs/agent-quickstart.md)를 따른다.

논문과 데이터시트는 프로젝트의 `literature/`와 `datasheets/`에 모은다. 프로젝트 화면의 [자료실](docs/project-library.md)에서 찾아 Mac의 기본 앱으로 연다.

## 일상용 기준선 · GUI Pass 01

[고정 기준과 복원 절차](docs/baseline-gui-pass-01.md) · [설치](docs/installation.md) · [업데이트와 복귀](docs/updating.md)

`baseline/gui-pass-01`은 2026-12-22에 채택한 개발 기준이다. 정식 출시 승격과 개인 서비스 권한 변경은 포함하지 않는다. 개인 실행기를 쓰는 설치에서는 `./start.sh`로 열고 설정의 빌드 표시를 확인한다. 새 복제본은 합성 자료로 시작한다.

실험 목록에서 분석 탭으로 이동하거나 그림·보고서를 열어 서로 다른 결과를 비교한다. 새 자료는 [에이전트 지침](docs/agent-prompt.md)과 [지도·시계열·PSF·그래프·영상 예제](docs/science-modules.md)를 따른다. 과거 독립 뷰어는 [로컬 등록](docs/daily.md)으로 원본을 유지하면서 실험 안에서 열 수 있다.

기준 버전과 실행 중인 빌드는 다를 수 있다. 설정에서 커밋과 프로필을 함께 확인한다.
[일상용 조회 방식](docs/daily.md)과 [모션 규칙](docs/motion-system.md)은 로컬 통합에서 함께 적용된다.
신규 연구의 생성·검증은 쓰기 권한을 별도 검증한 설치에서만 수행한다.

## 0.2.0-rc.2 수정 후보

처음 발번하는 기존 프로젝트는 [과거 번호와 예약 원장](docs/agent-workflow.md)을 확인한다. 작업 수를 보고하는 서비스에서 종료를 위임하려면 [접수 차단 계약](docs/service-management.md)이 필요하다. 재심이 끝나기 전에는 독립 설치와 합성 자료로 검증한다.

이미 설치했다면 [전환 안내](docs/migration.md)를 먼저 확인한다. 처음 보는 연구자는 데모에서 두 실행을 비교하고 [연구 계보](http://127.0.0.1:18787/#/outputs)에서 같은 그림을 인용한 발표와 논문을 열어볼 수 있다.

- 연구 에이전트에게 [공통 프롬프트](docs/agent-prompt.md)와 [실행 예제](docs/agent-examples.md)를 전달한다. 새 실험은 `allocate-experiment`로 생성하고 결과를 선언하면 포털이 변경을 확인한다.
- [자동 감지](docs/discovery.md)가 실험·실행·화면 설정과 선언된 산출물을 확인한다. 비교 중에는 알림을 선택해 반영한다. [성과 원장](docs/publications.md)은 결과 ID를 인용해 논문과 발표에서 입력까지 역추적한다.
- 시스템과 시뮬레이터는 기본적으로 조회만 한다. 소유자가 [관리 정책](docs/service-management.md)을 명시하고 승인한 서비스만 시작하거나 정상 종료할 수 있다.
- 개인 모듈은 출처를 검토하고 고정한 후 빌드한다. 설치를 옮기기 전에 [개인 프로필 보존과 복원](docs/personal-recovery.md)을 확인한다.

## 설치와 시작

현재 검증 대상은 Apple Silicon macOS, Miniforge, arm64 Node.js 22.18 이상, Git이다. 새 체크아웃에서 다음을 실행한다.

```sh
./setup.sh
./start.sh
```

[포털 열기](http://127.0.0.1:18787/) · [설치 안내](docs/installation.md) · [문제 해결](docs/troubleshooting.md)

기존 PORTAL 환경은 설치기가 자동으로 변경하지 않는다. 이미 포털용으로 준비한 경우 `./setup.sh --use-existing`으로 검사한다. 첫 실행은 합성 데이터만 담은 데모다. 두 실험의 [비교](http://127.0.0.1:18787/#/compare?a=demo/DEMO-001&b=demo/DEMO-002)나 [실행별 그림과 지표](http://127.0.0.1:18787/#/experiments/demo/DEMO-002?run=r02&tab=view:curves)를 열어 본다.

## 내 연구 연결

새 설치에서 `./setup.sh --root "$RESEARCH_ROOT"`를 쓰거나 [개인 설정](docs/configuration.md)을 작성한다. 임시 실행은 중지 상태에서 `SATGEO_ROOT="$RESEARCH_ROOT" ./start.sh`로 시작한다. 이 경우 지정된 루트 아래 공통 규격의 실험만 읽는다. 연구 디렉터리는 포털과 별도로 보관한다. 포털 폴더에 연구 자료를 넣지 않는다.

- **실험**에서 프로젝트·시리즈·상태별로 검색한다. 실행을 선택하고 지표, 설정, 그림, 표와 보고서를 비교한다. ⌘K 또는 Ctrl+K로 프로젝트와 실험을 바로 연다.
- **프로젝트**에서 연구 개요, 기획, 자료실, 논문 초안과 연결된 앱을 본다. 연구 질문, 문헌, 원고, 실험 기록과 앱 코드는 모두 프로젝트가 소유한다.
- **시스템과 시뮬레이션**은 프로젝트가 구현한 앱을 포털에 [연결한 진입점](docs/service-integration.md)이다. 원본 화면의 동작은 실제 운영에 영향을 줄 수 있다. 조회만 필요하면 서비스 화면을 이용한다.
- **연구 그래프와 저장공간**에서 논리적 관계와 물리적 경로를 구분해 탐색한다. 연구 성과에서 근거가 있는 원본 실험을 추적한다.

| 목적 | 명령 |
| --- | --- |
| 기동·확인·종료 | `./portal start` · `./portal status` · `./portal stop` |
| 결과 변경 반영 | 기본 자동 감지 · 수동 전체 갱신은 `./portal reindex` |
| 선언과 설정 확인 | `./portal validate templates/full` · `./portal validate-view views/default.yaml` · `./portal validate-services templates/registry` |
| 개인 자산 확인 | `./portal personal-check` · 실제 내보내기는 [안내](docs/personal-recovery.md) 참고 |
| 모듈·최종 구성 확인 | `./portal modules` · `./portal inspect-view demo/DEMO-002 --run r02` |
| 버전·진단·환경 기록 | `./version.sh` · `./doctor.sh` · `./portal export-environment` |
| 검증 | `./portal test` · `make check` · 실행 중 `./portal browser-test` |
| 업데이트 조회 | `./update.sh --check` · [적용과 복귀](docs/updating.md) |

## 개발 및 운영 문서

- [연구 에이전트 요약](docs/agent-quickstart.md) · [실험 규격](docs/experiment-contract.md) · [생성 및 등록](docs/agent-integration.md) · [자료실](docs/project-library.md)
- [아키텍처](docs/architecture.md) · [기존 자료 연동](docs/project-adapters.md) · [저장공간](docs/storage-integration.md)
- [화면 설정](docs/view-configuration.md) · [모듈 개발](docs/module-development.md) · [디자인](docs/design-system.md)
- [상태 확인](docs/health-checks.md) · [로컬 데이터와 보안](docs/security.md) · [환경 복원](environment/README.md)
- [구현 및 검증](docs/implementation-report.md) · [인계](docs/handoff.md) · [릴리스 기록](CHANGELOG.md)

라이선스는 [MIT](LICENSE)다. 저장소에는 범용 코드와 합성 예제만 포함한다.
