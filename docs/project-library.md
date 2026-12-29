# 자료실

프로젝트 화면의 **자료실** 탭은 `literature/`와 `datasheets/`의 파일을 나열하고 Mac의 기본 앱으로 연다. 포털은 파일을 복사하거나 고치지 않는다.

기존 폴더는 프로젝트 루트의 선택 파일 `library.yaml`로 등록한다. 여러 종류의 서류가 섞인 폴더는 `files`에 표시할 파일만 적는다.

```yaml
schema_version: 1
project_id: sample-lab
folders:
  - path: references/papers
    label: 참고 문헌
  - path: vendor
    label: 단말기
    files: [manual.pdf]
```

- `planning.yaml` 조사 항목의 `files: [datasheets/sample.pdf]`는 기획 탭에서 같은 버튼으로 열린다.
- 시스템 자료실은 일상용 배포 설정의 `project_access.system_folders`에 시스템 ID와 폴더 inode를 승인한 경우에만 표시한다. 서비스 제어 권한은 생기지 않는다.
- 문서와 도면 형식만 연다. 앱, 스크립트, HTML과 매크로 형식은 제외한다. 신분증이나 결제 서류로 보이는 이름은 숨기지만 모든 민감 문서를 판별하지는 못한다.
- 브라우저는 서버가 발급한 문서 ID만 보낸다. 파일 이름은 카탈로그와 검색에 넣지 않는다.
