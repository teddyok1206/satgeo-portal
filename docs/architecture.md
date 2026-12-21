# 아키텍처

## 경계

포털은 로컬 파일을 읽는 FastAPI 앱과 React·TypeScript 화면으로 구성한다. Uvicorn은 127.0.0.1:18787에서만 요청을 받는다. 정적 빌드는 설치 시점에 만든다. 브라우저에서 실행 중인 포털은 CDN이나 원격 인증을 요구하지 않는다.

연구의 논리적 단위는 Project → Series → Experiment → Run이다. Dataset, Code, Configuration은 실행 근거이고, Metric과 Artifact는 결과다. Figure와 Report는 결과물의 용도를 구분한다. Manuscript, Presentation, Submission, Funded Project, System은 명시한 관계나 등록 자료로 연결한다. 동일 프로젝트를 실험과 독립 앱에서 함께 참조할 수 있다.

## 처리 흐름

1. `app/producer.py`가 명시한 신규 실험 또는 실행을 오프라인으로 만든다. `app/contract.py`가 CLI와 색인기 양쪽에서 [같은 규격](experiment-contract.md)을 검증한다.
2. `app/settings.py`가 설치 및 데이터 위치와 모드를 분리한다. `app/adapters.py`는 한정된 실험 폴더를 읽는다. 사용자가 별도로 신뢰한 [로컬 어댑터](project-adapters.md)는 기존 연구 기록을 보완한다.
3. `app/index.py`는 중복과 오류를 격리한다. `app/views.py`가 View와 신뢰한 모듈 선언을 입력에 연결하고 `app/relations.py`가 관계와 저장공간을 구성한다. 잠금과 원자적 교체로 모드·루트별 JSON 색인을 발행한다. 시작·재색인 때 갱신한다. 열람 중 색인이 삭제되면 다음 요청에서 재구축한다.
4. `app/api.py`가 결과별 핸들을 색인에 대조한다. `app/artifacts.py`는 파일 버전과 링크, 크기, 형식을 다시 검사한다. 목록과 검색은 메모리에서 처리하고 원본은 미리보기를 열 때만 제한적으로 읽는다.
5. `web/src/app.tsx`가 주소 조각으로 페이지와 실행 선택을 복원한다. `web/src/module-api.ts`의 입력, 상태 및 이벤트 계약으로 등록 모듈을 배치한다. 렌더링 실패는 패널 단위로 처리한다. 설정은 연구 코드를 실행할 수 없다.
6. `app/registry.py`와 `app/monitor.py`는 실험 색인과 별도로 등록한 독립 서비스의 신원과 건강 상태를 확인한다. `app/service.py`의 로컬 CLI는 이 설치에서 시작한 포털만 제어한다.

## 조회 API

| GET 경로 | 반환 내용 |
| --- | --- |
| /api/health | 포털 ID와 VERSION |
| /api/catalog | indexed_at, projects, experiments, issues, graph, storage |
| /api/artifacts/{id} | 검증된 이미지 또는 제한된 text·rows와 truncated |
| /api/modules | 신뢰한 모듈의 선언, 버전, 입력·설정 |
| /api/services | applications, services, states. refresh=true로 재확인 |
| /api/services/{id}/verify | 단일 등록 대상의 새 상태 |
| /api/services/{id}/log | 승인된 로컬 이벤트 코드만 |

API의 실험 키는 project_id/experiment_id다. 파일 핸들은 경로와 파일 버전에 의존하므로 화면 선언에서는 안정적인 artifact_id를 사용한다. 클라이언트 계약은 web/src/model.ts, services.ts, module-api.ts를 기준으로 확인한다. 현재 카탈로그는 한 번에 전달한다. 큰 연구실 규모에서 전송과 그래프 렌더링이 병목이 되면 페이지 단위 조회와 부분 색인을 도입할 수 있다.
