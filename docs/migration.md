# 로컬 통합본의 원장 보호

- 기존 빈 폴더에서 `init-experiment`를 바로 실행하던 절차를 종료한다. 새 프로젝트는 쓰기 권한과 ID 이력을 확인한 뒤 **없는 경로**에 `init-project`를 먼저 실행한다. 이 명령이 프로젝트 선언과 첫 원장을 함께 게시한다. 기존 경로가 비어 있어도 지우거나 다른 이름으로 옮겨 검사를 피하지 않는다. [격리 실행 예제](agent-integration.md)를 참고한다.
- 원장 전체 또는 일부가 유실되면 `experiment-reservations.json`과 선언의 `experiment_uid`를 같은 시점의 원본에서 대조한다. 신규 발번, 임의 UID 부여, 빈 원장 생성, 예전 인용 재연결을 중지한다. 예약 근거가 사라진 UID 자료는 `reservation_status=unverified`로 열어볼 수 있다. 해당 자료의 그래프 연결과 확정 인용은 보류된다. 다른 UID가 같은 번호를 소유한 경우 충돌 자료를 제외한다. 정상 원장 복원 후 새 색인에서 원래 UID와 출처를 다시 확인한다.
- `archived_status`가 이미 있는 선언은 값의 자료형에 관계없이 보관 전환을 거부한다. 원문을 보존한 뒤 소유자와 별도 이행을 결정한다.
- 공식 생산자는 발번 시 프로젝트 잠금, 실험과 Run 변경 시 동일 실험 잠금을 사용한다. 선언과 원장의 최종 교체는 macOS의 `RENAME_SWAP` 또는 Linux의 `RENAME_EXCHANGE`를 요구한다. 교체 직전 외부 저장을 발견하면 교환된 외부 원문을 되돌리고 실패한다. 복구 중 다른 저장까지 겹쳤거나 비정상 종료했다면 쓰기를 멈추고 같은 폴더의 `.portal-*`와 공개 경로의 두 원문을 별도로 보존해 대조한다. 숨김 파일을 일괄 삭제하지 않는다.
- 교환 검사는 단일 작성권을 대신하지 않는다. 외부 프로그램이 이전 파일 핸들을 오래 열어 두거나 여러 저장과 전원 장애가 겹치는 경우까지 보장하지 않는다. 같은 잠금을 쓰는 생산자로 한정할 수 없는 연구는 계속 읽기 전용으로 둔다.

# 연구 에이전트의 생성·등록 절차

해당 프로젝트의 지침, 원장, 기존 ID와 쓰기 권한을 먼저 확인한다. 기존 실험을 이동하거나 표준 이름으로 바꿀 필요는 없다. 신규 실험은 [공통 규격](experiment-contract.md)으로 기록한다. 포털 서버와 색인이 없어도 YAML과 결과 파일만으로 실험을 만들 수 있다.

[신규 프로젝트와 번호 자동 배정](agent-examples.md) · [실험 작업 절차](agent-workflow.md) · [연구 담당자용 프롬프트](agent-prompt.md)

## 격리된 연습

다음 예시는 임시 디렉터리에 가상 프로젝트를 만든다. 실행 중인 서버가 필요하지 않고 실제 연구 색인에 포함되지 않는다. macOS의 임시 경로 별칭을 피하기 위해 물리 경로를 사용한다.

```sh
cd "$HOME/satgeo-portal"
sandbox="$(mktemp -d)"
sandbox="$(cd "$sandbox" && pwd -P)"
./portal init-project "$sandbox/projects/demo" --title '가상 프로젝트'
experiment="$sandbox/projects/demo/experiments/DEMO-001_sample-check"
./portal init-experiment "$experiment" --project-id demo --series-id DEMO --experiment-id DEMO-001 --title '집계 방식 검산'
./portal init-run "$experiment/runs/r01"
./portal init-run "$experiment/runs/r02"
./portal validate "$experiment"
./portal validate templates/full
```

`init-experiment`는 기존 프로젝트 폴더 아래 `experiments/<신규 폴더>`만 받는다. `init-run`은 기존 공통 실험 아래 `runs/<신규 실행 ID>`만 받는다. `--run-id`를 함께 주면 폴더명과 대조한다. `experiments`와 `runs`는 필요할 때 만든다. 링크가 포함된 경로나 `..`가 들어간 경로 대신 실제 절대경로를 권장한다.

각 생성 명령은 새 기록을 `planned`로 만들고 UTC 생성 시각과 ID를 자동으로 기록한다. 부모 디렉터리에 `flock`을 걸어 기존 ID·대상 경로를 확인하고 숨김 임시 폴더의 선언을 저장한 뒤 배타적 rename으로 게시한다. 동일 프로젝트의 실험 ID 또는 동일 실험의 실행 ID를 대소문자만 달리해 재사용할 수 없다. 기존 `ID_설명` 폴더도 번호를 점유한다. 이 방식은 로컬 macOS 및 배타적 rename을 제공하는 Linux에서 사용한다. 네트워크 공유 폴더나 서버 간 분산 잠금은 범위에 포함되지 않는다.

실험 번호를 미리 고정하는 세션이 여럿이면 모두 위 명령으로 먼저 등록한다. 번호 충돌 시 기존 결과를 수정하지 말고 프로젝트 원장을 다시 확인한 다음 새 번호를 정한다. 여러 도구로 수동 작성하는 경우에도 한 폴더를 한 생산자만 담당한다.

## 실행과 결과 확정

1. 질문, 가설, 입력 ID와 평가 조건을 기록한다. 실제 실행을 시작했을 때만 `running`으로 바꾼다. 연구 스크립트는 사용한 설정, 코드 버전, 환경, 명령, 시각 중 확인 가능한 정보를 기록한다. 인증값은 기록하지 않는다.
2. 실행 전용 폴더에 결과를 저장한다. 설정과 지표는 [config.yaml](../templates/full/runs/r01/config.yaml), [metrics.json](../templates/full/runs/r01/metrics.json)처럼 기록한다. 실행별 파일은 [run.yaml](../templates/full/runs/r01/run.yaml)의 `artifacts`에 등록한다.
3. 파일별로 같은 디렉터리의 고유한 임시 파일에 쓴 후 닫고 원자적으로 게시한다. 현재 생산자가 소유한 진행 중인 선언만 갱신한다. 다른 세션이 수정한 파일, 기존 실행 결과와 완료 기록을 덮어쓰지 않는다.
4. 아직 `running` 또는 `partial`인 선언에 최종 파일 경로와 지표를 반영한다. `./portal validate "$experiment"`로 확인하고, 연구별 검산과 필수 산출물 확인이 끝난 뒤 `completed`와 `updated_at`을 반영한 선언을 **마지막에** 원자적으로 교체한다. 실패·중단·부분 완료라면 해당 상태를 보존하고 존재하는 결과만 참조한다. 내용이 없는 파일이나 거짓 완료 상태는 검증에 실패한다.
5. 실험 전체를 다시 검증한다. `./portal validate PATH`는 실험 폴더, `experiment.yaml`, 해당 실험의 `runs/<run_id>/run.yaml`을 받는다. 실패 시 0이 아닌 종료 코드를 반환한다. 실험의 상태는 실행 상태와 별도로 확인한다.

## 포털 등록과 갱신

실제 승인된 프로젝트에서만 `projects/<project_id>/experiments/<folder>/experiment.yaml` 경로를 사용한다. 실행 중인 서버는 [자동 색인](discovery.md)으로 실험과 새 실행을 편입한다. 자동 갱신을 해제한 경우 `./portal reindex`를 사용한다. 포털 전용 DB에 직접 쓰거나 연구 코드에서 포털 서버를 호출할 필요가 없다. 검증하지 못한 실행이나 실험은 격리될 수 있으므로 변경 후에는 ID, 결과와 진단 내용을 확인한다.

서버가 꺼져 있어도 새 기록과 과거 결과는 그대로 남는다. 공통 규격에 없는 과거 자료는 [어댑터](project-adapters.md)가 해석한다. 기존 연구별 규칙을 변경하지 않는다.

## 결과 화면과 독립 앱

공개할 파일에는 가능하면 고정 artifact_id를 지정한다. [View 작성](view-configuration.md)에서 필요한 단계만 변경하고 validate-view와 inspect-view로 확인한다. 신규 렌더러는 [모듈 개발](module-development.md)을 따른다. 독립 앱은 [등록 지침](service-integration.md)에 따라 운영자의 로컬 등록부에서만 연결한다. 연구 기록에 서비스 명령과 인증정보를 넣지 않는다.
