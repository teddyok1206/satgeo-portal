# 시각화 모듈 개발

포털 화면은 신뢰할 수 있는 로컬 TypeScript 컴포넌트만 실행한다. 연구별 `view.yaml`에는 모듈 ID, 버전, 데이터 참조, 레이아웃과 설정을 기록한다. 실험 디렉터리에서 JavaScript를 찾거나 연구 코드를 불러오지 않는다. 기존 모듈의 배치만 바꾸려면 YAML 변경 후 자동 감지 결과를 확인한다. 새 모듈을 추가할 때는 웹 빌드도 갱신한다.

## 공통 동작

기존 6종 외에 [과학 입력 모듈 5종](science-modules.md)과 [승인된 컬렉션 패널](daily.md)이 있다. 전체 목록은 `./portal modules`에서 확인한다. 두 패널이 같은 관측을 참조하는 경우에만 `sync_group`을 맞춘다. 시간과 선택을 전달할 때 원본 배열을 복제하지 않는다. `web/src/science/shared.tsx`는 동일한 입력을 동시에 읽는 패널을 묶고 마지막 패널이 해제되면 요청과 참조를 정리한다. 관측 프레임을 전환할 때 중간 영상을 만들지 않는다.

[모션 시스템](motion-system.md)의 도구 모음과 데이터 경계를 따른다. 외부 모듈에는 선택 인자 `props.motion`으로 적용 중인 단계와 가시성, 시간·거리 조회 함수를 전달한다. 기존 모듈은 이 인자를 사용하지 않아도 된다. 연구 설정에서 전환 시간을 지정하지 않는다. 이미지 비교 분할선은 20~80% 범위에서 조절할 수 있고 좁은 화면에서는 세로로 배치된다.

## 여섯 가지 기본 모듈

| ID · 1.0.0 | 필수 입력 | 설정 | 조작 |
|---|---|---|---|
| `image-viewer` | `image`에 그림 한 개 | `height` 140~1200px, 기본 340 | 휠, 확대·축소 버튼, 더블 클릭, 드래그, 방향키, 초기화 |
| `image-comparison` | `left`와 `right`에 그림 각 한 개 | 위와 같음 | 같은 패널의 두 이미지가 배율과 이동을 공유 |
| `metrics-table` | `metrics: metrics` | `keys`에 표시할 지표 이름 배열 | 지표 선택, 5개 이상이면 검색 |
| `interactive-plot` | `metrics: metrics` | `keys`, `height` 160~1200px, 기본 280 | 포인터·키보드 포커스로 값 확인, 클릭으로 선택·해제 |
| `artifact-preview` | `file`에 CSV 또는 텍스트 | `title` | 표 검색·정렬, Markdown 본문과 원문 전환 |
| `time-series` | `file`에 CSV | 0부터 세는 열 번호 `x`와 `y`, 기본 0과 1 | 수치 열 선택, 포인터·슬라이더로 값 확인 |

모든 모듈에 `config.title`로 제목을 지정할 수 있다. `keys`가 비어 있으면 모든 지표를 사용한다. 플롯은 단위와 조건이 같은 지표를 묶고 가려졌거나 명시되지 않은 단위·조건의 지표는 각각 분리한다. 선택 실행의 지표가 비어 있으면 실험 공통 지표를 참고용으로만 표시한다. 확대 아이콘은 패널을 대화상자로 열고 Esc는 원래 배치로 돌아간다. 패널 내부를 다시 만들지 않으므로 표 검색어, 플롯에서 고른 단위와 지표, 그림의 확대 위치가 유지된다.

PNG·JPEG는 파일 헤더에서 확인 가능한 원본 크기와 포인터 위치를 표시한다. 좌상단이 (0, 0)이고 오른쪽과 아래로 좌표가 증가한다. 확대·이동한 미리보기 위의 상대 위치를 원본 격자에 대응시킨 값이다. 미리보기는 긴 변이 2800px까지 축소될 수 있다. 원본 픽셀값 판독과 지리 좌표는 지원하지 않는다. SVG와 헤더를 안전하게 읽을 수 없는 경우에는 좌표를 생략한다.

## 개인 모듈 등록 · 등록부 v2

포털 바깥의 로컬 폴더에 [합성 템플릿](../templates/module/) 두 파일을 준비한다. 폴더 이름과 선언의 ID를 일치시킨다. 예시는 빈 임시 폴더를 만든다.

```sh
MODULE_DIR="$(cd "$(mktemp -d)" && pwd -P)/metric-count"
mkdir "$MODULE_DIR"
cp templates/module/module.json templates/module/index.tsx "$MODULE_DIR/"
./portal module-check "$MODULE_DIR"
```

`module-check`는 ID, 버전, SHA-256을 출력한다. 개발자가 두 파일을 직접 읽고 안전성을 확인한 후 마지막 값을 `REVIEWED_DIGEST`로 정한다. 해시는 검토한 내용의 일치 여부만 확인한다. 모듈은 브라우저에서 포털과 같은 권한으로 실행되므로 신뢰하지 않는 코드는 등록하지 않는다.

```sh
./portal module-register "$MODULE_DIR" --trust "$REVIEWED_DIGEST"
./portal module-list
(cd web && npm run build && npm run lint && npm test)
./portal reindex
```

화면을 새로고침하고 해당 패널의 동작과 적용된 보기 설정을 확인한다. 비활성화와 재활성화도 등록 후와 동일한 웹 빌드·재색인·새로고침이 필요하다. 이미 열린 탭의 코드를 즉시 회수할 수 없으므로 긴급 비활성화 시 탭을 닫고 포털을 중지한 후 처리한다.

```sh
./portal module-disable metric-count
# 검토를 마친 뒤 다시 사용할 때만 실행
./portal module-enable metric-count --trust "$REVIEWED_DIGEST"
```

- 검토한 두 파일은 `.local/modules/<sha256>/<id>/`에 고정한다. 원본이 바뀌어도 설치 내용은 유지한다. 변경판은 버전을 바꾸고 다시 검사·등록한다. 현재 등록된 ID와 버전이 같으면서 내용이 바뀐 경우 등록을 차단한다. 한 ID에는 한 버전만 활성화한다.
- 개인 등록부는 `.local/config/modules.json`에 저장한다. 0.1의 경로 목록은 검토 대기 상태로 읽는다. 기존 경로를 대상으로 파일별 재검토와 `module-register`를 수행하면 해당 경로가 대기 목록에서 빠진다. 대기 목록을 임의로 실행하거나 개인 백업에 포함하지 않는다.
- 모듈은 단일 `index.tsx`에 구현한다. 외부 모듈의 import는 React와 `../../module-api.ts`만 허용한다. 선언은 128 KiB, 소스는 2 MiB까지다. 빌드는 두 파일의 해시를 함께 확인하고 변경된 소스와 동적 import를 거부한다. 등록부와 빌드의 버전 또는 해시가 다르면 패널이 복구 안내를 표시한다.
- 오래된 사본과 빌드 산출물은 자동으로 제거하지 않는다. `web/src/.registered/`, `web/src/registry.generated.ts`, `web/dist/`, `.local/`은 Git에서 제외한다. 개인 백업은 [개인 환경 복원 절차](personal-recovery.md)를 참고한다.

## 공용 모듈 개발 및 검증

`portal/`에서 다음 명령으로 시작한다. 예시는 `metric-count`가 새 이름일 때만 사용할 수 있다. 운영 연구의 폴더에 파일을 만들 필요가 없다.

```sh
mkdir web/src/modules/metric-count &&
  cp templates/module/module.json templates/module/index.tsx web/src/modules/metric-count/
cd web
npm run build
npm run lint
npm test
cd ..
./portal reindex
```

1. [모듈 템플릿](../templates/module/)의 디렉터리 이름과 `module.json`의 `id`를 일치시킨다. 영문 소문자로 시작해 소문자와 숫자를 하이픈으로 연결한다. 버전은 `1.0.0` 형식이다.
2. `name`, `description`, `entry: "index.tsx"`, `inputs`, `optional_inputs`, `config_schema`, `defaults`, `interactions`, `dependencies`, `error_handling: "panel"`을 명시한다. 입력은 이름별 배열로 허용 형식 `metrics`, `image`, `csv`, `text`, `metadata`를 지정한다. 설정은 외부 참조가 없는 JSON Schema 객체로 제한한다. 새 패키지는 필요한 경우에만 개발자가 직접 검토해 `package.json`과 잠금 파일에 반영한다. 자동 설치 기능은 없다.
3. `index.tsx`에서 [ModuleProps](../web/src/module-api.ts)를 받는 기본 React 컴포넌트를 내보낸다. 입력의 `source`로 출처를 구별한다. 일반 결과는 `input.type === "artifact"` 확인 후 `input.artifact.id`를 인코딩해 `/api/artifacts/{id}`로 읽는다. 미리보기 형식이 `metadata`일 때는 본문을 요청하지 않는다. HTML 삽입과 외부 요청은 사용하지 않는다.
4. 빌드의 [등록 스크립트](../web/scripts/register.mjs)가 직접 하위 디렉터리의 일반 파일인 `module.json`과 `index.tsx`를 검사해 `web/src/registry.generated.ts`를 만든다. 생성 파일과 포털 본체를 직접 편집하지 않는다. 등록된 렌더러는 해당 패널을 열 때 초기화한다. 빌드에 실패하면 선언과 컴파일 오류를 고친 후 다시 빌드한다.
5. 서버도 같은 manifest로 입력과 기본값을 검증한다. 재색인 후 브라우저를 새로고침한다. 재현에 필요한 경우 모듈 버전을 정확히 고정한다. 입력이나 출력 해석이 달라지면 버전을 올리고 관련 선언도 명시적으로 검토한다. 별도의 과거 빌드를 자동 다운로드하지 않는다.

템플릿을 등록하면 다음 패널을 실험의 탭 선언에 포함할 수 있다.

```yaml
schema_version: 1
tabs:
  - id: summary-extra
    title: 지표 구성
    layout: vertical
    panels:
      - id: count
        module: metric-count
        version: "1.0.0"
        inputs: {metrics: metrics}
```

## 동기화와 오류 격리

- `props.emit({type: "viewport", value: {zoom, x, y}})`는 같은 `sync_group`의 패널에 전달된다. 배율은 1~16, 이동량은 원본을 화면 안에 맞춘 상태의 너비·높이에 대한 비율이다. 동일한 상대 위치가 지리적으로 같은 지점이라는 의미는 없다.
- `hover`와 `selection`은 문자열 키 또는 `null`을 전달한다. 같은 동기화 그룹에서 표의 다른 단위 지표를 선택하면 플롯도 해당 지표가 속한 단위·평가 조건으로 바뀐다. 이벤트를 보내려면 manifest의 `interactions`에 해당 이름을 선언한다. `props.state` 변경 자체를 다시 발행하지 않는다. `props.expanded`는 확대 상태다.
- 그룹이 없는 패널의 상태는 독립적이다. 실험, 실행, 탭을 바꾸면 상호작용 상태가 초기화된다. 화면 상태를 원본에 저장하지 않는다.
- 실행 중 미등록 모듈, 버전 충돌, 누락 입력, 렌더링 예외는 해당 패널에만 안내하고 기본 결과물로 연결한다. 커스텀 모듈의 이벤트 핸들러나 비동기 작업에서 생기는 오류는 컴포넌트 내부에서 직접 처리한다.
- 실험 화면의 **적용된 보기 설정**을 펼치면 설정 파일의 범위·상대경로·해시, 색인과 빌드 버전, 병합된 패널 설정의 `origin` 및 `origins`를 확인할 수 있다.

## 확인 경로

주소 조각의 프로젝트, 실험, 실행 및 탭 ID는 가상 예시다. 등록된 보기의 실제 ID로 바꿔 포털의 기본 주소 뒤에 붙인다.

| 화면 | 주소 조각 |
|---|---|
| 공통 지표 표 | `#/experiments/demo/DEMO-001?tab=view:results-view` |
| 특정 실행의 플롯 | `#/experiments/demo/DEMO-002?run=r02&tab=view:curves` |

`npm test`는 새 모듈 템플릿을 임시 디렉터리에서만 등록·빌드한다. 그룹별 이벤트, 출처 구분, 오류 격리와 실제 React 렌더링은 합성 기록으로 확인한다. 브라우저 검증은 포털 통합 테스트에서 별도로 수행한다.

## 격리 검증

PORTAL 환경에서 `python -I scripts/extension_check.py`를 실행한다. Apple Silicon, Node, Chrome과 설치 중 채운 npm 캐시가 필요하다. 이 검사는 임시 설치 두 곳에서 개인 모듈 등록, 개인 자산 내보내기와 복원, 새 연구 루트, 재신뢰 및 웹 빌드를 검증한다. 별도 임시 포트의 브라우저에서 다섯 단계의 보기 상속, 개인 모듈과 렌더러 오류 격리, CSV와 Markdown, 좌표와 비교를 확인한다. 개인 작업 공간이나 실행 중인 포털을 건드리지 않는다.
