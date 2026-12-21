# 과학 자료용 공통 모듈 1.0.0

[기본 기록 규칙](experiment-contract.md)과 [View v1](view-configuration.md)을 그대로 사용한다. 원본을 보존하고 열람할 작은 배열·정합 영상·사전 계산 결과만 등록한다. [완성 예제](../templates/science/projects/orbit/experiments/ORB-001/)는 가상 좌표와 합성 표본을 쓴다.

## 새 실험에서 연결하기

1. 연구 담당자가 연구 환경에서 계산하고 결과 파일을 닫는다. 공개 가능한 항목만 해당 실행의 `run.yaml`에 등록한다. 모든 실행이 공유하는 자료는 `experiment.yaml`에 둔다. 실험 또는 실행별 상대경로를 사용한다.
2. [등록 예시](../templates/science/projects/orbit/experiments/ORB-001/experiment.yaml)와 같이 `artifacts`에 `artifact_id`, `path`를 준다. 예를 들어 `scene`은 `map.json`, `samples`는 `plot.json`을 가리킨다.
3. 아래처럼 [view.yaml](../templates/science/projects/orbit/experiments/ORB-001/view.yaml)을 구성한다. 같은 모듈을 여러 패널에서 호출할 수 있다. 프로젝트와 시리즈에는 공통 설정을 두고, 하위 단계에서 바뀌는 설정만 선언한다. `default_tab`은 시작할 탭 ID다.

```yaml
schema_version: 1
default_tab: map
tabs:
  - id: map
    title: 관측과 항적
    layout: two-column
    panels:
      - id: scene
        module: raster-map
        inputs: {file: "artifact://scene"}
        config: {at: 1, title: 촬영 시각}
        sync_group: pass
      - id: trajectory
        module: scientific-plot
        inputs: {file: "artifact://samples"}
        sync_group: pass
```

4. 생성 권한이 있는 설치에서 `./portal validate PATH`, `./portal validate-view PATH/view.yaml`, `./portal inspect-view orbit/ORB-001 --run r02`를 실행한다. 마지막 명령은 해당 프로젝트가 연결된 경우에 사용한다. 실험에서 **적용된 보기 설정**을 열어 상속 결과와 출처를 확인한다. 검증 명령은 YAML 구조·입력 참조·설정 검사에 쓰고, 모듈이 검사하는 JSON 내용과 물리적 정합은 화면에서 별도로 대조한다.
5. 실험 생성과 지표 비교는 [에이전트 작업 순서](agent-workflow.md)를 따른다. [r01](../templates/science/projects/orbit/experiments/ORB-001/runs/r01/run.yaml)과 [r02](../templates/science/projects/orbit/experiments/ORB-001/runs/r02/run.yaml)의 같은 단위·조건·최소화 방향을 예로 삼을 수 있다. 이 예제는 읽기용이다. 새로운 번호를 발급할 때는 별도 프로젝트와 예약 원장을 준비한다.

## 공통 입력과 동기화

| 모듈 | 필수 입력 `file` | 추가 입력 | 공유 상태 |
|---|---|---|---|
| `raster-map` | [경위도 범위·벡터 JSON](../templates/science/projects/orbit/experiments/ORB-001/map.json) | 정합된 PNG `raster`, `overlay` | `time`, `selection`, `viewport` |
| `scientific-plot` | [시리즈 JSON](../templates/science/projects/orbit/experiments/ORB-001/plot.json) | 없음 | `selection`, `time` |
| `network-graph` | [노드·연결 JSON](../templates/science/projects/orbit/experiments/ORB-001/graph.json) | 없음 | `selection`, `viewport` |
| `psf-comparison` | [공통 격자 행렬 JSON](../templates/science/projects/orbit/experiments/ORB-001/psf.json) | 없음 | 패널 안의 공통 픽셀 위치 |
| `video-player` | 브라우저가 재생할 수 있는 MP4 | 없음 | `time` |

- 모든 모듈은 `config.title`을 지원한다. JSON은 UTF-8 객체로 `version: 1`이 필수다. 숫자는 유한한 JSON 숫자로 기록하고 허용된 결측값만 `null`로 쓴다. 객체 ID는 비어 있지 않은 문자열로 지정한다. 선택적인 `label`은 표시 이름, `color`는 여섯 자리 `#RRGGBB`, `attributes`는 문자열·숫자·불리언 속성을 담은 객체다. 임의 URL과 실행 코드를 입력으로 받지 않는다.
- 한 탭의 같은 `sync_group`이 상태를 공유한다. 객체 ID의 의미, 시간 기준과 공간 범위가 일치하는 자료끼리만 묶는다. `selection`은 객체 ID 또는 해제값 `null`이다. `viewport`는 맞춤 크기 기준의 상대 이동량과 배율이다. 포털이 좌표를 재투영하지 않는다.
- `time`은 정수 밀리초다. 지도의 항적과 시계열은 UTC Unix epoch 기준이며 영상만 비교할 경우 경과 밀리초도 사용한다. 시각이 더 정밀한 원자료는 별도로 보존한다. 밀리초 변환이 과학적 판정에 영향을 주면 합치지 않는다. 동작·선택·필터는 임시 표시 상태이고 연구 원본을 변경하지 않는다.
- 작은 JSON은 활성 패널이 `/api/science/{id}`에서 최대 8 MiB까지 요청한다. 같은 파일의 동시 요청은 응답을 공유하며 마지막 패널이 닫힐 때 요청과 참조를 해제한다. 탐색용 PNG와 MP4도 등록한 파일 핸들로만 읽는다. 영상은 범위 요청을 이용한다.

## 지도와 선박

`raster-map`의 `crs`는 `EPSG:4326`이며 모든 좌표는 **경도, 위도** 순이다. 북쪽이 위인 등간격 격자에서 `bbox`는 서·남·동·북 **외곽 경계**다. 픽셀은 좌상단이 (0, 0)이고 첫 중심은 (0.5, 0.5)다. 정규화 위치는 `x=(lon-west)/(east-west)`, `y=(north-lat)/(north-south)`다. 화면 포인터의 경위도만 소수점 여섯 자리로 표시한다. 입력 위성영상과 오버레이의 실제 크기가 `width`와 `height`에 맞아야 한다. 회전, 날짜 변경선 횡단, 원시 센서 좌표, 다른 투영은 생산자가 별도로 정합한다.

- `layers`에 뒤에서 앞으로 그릴 순서로 `{id, label, color, features}`를 둔다. 각 객체는 고유 `id`, `type`, `coordinates`를 갖는다. `Point`는 한 쌍을 담은 배열, `LineString`은 두 쌍 이상, `Polygon`은 세 쌍 이상이다. 모든 점이 범위 안에 있어야 한다. 최대 24개 레이어, 객체 1,024개, 점 12,000개이며 개별 객체는 4,096점까지다.
- `Track`은 오름차순 `times`와 같은 개수의 좌표를 사용한다. 경로는 입력 순서로 연결하고 선택 시각과 같은 표본만 큰 점으로 강조한다. 중간 위치를 추정하지 않는다. 결측이나 긴 단절이 있으면 생산자가 경로를 별개 ID로 나눈다. 탐지 위치는 별도의 Point 레이어로 비교한다. 속성과 대응 근거는 `attributes`에 넣는다.
- 초기 설정은 `at`에 전체 시각 합집합의 0부터 시작하는 순번을 준다. 생략하면 마지막 시각이다. `zoom`은 1~16, `centerX`와 `centerY`는 영상 내 0~1의 상대 위치이며 화면 이탈을 제한한다. `legend`와 `overlayOpacity`는 각각 범례 열림과 두 번째 PNG의 불투명도 0~100을 지정한다. 시각 슬라이더와 이전·다음 관측, 시작 시각, 객체 선택, 레이어 이동·투명도, 줌·드래그·방향키를 지원한다.

## 수치와 그래프

`scientific-plot`은 단위를 포함한 `xLabel`, `yLabel`과 `series`를 사용한다. 각 시리즈는 `id`, 선택적인 `label`, `color`와 `samples`를 갖는다. 표본은 `[x,y]` 또는 `[x,y,객체ID]`이며 최대 12개 시리즈, 전체 5,000개 표본이다. 같은 단위와 조건끼리 구성한다. `utc: true`이면 x는 UTC 밀리초다. 점을 클릭하거나 포커스 후 Enter로 객체와 시각을 전달한다. 선은 선언 순서대로 그리고 y가 `null`이면 끊는다. 범례에서 시리즈를 켜거나 끈다. `config.mode`는 `line`, `scatter`, `histogram` 중 하나다. 히스토그램은 표시된 y의 전체 범위를 `bins`개(1~100, 기본 12)의 공통 구간으로 나눈다. 각 구간은 왼쪽 끝만 포함하며 마지막 구간은 오른쪽 끝도 포함한다. 상수는 한 구간으로 센다. 빈도에서 결측값은 제외한다.

`network-graph`는 생산자가 제공한 `nodes`의 정규화 위치 `x,y`(각 0~1)와 `edges`의 `source,target` ID를 사용한다. 각 노드와 연결에 겹치지 않는 ID를 부여한다. 최대 600개 노드, 3,200개 연결이다. 자기 연결은 지원하지 않는다. 연결선은 무방향으로 표시한다. 객체를 선택하면 이웃을 강조하고 연결 양쪽으로 이동할 수 있다. `config.labels`로 이름 표시를 설정한다.

`psf-comparison`은 같은 격자의 사전 계산 응답만 읽는다. `planes`에 1~4개의 `{id, label, values}`를 둔다. 공통 `width × height`가 65,536 이하인 배열을 왼쪽 위부터 행 우선으로 펼친다. `unit`과 `range: [min,max]`가 필수다. `config.min`과 `config.max`는 공통 표시 범위만 바꾼다. 선형 범위를 0~1로 제한하고 255를 곱해 반올림한 8비트 회색조로 표시한다. `null`은 투명하다. 포인터와 슬라이더는 원래 수치를 표시하고 PNG는 커서가 없는 표시 픽셀만 내보낸다.

## 합성 영상과 지도 예제 생성

아래 명령은 PORTAL 환경의 Python, Playwright와 로컬 Chrome의 H.264 녹화 지원을 사용한다. 대상은 존재하지 않는 로컬 경로여야 한다. [생성기](../templates/science/make_example.py)가 640×320 합성 PNG 두 장과 짧은 MP4 두 편을 만들고 지도 비교와 영상 비교 탭을 추가한다. 연구 폴더에 자료를 넣지 않는다.

```sh
work="$(cd "$(mktemp -d)" && pwd -P)"
python -IB templates/science/make_example.py "$work/sample"
exp="$work/sample/projects/orbit/experiments/ORB-001"
./portal validate "$exp"
./portal validate-view "$exp/view.yaml"
SATGEO_ROOT="$work/sample" ./portal inspect-view orbit/ORB-001 --run r02
```

`video-player` 두 패널에서 각각 다른 MP4를 `file`로 지정하고 `sync_group`을 맞춘다. `config.originMs`는 첫 프레임의 기준 시각이다. 기본값은 0이다. 한쪽 재생이나 탐색을 조작하면 다른 쪽이 같은 시각으로 이동한다. 영상 밖이면 경고와 함께 직전 화면을 유지한다. 재생 시 디코딩과 키 프레임에 따라 표시 지연이 생길 수 있다. 정밀 검산은 일시 정지 후 원본 프레임의 타임스탬프와 대조한다.

입력 오류가 있으면 패널의 메시지와 적용된 보기 설정을 먼저 확인한다. 파일 변경 뒤에는 새 색인이 반영됐는지, 데이터가 비공개 키로 차단되지 않았는지, 시각·행렬·좌표 규격과 실제 크기가 일치하는지 점검한다. 추가 모듈이 필요하면 [개발 지침](module-development.md)을 따른다.
