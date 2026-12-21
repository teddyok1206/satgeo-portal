# 저장공간과 연구 관계

내장 저장공간은 색인 시점의 `disk_usage`와 등록한 로컬 경로를 사용한다. 프로젝트, 실험, 공용 데이터·코드·과제의 상위 위치만 표시한다. 전체 디스크를 순회하지 않는다. 경로를 검색하고 연결된 프로젝트에서 그래프를 열 수 있다. 그래프는 선언·실행 출처와 확인된 귀속 관계로 구성한다. 명시되지 않은 연관성을 물리적 인접성으로 추론하지 않는다.

다른 장치는 [개인 어댑터](project-adapters.md)의 storage에서 과거 조사나 승인된 상태만 등록한다. 필수 필드는 id, title, status, source, entries와 missing이다. 각 entries에는 공개 가능한 path, 선택적인 project_id와 바이트 단위 size를 넣는다. indexed_at, total, available로 조사 시각·전체·가용 공간을 기록한다. 실제 외장 항목에만 external을 true로 설정한다. 화면은 connected, disconnected, unknown, future를 구분한다. 과거 조사만 있으면 unknown을 유지한다. 향후 NAS, 서버, 클라우드는 계획 단계로만 등록할 수 있다.

연결이 끊긴 장치를 열거나 클라우드 파일을 내려받지 않는다. 의존성 누락은 미확인과 구분해 출처 및 기준 시점을 덧붙인다. 저장장치의 개인 경로, 장비 식별자, 원장과 조사 스냅샷은 버전 관리 대상에서 제외한다.

## 선택적 입력 위치 매핑

개인 프로필의 `.local/config/storage.yaml`에 승인된 위치만 기록한다. 기본 상태에서는 외장 장치의 마운트 상태를 조사하지 않는다.

```yaml
schema_version: 1
devices:
  - id: archive
    title: Sample archive
    volume_name: Sample
    locations:
      - {project_id: demo, dataset_id: samples-v1, path: data/samples}
```

`volume_name`을 명시한 외장 장치에 한해 색인 시 macOS의 마운트 목록을 읽고 일치하는 항목이 있는지 확인한다. 장치 연결만 바뀌었다면 상단 새로고침을 사용한다. 해당 장치의 디렉터리를 열거나 용량을 자동으로 다시 조사하지 않는다. 장치 연결과 파일 가용성은 구별한다. 등록된 프로젝트와 실행의 데이터 ID가 일치할 때만 그래프에 연결한다. 미연결과 파일 미확인은 다르게 표시한다. 과거의 용량과 조사 시각은 현재 연결 확인 시각과 분리해 보존한다.
