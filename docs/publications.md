# 연구 성과와 출처

프로젝트 폴더의 `publications.yaml`에서 같은 결과를 여러 논문과 발표에 연결한다. 새 문서만 추가하면 기존 실험을 수정하지 않아도 된다. 먼저 [합성 성과 원장](../demo/projects/demo/publications.yaml)과 [규격](../schemas/publications.schema.json)을 확인한다.

```yaml
schema_version: 1
publications:
  - id: example-paper
    kind: manuscript
    title: 합성 표본의 오차 분석
    funded_projects: [sample-grant]
    sources:
      - experiment_id: DEMO-002
        run_id: r02
        artifact_id: curve
        source_id: waveform-01
        sha256: "c0fc40c3d4acdd419c8b1f49bb684a0b04325718406328088d602da8b7266b80"
        figure: Figure 1
        basis: 실행에서 생성한 파형을 인용
        view_version: review-v01
        module_versions: {image-viewer: "1.0.0"}
```

- 프로젝트에서 고유한 `id`와 제목을 사용한다. `kind`는 manuscript, presentation, poster, submission, report, technical_report 중 선택한다. `conference`는 확인한 학회 ID, `funded_projects`는 확인한 지원 과제 목록이다.
- 출처 하나에 실험 ID 하나를 명시한다. 프로젝트가 다르면 `project_id`를 추가한다. 실험 공통 결과는 `run_id`를 생략한다. 실행의 결과에는 해당 실행 ID와 안정적인 `artifact_id`를 함께 적는다. ID가 없거나 파일이 사라진 출처는 미확인 상태로 보존한다. 다른 실행의 결과를 대신 선택하지 않는다.
- 그래프에서 선언된 원고는 `manuscript:demo/example-paper` 같은 프로젝트 한정 ID를 쓴다. 기존 `related_publications`에서 이 노드를 직접 지칭하려면 `demo/example-paper`를 쓴다. 한정되지 않은 기존 이름은 별도 참조로 남는다. 정확한 Figure와 실행을 역추적하려면 성과 원장의 sources를 기록한다.
- `figure`, `basis`, `view_version`, `module_versions`는 작성자가 실제 사용 근거를 남기는 선택 항목이다. 버전 문자열만으로 발표 시점의 파일 내용이나 렌더러가 고정되지는 않는다. `inspect-view --save` 결과와 당시 소스·파일 보존은 별도로 관리한다. 실행에는 확인한 `git_commit`, `working_tree_dirty`, 환경, 파라미터와 데이터 ID를 기록한다.

`./portal validate-publications demo/projects/demo`로 선언을 검사한다. 등록된 루트의 해석 상태는 `./portal doctor`, 화면의 색인 경고와 **연구 성과 → 연구 계보**에서 확인한다. 과제 링크를 누르면 해당 과제의 문서만 표시된다. 원본 링크는 선택한 실행과 파일을, 실험 ID는 해당 실행의 상세 페이지를 연다. **설정** 탭에서 실행 조건과 입력을 확인하고 **관련 연구** 탭에서 인용한 성과를 찾는다.

## 출처 고정과 이전 링크

이 예시의 지문은 데모 실행 r02의 curve.svg 원본을 대상으로 한다. 생산 시 완성한 파일에 `shasum -a 256 FILE`을 실행하고 64자리 소문자 해시만 적는다. 예약 원장이 있는 새 실험에는 해당 선언의 `experiment_uid`도 옮긴다. 표에는 `figure` 대신 `table`을 사용한다. 논문 하나 안에서 `source_id`는 대소문자를 구별하지 않고 유일해야 한다.

인용 키에는 성과, 출처 ID, 원본 프로젝트·실험·실행·산출물과 지정한 지문이 반영된다. 출처 ID가 없으면 전체 출처 선언을 정규화한다. 배열 순서에는 의존하지 않는다. 이동·삭제로 해석하지 못하면 원본을 복원한다. 이전 순번 링크는 미확인으로 남겨 두고 원문 근거를 대조한 뒤 새 북마크를 만든다.

지문을 지정한 12 MiB 이하의 로컬 결과만 색인 시 읽어 대조한다. 변경되지 않은 실험의 검사 결과는 증분 색인에서 재사용한다. 초과·누락·불일치 시 연결하지 않는다. 지문이 없는 기존 선언은 ID 기준인 미검증 참조다. 동일 ID의 내용 불변을 보장할 수 없다. 결과와 원고에 쓰인 파일을 별도로 보존한다. `validate-publications`는 선언의 구조를 검사한다. 실제 지문 대조 결과는 색인과 성과 화면에서 확인한다.

실행의 Git 커밋과 작업 트리 변경 여부는 각각 그 실행의 기록만 표시한다. 코드 버전과 환경의 실험 공통값은 출처를 덧붙인다. Run에 선언한 결과가 누락되면 공통 결과로 대체하지 않는다.
