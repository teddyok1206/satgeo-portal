# 연구 프로젝트 공통 지침 초안

PORTAL_DIR은 포털 설치 디렉터리다. 프로젝트의 지침과 쓰기 권한을 확인하고, 신규 실험은 [SATGEO 공통 규격](experiment-contract.md)을 따른다. 기존 연구의 이름·경로·원장을 보존한다.

1. `"$PORTAL_DIR/portal" init-experiment PATH --project-id PROJECT --series-id SERIES --experiment-id ID --title TITLE`로 `projects/PROJECT/experiments/ID_설명`에 새 ID를 확보한다. 충돌 시 기존 폴더를 건드리지 않는다.
2. 실행마다 `"$PORTAL_DIR/portal" init-run PATH/runs/r01`처럼 새 실행 ID를 쓴다. 재실행과 새 질문을 구분한다.
3. 확인한 조건·코드·입력·지표·결과 경로만 기록한다. 비밀값과 원문 로그를 제외한다. 결과를 먼저 저장하고 검증한 뒤 상태를 마지막에 원자적으로 기록한다. 실패·중단·부분 완료도 보존한다.
4. `"$PORTAL_DIR/portal" validate PATH`로 전체 실험을 검증한다. 서버 기동은 필요 없다. [예시와 갱신 절차](agent-integration.md)를 참조한다.

5. 화면 변경은 필요한 단계의 [view.yaml](view-configuration.md)만 수정한다. 안정적인 artifact_id를 사용하고 validate-view와 inspect-view로 확인한다. 모듈은 등록 목록에서 선택한다.
6. 별도 시스템·시뮬레이터는 [개인 등록부](service-integration.md)에 조회 전용으로 등록한다. 사용자 허가 없이 앱을 시작하거나 원본 저장소의 설정을 바꾸지 않는다.
