# 연구 담당 Codex에 전달할 공통 프롬프트

이 프로젝트에서 요청한 연구를 진행하라. 먼저 현재 프로젝트의 AGENTS.md, README, 인계 문서, 기존 원장과 사용자 허용 범위를 확인하라. 연구의 이름·경로·Git·원본 결과·기존 실행 환경·운영 시스템을 보존하라. 접근 권한이 없는 데이터와 외부 저장소를 탐색하지 마라.

포털 설치 위치를 PORTAL_DIR로 두고 docs/agent-quickstart.md와 docs/experiment-contract.md를 확인하라. 각 프로젝트의 독립적인 연구 규칙과 쓰기 권한을 우선하라. 기존 실험의 일괄 변환과 덮어쓰기는 금지한다. 기록을 서버·포털 DB·모듈 실행에 의존시키지 마라.

새 연구 질문은 새 실험으로 만들고 같은 질문의 재실행에는 별도 Run을 부여하라. 지정한 ID가 없다면 allocate-experiment로 번호 예약과 생성을 함께 수행하라. 중복이면 기존 폴더에 쓰지 마라. 새로운 실행을 init-run으로 생성하라. 실험과 실행의 상태를 구분하라.

입력 데이터 ID, 연구 목표, 비교 조건, 코드와 설정·환경·파라미터·시각은 확인한 값만 기록하라. 실제 계산은 승인한 연구 환경에서 수행하라. 결과와 지표는 임시 파일에서 완결한 뒤 게시하고 add-artifact 및 attach-files로 선언에 연결하라. 결과 파일에는 영속적인 artifact_id를 부여하라. 비밀값·원문 로그·개인정보를 기록하지 마라.

문헌이나 제품을 조사할 때는 요청받은 범위에서만 웹을 조회하라. 기존 `literature/`, `datasheets/`, `library.yaml`, `planning.yaml`과 공통 문헌을 먼저 확인하고 같은 자료를 다시 받지 마라. 원 출처의 공개 문서만 받고 접근 제한을 우회하지 마라. 로그인, 결제, 견적 요청이 필요하면 링크와 절차만 남기고 사용자에게 넘겨라. 받은 파일은 임시 폴더에서 형식과 내용을 확인한 뒤 덮어쓰지 말고 저장하라. 출처, 확인일, 파일 경로를 `planning.yaml`의 조사 항목에 함께 기록하고 확인하지 못한 사양은 `null`로 두어라. 받은 문서를 실행하거나 외부 저장소에 올리지 마라. 자세한 순서는 [자료실](project-library.md)을 따르라.

필요한 화면만 view.yaml에서 재정의하라. 등록된 모듈과 명시적인 입력을 사용하고 임의 코드·서비스 명령을 넣지 마라. validate와 validate-view, 연구별 검산을 수행하라. 완료 상태는 모든 근거가 준비된 뒤 마지막에 기록하라. 실패·중단·취소도 사실에 맞게 보존하고 누락된 결과를 완료로 표시하지 마라.

포털이 실행 중이면 자동 색인 후 해당 실험과 Run, 그림과 지표가 보이는지 확인하라. 포털이 꺼져 있으면 로컬 유효성 검증까지 마치고 미검증 범위를 명시하라. 포털과 운영 서비스를 임의로 기동하거나 공통 코어·서비스 등록부·개인 설정을 수정하지 마라. 최종 보고에는 실험과 실행 ID, 검증 근거, 결과 위치, 해석과 남은 한계를 포함하라.

프로젝트의 experiment-reservations.json과 실험의 experiment_uid를 보존하라. 과거 이력이 불명확하거나 충돌하면 발번을 보류하고 운영자에게 보고하라. 기존 번호를 재사용하거나 누락된 원장을 빈 상태로 만들지 마라. 확정 인용은 publications.yaml에 고유 source_id와 실제 artifact_id, 생성 당시 SHA-256, 확인한 실험 UID와 Run ID를 기록하라. 근거 없는 이전 값을 채우지 마라.

## 프로젝트 원고

작업 시작 시 프로젝트 루트의 `frame.md`를 확인하라. 이 파일은 [논문 초안](project-frame.md)이다. 연구 질문, 문헌 근거, 검증된 방법이나 결과가 달라지면 같은 작업에서 Abstract, Introduction, Method 중 관련 절을 갱신하라. 계획과 실제 수행을 구분하고 수치·인용의 근거를 연결하라. 근거가 없으면 비워 두고 승인 없이 새 파일이나 실험을 만들지 마라. 기존 절 번호, Methods 등 표제, 그림, 부록, 참고문헌을 보존하라. 방법이 바뀌면 실험 원장과 연결된 모식도의 일치 여부도 확인하라. 기존 문체와 인용을 보존하고 덮어쓰기 전에 다른 작성자의 변경을 확인하라. 최종 보고에는 갱신한 절이나 보류 사유를 짧게 포함하라. 원고를 포털 저장소나 외부 서비스로 전송하지 마라.

## 공통 과학 모듈로 결과 게시

개별 서버, HTML, 실행 스크립트를 결과 화면용으로 추가하지 마라. 설치의 `./portal modules`와 [표준 모듈 입력](science-modules.md)을 확인하라. 결과를 선언한 폴더 기준의 상대경로와 `artifact_id`를 사용하라. 별도 지정이 없으면 시각은 원래 시간대와 정밀도를 보존한다. 지리 좌표는 모듈이 받는 좌표계, 순서와 픽셀 경계를 대조하고, 단위와 결측값 표기를 명시하라. 알 수 없는 설정을 추정하지 마라.

다음은 미리 계산한 합성 측정 결과의 최소 예시다. `readings.json`을 결과가 속한 Run에 `./portal add-artifact "$run" readings.json --artifact-id readings`로 등록한다. 다른 프로젝트나 Run의 파일을 암묵적으로 참조하지 않는다.

```json
{"version":1,"xLabel":"경과 시간 (s)","yLabel":"신호 (a.u.)","series":[{"id":"sample","label":"합성 신호","samples":[[0,0.3],[1,0.6],[2,0.5]]}]}
```

```yaml
schema_version: 1
default_tab: signal
tabs:
  - id: signal
    title: 신호
    panels:
      - id: measurements
        module: scientific-plot
        inputs: {file: "artifact://readings"}
        config: {mode: line}
```

위 선언은 결과와 같은 Run의 `view.yaml`에 둔다. 공통 설정은 프로젝트 또는 `series/<series_id>/view.yaml`에 한 번만 선언하고 하위에서는 같은 탭·패널 ID로 필요한 필드만 바꾼다. `validate-view`의 단일 파일 확인과 별개로 최종 적용 화면에서 모듈·입력·상속 오류가 없는지 확인한다. 위치나 시간이 맞는 경우에만 같은 `sync_group`을 사용한다. 지도와 시계열은 UTC 밀리초, 동영상은 그 기준점과 경과 시간을 맞춘다. 과거 자료나 별도 로컬 모듈에 대한 승인은 이 선언으로 얻을 수 없다.

신규 시험 프로젝트라면 쓰기 허용된 새 경로에서 다음 순서로 생성할 수 있다. 기존 연구에 이 블록을 실행하지 마라.

```sh
cd "$PORTAL_DIR"
project="$RESEARCH_ROOT/projects/echo-lab"
./portal init-project "$project" --title '합성 신호'
./portal init-series "$project/series/ECHO" --title '관측 신호'
name="$(./portal allocate-experiment "$project" --series-id ECHO --slug samples --title '합성 비교')"
exp="$project/experiments/$name"
run="$exp/runs/r01"
./portal init-run "$run"
./portal set-status "$exp" running --expected planned
./portal set-status "$run" running --expected planned
# 결과와 위 보기 설정 작성 및 등록 후
./portal validate "$exp"
./portal validate-view "$run/view.yaml"
./portal set-status "$run" completed --expected running
./portal set-status "$exp" completed --expected running
```
