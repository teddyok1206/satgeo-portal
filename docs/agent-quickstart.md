# 연구 프로젝트 에이전트 시작 안내

프로젝트별 Codex 세션에서는 [공통 프롬프트](agent-prompt.md)를 그대로 사용하고 작업 범위·가설·완료 기준을 별도로 지정한다. 연구 폴더가 진실의 원천이다. 포털이 꺼져 있어도 생성과 검증이 가능하다.

1. [프로젝트 초안](project-frame.md)과 해당 프로젝트의 지침 및 기록·ID·쓰기를 허용한 경로를 확인한다. 신규 프로젝트와 시리즈는 필요한 경우에만 [생성 예제](agent-examples.md)를 따른다.
2. 기존 번호를 써야 한다면 `init-experiment`, 여러 세션이 다음 번호를 원한다면 `allocate-experiment`로 잠금 안에서 예약과 생성을 함께 처리한다. `next-id`는 조회다.
3. 각 실행은 `init-run`으로 새 폴더를 만든다. `add-dataset`과 연구 코드로 실제 입력, 환경, 조건, 버전을 기록하고 `set-status`로 실행과 실험 상태를 따로 관리한다.
4. 산출물을 먼저 저장하고 `add-artifact`와 `attach-files`로 참조를 남긴다. 신규 그림·표에는 안정적인 `artifact_id`를 붙인다. 표시 변경은 [View 설정](view-configuration.md)을 필요한 단계에만 작성한다.
5. `validate`와 필요한 `validate-view`를 실행하고 연구별 검산 후 실행과 실험의 완료 상태를 마지막에 반영한다. 실패·중단된 기록은 남긴다.
6. 연구 내용이 달라졌으면 편집 직전 `frame.md`를 다시 열고 변경한 절에 검증 근거를 연결한다.
7. 논문이나 제품 문서를 찾아 받을 때는 [자료실](project-library.md)의 조사 절차를 따른다.
8. [자동 색인](discovery.md)과 실험 화면에서 반영 여부를 확인한다. 추후 논문이나 발표에서 사용할 때 프로젝트의 `publications.yaml`에 실험·실행·산출물 ID를 인용한다.

포털 전용 경로, 모듈 신뢰 등록부, 서비스 설정에는 연구 에이전트가 쓰지 않는다. 공유 시스템의 시작과 중지는 연구 기록의 권한 범위에 포함되지 않는다.

[작업 절차](agent-workflow.md) · [파일 규격](experiment-contract.md) · [기존 방식과 고정 ID](agent-integration.md)

기존 프로젝트는 발번 전 [예약 원장과 초기화 조건](agent-workflow.md)을 먼저 검토한다. 번호가 비어 보여도 재사용하지 않는다. [고정 인용](publications.md)에서는 실행 당시의 내용 지문과 확인한 원본 식별자를 기록한다.

[연구 담당 공통 프롬프트](agent-prompt.md) · [위성영상·AIS 항적·PSF·그래프·MP4·두 실행 예제](science-modules.md)

[직접 감시](daily.md#승인한-연구-폴더-직접-감시)가 표시된 프로젝트의 신규 실험은 해당 연구 폴더의 `experiments/` 아래에 기록한다. 실험 선언은 `experiment.yaml`, 실행 선언은 `runs/<id>/run.yaml`에 둔다. 실험 등록·발번과 검증에는 승인된 Producer CLI를 사용한다. 기존 원장이 없거나 이력이 불확실하면 발번을 중지한다. 포털의 incoming에 원장이나 실험을 중복 생성하지 않는다. 제목과 상태는 연구 원본의 `project.yaml`에서 관리한다. 포털은 `status`, `project_type`, `description`에 입력한 짧은 공개 문자열도 읽는다. 결과 파일은 선언에 연결해야 표시된다.
