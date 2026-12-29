# 아키텍처

## 경계

포털은 로컬 파일을 읽는 FastAPI 앱과 React·TypeScript 화면으로 구성한다. Uvicorn은 127.0.0.1:18787에서만 요청을 받는다. 정적 빌드는 설치 시점에 만든다. 브라우저에서 실행 중인 포털은 CDN이나 원격 인증을 요구하지 않는다.

연구의 논리적 단위는 Project → Series → Experiment → Run이다. Dataset, Code, Configuration은 실행 근거이고, Metric과 Artifact는 결과다. Figure와 Report는 결과물의 용도를 구분한다. Manuscript, Presentation, Submission, Funded Project, System은 명시한 관계나 등록 자료로 연결한다. System은 별개의 연구 단위가 아니라 프로젝트가 구현한 앱을 포털에 연결한 것이다. 앱의 코드와 문서는 `projects/<id>/` 안에 두고, 앱 등록의 `project_id`로 소속을 밝힌다. 동일 프로젝트를 실험과 앱에서 함께 참조할 수 있다.

## 처리 흐름

1. `app/producer.py`가 명시한 신규 실험 또는 실행을 오프라인으로 만든다. `app/contract.py`가 CLI와 색인기 양쪽에서 [같은 규격](experiment-contract.md)을 검증한다.
2. `app/settings.py`가 설치 및 데이터 위치와 모드를 분리한다. `app/adapters.py`는 한정된 실험 폴더를 읽는다. 사용자가 별도로 신뢰한 [로컬 어댑터](project-adapters.md)는 기존 연구 기록을 보완한다.
3. `app/index.py`는 중복과 오류를 격리한다. `app/views.py`가 View와 신뢰한 모듈 선언을 입력에 연결하고 `app/relations.py`가 관계와 저장공간을 구성한다. 잠금과 원자적 교체로 모드·루트별 JSON 색인을 발행한다. 서버 시작 시 대조한 다음 `app/discovery.py`가 지정된 메타데이터를 감시한다. 파싱과 View 해석은 변경된 범위만 갱신하며 그래프와 JSON은 전체 단위로 발행한다. 열람 중 색인이 삭제되면 다음 요청에서 재구축한다.
4. `app/api.py`가 결과별 핸들을 색인에 대조한다. `app/artifacts.py`는 파일 버전과 링크, 크기, 형식을 다시 검사한다. 목록과 검색은 메모리에서 처리하고 원본은 미리보기를 열 때만 제한적으로 읽는다.
5. `web/src/app.tsx`가 주소 조각으로 페이지와 실행 선택을 복원한다. `web/src/module-api.ts`의 입력, 상태 및 이벤트 계약으로 등록 모듈을 배치한다. 렌더링 실패는 패널 단위로 처리한다. 설정은 연구 코드를 실행할 수 없다.
6. `app/registry.py`와 `app/monitor.py`는 실험 색인과 별도로 등록한 독립 서비스의 신원과 건강 상태를 확인한다. `app/service.py`의 로컬 CLI는 이 설치에서 시작한 포털만 제어한다.

## 조회 API

| GET 경로 | 반환 내용 |
| --- | --- |
| /api/health | 포털 ID와 VERSION |
| /api/catalog | indexed_at, projects, experiments, issues, graph, storage |
| /api/artifacts/{id} | 검증된 이미지 또는 제한된 text·rows와 truncated |
| /api/library/projects/{id} | 자료실의 파일 목록. 요청할 때만 읽고 색인에 넣지 않음 |
| /api/modules | 신뢰한 모듈의 선언, 버전, 입력·설정 |
| /api/services | applications, services, states. refresh=true로 재확인 |
| /api/services/{id}/verify | 단일 등록 대상의 새 상태 |
| /api/services/{id}/log | 승인된 로컬 이벤트 코드만 |

API의 실험 키는 project_id/experiment_id다. 파일 핸들은 경로와 파일 버전에 의존하므로 화면 선언에서는 안정적인 artifact_id를 사용한다. 클라이언트 계약은 web/src/model.ts, services.ts, module-api.ts를 기준으로 확인한다. 기존 `GET /api/catalog`는 완전한 결과를 유지한다. UI는 `X-Portal-Mode: summary`를 전송한다. 500개 실험 또는 1,000,000바이트를 넘으면 탐색용 요약을 받고 `/api/section`에서 활성 화면의 상세 자료를 요청한다. `/api/experiments`는 검색과 페이지 조회를 지원하며 한 번에 최대 100개를 반환한다. `files=true`로 파일 목록을 검색한다. 단일 실험은 `/api/experiments/{project}/{experiment}`에서 조회한다.

## 갱신과 제어

- `/api/index`에서 발행 시각과 상태를 확인한다. 변경이 감지되면 목록을 다시 읽는다. 비교와 상세 탭은 수동 적용을 제공한다. 같은 출처의 `POST /api/index/refresh`에 `X-Portal-Refresh: 1`을 넣으면 전체 색인을 예약한다.
- `app/lineage.py`는 [성과 원장](publications.md)을 프로젝트와 실행 범위의 식별자로 해석한다. `app/locations.py`는 장치의 과거 조사, 선택한 장치 연결과 데이터 위치를 분리한다.
- `app/control.py`에서 [관리 API](service-management.md)를 별도로 마운트한다. `app/management.py`가 승인된 실행 계획을 검증한다. `app/supervisor.py`의 분리된 프로세스는 소유권 기록으로 재연결한다. 선택적인 사용자 로그인 작업도 같은 승인과 잠금을 거친다.
- `app/extensions.py`와 `app/personal.py`는 각각 코드 신뢰와 개인 프로필 이식을 담당한다. 복원 대상에는 실행 권한과 로컬 인증 코드를 포함하지 않는다.
