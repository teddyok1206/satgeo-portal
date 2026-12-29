# 독립 웹 앱과 프로세스 연결

운영자가 시스템이나 시뮬레이터의 독립 실행 방법과 공개 가능한 상태 조회 경로를 먼저 확인한다. 연구별 에이전트는 [시스템](../templates/registry/system.yaml) · [시뮬레이터](../templates/registry/simulation.yaml) · [비웹 프로세스](../templates/registry/service.yaml) 중 하나를 참고해 필요한 항목만 작성한다. 예제 주소는 가상이다. 실서비스를 시작하거나 포트를 바꾸지 않는다. 앱은 프로젝트의 구현물이므로 `project_id`에 소속 프로젝트를 적는다. 프로젝트가 아직 없으면 먼저 만든다.

1. `./portal validate-services templates/registry`로 형식을 확인한다. 실제 등록은 research 모드의 `.local/config/services/<id>.yaml`에서만 한다. 같은 ID와 포트를 중복 사용하지 않는다.
2. applications의 kind는 system 또는 simulation이다. 기본 웹 서비스의 service_id와 그 서비스의 application_id를 맞춘다. project_id와 experiment_keys로 증거가 있는 자료를 연결한다. 새 작업 산출물은 [실험 규격](experiment-contract.md)으로 별도 기록한다.
3. 서비스는 web, api, collector, engine, job 중에서 고른다. cwd와 documentation은 연구 루트의 상대경로다. environment는 표시용 이름이다. identity는 실행 파일과 진입 인자를 조합한다. Python은 entry_type을 module 또는 script로 지정할 수 있다. 포트 없는 작업은 해당 작업 폴더 안의 PID 파일을 지정한다.
4. 호스트는 로컬 IPv4 또는 localhost, URL은 등록한 포트의 루트 주소다. health.path는 /, /api/health, /health, /healthz, /status 중 읽기 안전한 GET만 허용한다. 필요하면 expected_status로 JSON의 status 값을 확인한다. jobs는 명시적 active_job_id를 읽는다. 확인할 근거가 없는 값은 미확인이다. [상태 판정](health-checks.md)을 참고한다.
5. 열기에는 open, 내부 표시에는 embed도 지정한다. 기존 앱이 자동 작업을 시작할 수 있으면 warning에 주의사항을 기재한다. 앱의 signals에 collector와 api 서비스 ID를 같이 지정하면 관측 및 분석 상태를 나누어 표시한다. 분석 경과 시간으로 수집 장애를 판단하지 않는다.
6. `./portal validate-services`로 모든 파일을 대조한 뒤 포털만 다시 시작한다. 등록 오류가 있으면 서비스 조회를 보류하고 실험 화면은 유지한다. Settings에서 조회 주기를 정한다. 수동 모드에서도 처음 열 때 등록 정보를 가져온다.

iframe은 명시적인 선택 후에만 열리고 기존 앱의 정책을 보존한다. 열기와 새로고침 직전에 PID와 프로세스 생성 시각을 다시 대조한다. 인증, 쿠키, WebSocket 또는 프레임 정책 문제는 원래 앱의 새 탭에서 확인한다. 긴 작업은 독립 탭을 권장한다.

기존 권한 목록에는 observe만 허용한다. 직접 제어할 서비스에는 [별도 실행 정책과 운영자 승인](service-management.md)이 필요하다. 웹에서 임의 명령·로그 경로·연구 작업을 제출할 수 없다. logs는 승인된 `.local/service-logs/<id>.txt`의 마지막 20개 이벤트 코드만 지원한다. 파일 전체가 64 KiB 이하여야 한다. 예시는 `2026-01-01T10:00:00Z INFO READY`다. 원문 운영 로그와 비밀값을 이곳에 복사하지 않는다.
