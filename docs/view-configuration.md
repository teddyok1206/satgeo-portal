# 실험 화면 구성 규격 v1

실험 기록은 [실험 파일 규격](experiment-contract.md)의 `experiment.yaml`, `run.yaml`에 둔다. `view.yaml`은 이미 등록된 결과를 어떻게 보여줄지 정한다. 포털이 꺼져 있어도 결과와 설정은 각자 독립적으로 읽을 수 있다. 구성을 바꿔도 실험 데이터나 기존 상세 탭은 변경되지 않는다.

## 만드는 순서

View 1의 선택 필드 `default_tab: map`은 순서와 무관하게 실험을 처음 열 때 적용할 탭 ID다. 주소에 탭이 있으면 주소를 우선한다. 하위 단계가 생략하면 마지막 지정값을 사용하고 `reset: true`이면 포털 기본 탭과 구성을 복원한 뒤 해당 패치를 적용한다. 최종 목록에 대상이 없으면 출처와 원인을 표시하고 분석 또는 요약으로 돌아간다. 예전 클라이언트는 이 선택 필드를 모르면 해당 레이어를 거부하므로 먼저 뷰어를 갱신한다. [지도와 그래프를 함께 배치한 예제](science-modules.md)를 참고한다.

1. `cd ~/satgeo-portal`에서 `./portal modules`로 사용할 수 있는 모듈, 버전, 입력과 설정을 확인한다.
2. 영향을 받을 가장 좁은 단계에 `view.yaml`을 작성한다. 기존 연구 자료를 보존하려면 아래의 포털 오버레이 경로를 쓴다.
3. `./portal validate-view PATH`로 문서 형식과 명시한 모듈의 설정을 검사한다. 상속되는 입력이나 실제 결과의 존재 여부는 다음 단계에서 확인한다.
4. `./portal inspect-view PROJECT/EXPERIMENT`에 필요하면 `--run RUN`을 더한다. 이 명령은 현재 파일로 다시 계산한 결과를 출력한다. 파일 변경은 자동 감지 후 반영된다. 자동 감지를 끈 경우 `./portal reindex` 후 화면을 새로고침한다.

```sh
./portal validate-view demo/projects/demo/series/DEMO/view.yaml
./portal inspect-view demo/DEMO-001
./portal inspect-view demo/DEMO-002 --run r02
```

최종 구성은 `./portal inspect-view demo/DEMO-002 --run r02 --save demo-002-r02-v01`처럼 저장할 수 있다. 새 파일 `.local/view-snapshots/demo-002-r02-v01.json`에 실행 ID, 색인 시각, 결과물 목록과 해석된 구성을 남긴다. 기존 이름은 재사용할 수 없다. 원본을 복제하거나 렌더러 코드를 보관하지 않으므로 과거 화면을 재현하려면 원본 결과와 당시 모듈 버전을 별도 보존한다.

## 상속 순서

단계마다 연구 폴더의 설정을 먼저 읽고 포털 오버레이를 반영한다. 설정이 없으면 앞 단계의 값을 그대로 쓴다. 표에서 P는 실제 프로젝트 폴더, E는 실험 폴더, V는 `portal/.local/config/views/projects/<project_id>`다.

| 단계 | 연구 폴더의 설정 | 포털의 설정 |
| --- | --- | --- |
| 포털 | 없음 | `portal/views/default.yaml` |
| 프로젝트 | `P/view.yaml` | `V/view.yaml` |
| 시리즈 | `P/series/<series_id>/view.yaml` | `V/series/<series_id>/view.yaml` |
| 실험 | `E/view.yaml` | `V/experiments/<experiment_id>/view.yaml` |
| 실행 | `E/runs/<run_id>/view.yaml` | `V/experiments/<experiment_id>/runs/<run_id>/view.yaml` |

시리즈는 명시한 `series_id`로만 찾는다. 기존 전용 어댑터는 실행의 실제 경로를 별도 지정할 수 있다.

## 최소 예시

```yaml
schema_version: 1
tabs:
  - id: review
    title: 원본과 추정 결과
    layout: two-column
    panels:
      - id: observed
        module: image-viewer
        version: "1.0.0"
        inputs: {image: "artifact://observed"}
        config: {height: 360, title: 관측}
        sync_group: scene
      - id: estimated
        module: image-viewer
        version: "1.0.0"
        inputs: {image: "artifact://figures/estimate.png"}
        sync_group: scene
```

위 예시는 결과 선언에 `artifact_id: observed`가 있는 이미지와, 선언 폴더 기준 `figures/estimate.png`로 등록된 이미지가 있어야 한다. 파일명을 직접 열지 않고 색인에 등록된 핸들로 해석한다.

- `artifact://이름`은 선택한 실행의 `artifact_id` 또는 선언 파일 기준 상대경로를 먼저 찾고, 없으면 실험 공통 결과에서 찾는다. 같은 범위에서 여러 파일에 일치하면 해당 패널에 오류를 표시한다. 어댑터의 결과는 명시된 상대경로를 쓴다.
- `image:0`, `image:1`은 선택 실행의 미리보기 가능한 이미지 다음에 실험 공통 이미지를 이어 붙인 순서다. 0부터 센다. 장기 재현에는 순번보다 명시적인 ID를 권장한다.
- `metrics`는 현재 지표 객체를 지정한다. 선택한 실행에 지표가 없을 때 표시한 실험 공통 지표는 참고용으로 구분한다.
- `sync_group`이 같은 이미지 패널은 배율과 정규화된 이동 위치를 공유한다. 실험·실행·탭을 바꾸면 상호작용 상태를 초기화한다. 이 기능은 좌표 변환이나 지리적 정합을 수행하지 않는다.

| 모듈 | 필수 입력 | 선택 설정 |
| --- | --- | --- |
| `image-viewer` | `image` | `title`, `height` |
| `image-comparison` | `left`, `right` | `title`, `height` |
| `metrics-table` | `metrics` | `title`, `keys` |
| `interactive-plot` | `metrics` | `title`, `keys`, `height` |
| `artifact-preview` | `file` | `title` |
| `time-series` | `file` | `title`, `x`, `y` |

### 같은 표와 그래프를 나란히 확인하기

선택한 Run에 `values.csv`, 공통 실험 결과에 `notes.md`가 선언된 경우 다음 탭을 원하는 단계에 추가한다.

```yaml
schema_version: 1
tabs:
  - id: samples
    title: 표본 검토
    layout: two-column
    panels:
      - id: trajectory
        module: time-series
        inputs: {file: "artifact://values.csv"}
        config: {x: 0, y: 1}
      - id: samples
        module: artifact-preview
        inputs: {file: "artifact://values.csv"}
      - id: report
        module: artifact-preview
        inputs: {file: "artifact://notes.md"}
```

CSV의 첫 행은 열 이름이다. 그래프의 시간 열은 오름차순 숫자, ISO 날짜, 시간대를 포함한 ISO 시각 중 한 방식으로 작성한다. 수치가 누락된 구간은 선을 잇지 않는다. 검색·정렬·시계열은 서버가 반환한 미리보기 범위에 적용된다. 현재 한도는 192 KiB, 데이터 150행, 120열이다. PDF는 메타데이터만 제공한다.


[기본 지표 탭](../views/default.yaml)과 [합성 시리즈 화면](../demo/projects/demo/series/DEMO/view.yaml)을 비교한다. 포털 데모의 `#/experiments/demo/DEMO-002?run=r02&tab=view:curves`에서 구성을 확인한다.

## 부분 변경과 충돌

탭과 그 안의 패널은 각각 `id`로 병합한다. 신규 탭에는 제목과 패널을, 신규 패널에는 모듈을 지정한다. 생략한 레이아웃은 `vertical`이다. `inputs`와 `config`는 한 단계의 키 단위로 갱신한다. 패널 모듈을 바꾸면 기존 입력·설정·버전·동기화 그룹은 승계하지 않는다.

```yaml
schema_version: 1
tabs:
  - id: review
    title: 예측 검산
    position: 0
    panels:
      - id: observed
        config: {height: 420}
      - id: estimated
        replace: true
        module: image-viewer
        inputs: {image: "image:1"}
  - id: results-view
    remove: true
```

- `position`은 현재 단계의 작업을 모두 적용한 **최종 배열**에서 0부터 시작하는 위치다. 명시하지 않은 항목은 상대 순서를 유지한다. 새 항목은 기본적으로 마지막에 추가한다.
- `remove: true`는 기존 항목을 제거한다. `id` 외의 필드를 함께 쓰지 않는다. `replace: true`는 기존 항목 전체를 교체한다. 상위 단계에서 해당 ID가 없거나, 한 단계에서 ID 또는 위치를 중복하거나, 위치가 범위를 벗어나면 해당 문서 전체를 건너뛴다.
- 최상위 `reset: true`는 포털 기본값으로 돌아간 뒤 같은 문서의 변경을 적용한다. 상위 설정 파일과 데이터는 그대로 유지한다.
- [JSON Schema](../schemas/view.schema.json)는 UTF-8 단일 YAML 문서에 적용한다. 정수 `schema_version: 1`, 문서당 96 KiB 이내, 최대 32개 탭과 탭당 최대 32개 패널을 허용한다. 실행 코드·URL·절대경로·상위 이동·숨김 파일·심볼릭 링크·인증값·YAML 별칭을 사용하지 않는다.

## 오류와 출처

잘못된 단계는 `issues`에 사유를 기록하고 마지막 정상 구성에서 다음 단계를 적용한다. 미지원 모듈, 버전 불일치, 잘못된 모듈 설정, 입력 누락이나 형식 불일치는 해당 패널의 `error`로 표시한다. 다른 패널과 기본 상세 화면은 유지한다. `inspect-view`의 종료 코드는 정상 0, 구성 또는 패널 경고 1, 조회 실패 2다.

`sources`에는 적용한 문서의 순서, 단계, 상대경로와 원문 SHA-256이 남는다. `origin`은 마지막 변경 문서다. `origins`에서 개별 필드의 마지막 선언을 찾을 수 있다. 예를 들어 `config.height`는 해당 높이를 정한 YAML 또는 모듈 기본값을 담은 `module.json`을 가리킨다. `versions`에는 사용한 모듈의 설치 버전이 있다. 버전을 생략하면 설치 버전을 사용한다. 명시한 경우 정확히 일치해야 한다.

기본 모듈과 [등록하고 검토한 개인 모듈](module-development.md)만 선택할 수 있다. 연구 폴더의 코드를 불러오거나 임의의 파일 경로와 외부 URL을 렌더러로 지정할 수 없다. 개인 모듈의 최종 구성은 설치된 소스의 SHA-256을 `digest`에 함께 기록한다.
