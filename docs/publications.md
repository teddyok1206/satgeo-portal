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
