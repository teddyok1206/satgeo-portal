# 실험 파일 규격 1.0

실험은 질문과 설계를 나타낸다. 같은 질문을 반복 실행할 때는 한 실험 아래에 새 실행을 추가한다. 질문이나 판정 기준이 바뀌면 새 실험 ID를 발급하고 이전 실험과의 관계를 남긴다. 기존 연구의 고유 ID, 원장, 전용 뷰어 번호는 각 연구에서 계속 관리한다.

## 최소 기록

`projects/<project_id>/experiments/<folder>/experiment.yaml`을 UTF-8로 저장한다. 폴더 이름은 표시 제목과 별개다. 새 이름에는 `DEMO-001_sample-check`처럼 ID와 설명을 쓰는 것을 권장한다. 필요할 때만 `runs/<run_id>/run.yaml`과 결과 파일을 만든다.

```yaml
schema_version: "1.0"
project_id: demo
series_id: DEMO
experiment_id: DEMO-001
title: 작은 표본으로 집계 방식을 비교한다
status: planned
```

실행의 필수 필드는 `schema_version`, `experiment_id`, `run_id`, `status`다. 아래는 `runs/r01/run.yaml`에서 한 지표를 직접 기록한 가상 예시다.

```yaml
schema_version: "1.0"
experiment_id: DEMO-001
run_id: r01
status: completed
metrics:
  samples:
    value: 2
    unit: count
```

- `project_id`는 영문 소문자·숫자·하이픈으로 쓴다. 시리즈·실험·실행 ID는 영숫자로 시작하고 영숫자·밑줄·하이픈을 쓴다. 번호는 문자열로 보존한다.
- 실험 키는 프로젝트 ID와 실험 ID의 쌍이다. 실행 키는 여기에 실행 ID를 더한다. 실험 ID는 같은 프로젝트의 다른 시리즈에도 재사용하지 않는다. 실행 폴더명은 실행 ID와 같아야 한다.
- 상태는 `planned`, `running`, `partial`, `completed`, `failed`, `interrupted`, `unknown`, `paused`, `cancelled`, `archived` 중 하나다. 실험의 상태와 최근 실행의 상태는 독립적이다. 실패와 중단 기록은 유지한다.
- `completed` 실행은 비어 있지 않은 지표 객체 또는 실제로 존재하는 비어 있지 않은 결과 파일을 요구한다. 실험 자체에는 완료한 하위 실행도 근거가 될 수 있다. 이는 파일 수준의 최소 검증이다. 연구별 분모, 제외 기준, 판정, 품질 검증은 생산자가 확인한다.
- 날짜는 `YYYY-MM-DD` 또는 시간대가 포함된 `2026-12-01T00:00:00Z` 형식을 사용한다. 확인되지 않은 값은 생략한다.

## 선택 필드

| 범위 | 필드와 의미 |
| --- | --- |
| 목적과 판정 | `objective`, `hypothesis`, `method`, `interpretation`, `limitations`, `next_steps` 문자열 |
| 시간과 코드 | `created_at`, `updated_at`, `code_version`, `git_commit`, `environment`, `execution_command` 문자열. `working_tree_dirty`는 확인한 경우에만 불리언으로 기록한다. 명령은 기록만 하고 포털이 실행하지 않는다. |
| 입력과 관계 | `datasets`, `parent_experiments`, `related_publications`, `related_funded_projects` 문자열 배열. 부모는 같은 프로젝트의 실험 ID다. |
| 설정 | 비교할 `parameters`와 전체 공개 가능 `configuration` 객체. `configuration` 대신 `config_file: config.yaml` 또는 `config.yml`을 쓸 수 있다. |
| 결과 | `metrics` 객체 또는 `metrics_file: metrics.json`, `artifacts` 배열. 파일은 선언한 YAML과 같은 디렉터리에서 찾는다. |
| 기타 관계 | `relations` 배열에 `type`, `target_kind`, `target_id`를 기록한다. 기존 원장 등 확인된 근거가 있는 경우만 쓴다. |

설정 파일과 지표 파일은 각각 단일 객체를 담는다. 직접 값과 파일 참조를 같은 항목에 중복하지 않는다. 지표별 `value`는 유한한 수다. `unit`, `condition`, `direction`을 추가하면 정량 비교에 사용할 수 있다. 조건은 표본·데이터 버전·분모·제외 기준·평가 방식이 달라질 때 구분되는 문자열로 기록한다. 같은 지표 이름과 동일한 단위, 평가 조건, 최적화 방향(`min` 또는 `max`)이 모두 확인될 때만 개선과 악화를 판정한다.

```json
{
  "mae": {
    "value": 1.5, "unit": "m",
    "condition": "synthetic-points-v1 / both samples / no missing values",
    "direction": "min"
  }
}
```

```yaml
config_file: config.yaml
metrics_file: metrics.json
artifacts:
  - path: errors.csv
    artifact_id: errors
    title: 표본별 절대 오차
    kind: table
relations:
  - type: compares_with
    target_kind: experiment
    target_id: DEMO-001
```

결과는 선언을 담은 파일이 있는 폴더의 하위 상대경로로 지정한다. 실험 공통 보고서는 `experiment.yaml`에, 실행별 그림·표는 해당 `run.yaml`에 둔다. `kind`는 `figure`, `table`, `report`, `output`, `manuscript`, `presentation`, `submission`, `poster` 중 하나다. 그림이나 논문이 파생된 실행과 연결되도록 원래 실행 ID와 경로를 유지한다.

관계의 출발점은 선언한 연구 기록이다. 대상은 프로젝트, 시리즈, 실험, 실행, 데이터셋, 코드, 설정, 지표, 산출물·그림·보고서, 원고·발표·제출, 공식 과제와 운영 시스템을 구별한다. 허용 관계와 대상 이름은 [스키마의 relation 정의](../schemas/experiment.schema.json)에 있다. 성과 기록은 프로젝트의 `publications.yaml`에서 `experiment_id`, `run_id`, `artifact_id`를 인용한다. [예제](../demo/projects/demo/publications.yaml)를 참고한다.

## 결과 형식과 미리보기

| 형식 | 기본 지원 수준 |
| --- | --- |
| Markdown, 일반 텍스트, HTML | 텍스트 미리보기와 Markdown 본문 보기. HTML 스크립트를 실행하지 않는다. |
| JSON, YAML, GeoJSON | 작은 문서는 텍스트로 표시한다. 과학 모듈은 검증된 JSON을 8 MiB까지 읽는다. |
| CSV | 행 수와 읽기 크기를 제한한 표 미리보기, 검색·정렬과 시계열 모듈 |
| PNG, JPEG, SVG | 이미지 미리보기. SVG는 정적인 요소만 허용한다. |
| MP4 | 기본 목록은 메타데이터, `video-player`는 동일 출처의 범위 요청으로 재생한다. [입력과 동기화](science-modules.md)를 확인한다. |
| PDF, TIFF·GeoTIFF, NetCDF, HDF5, NumPy, MATLAB MAT | 메타데이터만 제공한다. 원본은 연구별 도구에서 직접 연다. |

크기 제한을 넘거나 안전하게 해석할 수 없는 파일은 미리보기가 제한된다. 연구 전용 대화형 뷰어 연결과 개별 파일 미리보기는 독립적이다.

## 검증과 호환성

[JSON Schema 2020-12](../schemas/experiment.schema.json) 하나가 실험과 실행의 공통 구조를 정의한다. `run_id` 유무로 문서 종류를 구분하고 파서에서 실제 파일명과 대조한다. `./portal validate`와 색인기는 모두 `app.contract.load_experiment`를 사용한다. 파일 유무, 경로, 상태 근거, 상위 ID는 파서가 추가 검사한다. 오류가 있는 실험은 기록을 정정한 후 다시 색인한다.

- YAML은 단일 문서, 문자열 키, JSON과 호환되는 값만 쓴다. 앵커, 별칭, 태그, 중복 키, 무한대·NaN을 거부한다. `yes`, `on`, 앞에 0이 붙는 번호, 큰 정수 같은 식별자는 따옴표로 감싼다. 정수의 절댓값은 2⁵³ 미만으로 제한한다.
- 선언·설정·지표 파일은 각각 최대 512 KiB, 중첩 깊이는 최대 32다. YAML은 30,000개 노드 이내다. 큰 표와 이미지는 `artifacts`로 참조한다. 한 선언에 최대 512개까지 등록한다.
- 파일 경로에 URL·절대경로·상위 이동·숨김 경로·심볼릭 링크를 사용하지 않는다. 자격 증명, 원문 로그, 민감한 설정 또는 원자료를 결과로 등록하지 않는다. 필요한 공개용 요약만 기록한다.
- 버전 `"1.0"`에서 알려지지 않은 추가 필드는 보존할 수 있다. `runs`는 파서가 채우므로 입력할 수 없다. 필수 항목 또는 기존 뜻을 바꾸면 주 버전을 올린다. 새 버전은 검증기와 어댑터가 명시적으로 지원할 때까지 거부한다. 기존 원본은 자동 변환하지 않는다.

[최소 실험](../templates/minimal/experiment.yaml) · [실행 템플릿](../templates/run/run.yaml) · [전체 예제](../templates/full/experiment.yaml) · [지표 파일](../templates/full/runs/r01/metrics.json) · [생성·등록 절차](agent-integration.md)

## 파일과 View 연결

artifact_id는 선택 필드이며 한 선언 안에서 대소문자를 무시하고 고유해야 한다. View에서 `artifact://errors`처럼 연결한다. 재색인 가능한 파일 핸들과 생산자가 부여한 ID는 별개다. CSV와 텍스트는 192 KiB까지 읽는다. 표는 헤더와 150행, 120열로 제한한다. PNG·JPEG는 입력 12 MiB와 2,400만 화소 한도 안에서 긴 변 2,800 픽셀 이하로 줄이고 재인코딩한다. SVG는 1 MiB 이하의 정적 요소만 표시한다. 파일이 누락된 기록은 CLI 검증에 실패한다. 색인에서는 가능한 값을 남기고 완료 상태의 누락 결과에 부분 상태와 경고를 표시한다.

## v0.2 생산자와 호환성

현재 파일 버전은 `"1.0"`이다. 기존 선언을 변환하지 않는다. 선택 필드 `working_tree_dirty`, 상태 `paused`·`cancelled`·`archived`, 관계 대상 `table`·`poster`·`conference`·`technical_report`를 추가했다. 이전 v0.1의 엄격한 검증기는 새 상태와 관계를 인식하지 못하므로 함께 사용하는 에이전트의 검증기를 먼저 갱신한다.

선택 문서 `projects/<id>/project.yaml`과 `projects/<id>/series/<series_id>/series.yaml`은 정수 `schema_version: 1`, `project_id`, `title`과 시리즈인 경우 `series_id`를 기록한다. 생략하면 기존 디렉터리와 실험의 ID를 사용한다. 프로젝트·시리즈·실험·실행 생성과 상태 전이는 [연구 작업 절차](agent-workflow.md)를 참고한다.

포털의 자동 감지는 경로가 선언된 새 결과에 적용한다. 소스 원본이나 임의 파일을 추측해 입력·성과에 추가하지 않는다. 진행 중인 기록의 실행 하나가 잘못된 경우 나머지를 표시하고 경고한다. ID 충돌이나 안전하지 않은 디렉터리 등 기록 자체가 모호한 경우 실험을 격리한다. CLI 검증은 계속 전체 기록을 엄격히 검사한다.

## rc.2의 원본 식별과 무손실 기록

- `experiment_id`는 연구별로 표시하고 검색하는 안정적인 ID다. 새 CLI는 실험 선언에 소문자 16진수 32자리의 `experiment_uid`를 함께 발급한다. 이 값은 같은 실험의 이동·재설치 후에도 보존한다. 제목, 경로, 수정 시각으로 다시 만들지 않는다. UID는 파일 내용의 일치 여부를 증명하지 않는다. 고정 인용에는 [성과 원장](publications.md)의 내용 검증 절차를 사용한다.
- 프로젝트 바로 아래 `experiment-reservations.json`은 버전 1의 JSON 객체다. 필드는 `schema_version`, `project_id`, `series`, `owners`다. 신규 독립 프로젝트의 `series`는 `"*"`이며 이전 이력을 일부만 확인한 프로젝트에서는 허용한 시리즈의 배열을 쓴다. `owners`는 대소문자를 구분하지 않는 실험 ID에서 UID로 가는 매핑이다. UID가 없는 과거 ID의 값은 빈 문자열로 둔다. 키를 소문자로 저장해도 실험의 원래 ID 표기는 유지한다. 원장은 단일 일반 파일로 512 KiB까지 읽는다. 상한을 넘는 신규 예약은 거부한다.
- 발번 시 현재 실험 선언과 기존 번호 폴더, 부모와 관련 실험 참조, 같은 연구 루트의 프로젝트별 `publications.yaml`을 확인한다. 새로운 예약과 함께 확인된 이력도 보존한다. 어댑터에만 존재하는 ID와 이미 사라진 이력은 자동 추정할 수 없다. [초기 준비와 백업 절차](agent-workflow.md)를 따른다.
- 자동 번호와 직접 지정한 ID에 같은 예약 원장을 적용한다. 새 UID와 예약의 연결을 확인할 수 없으면 검증과 상태 변경, 신규 실행 추가를 거절한다. UID 없는 이전 선언은 읽을 수 있다. 기존 기록에 새 UID를 자동으로 쓰지 않는다.
- 생성과 수정은 실제 게시할 UTF-8 바이트를 소비자와 같은 로더로 다시 검사한다. 중첩된 문자열·숫자·불리언·null과 컨테이너의 값과 타입, 크기·깊이·노드 제한을 확인한다. YAML이 줄바꿈으로 해석할 수 있는 U+0085를 이스케이프한다. 수정한 결과가 유효하지 않거나 의미가 바뀌면 기존 선언을 교체하지 않는다. YAML의 주석·들여쓰기·숫자 표기 자체는 바뀔 수 있다.
