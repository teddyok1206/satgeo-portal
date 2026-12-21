# 설치 위치와 데이터 위치

개인 파일은 설치 경로의 `.local/` 아래에 둔다. Git은 이를 추적하지 않는다. 새 체크아웃은 [예시](../config/portal.example.yaml)처럼 데모로 시작한다. 포털을 중지한 뒤 `./portal configure --root "$RESEARCH_ROOT"`로 초기화한다. 기존 설정을 교체할 때만 `--replace`를 추가한다. 설정 파일은 교체 전에 별도로 보관한다.

| 설정 | 의미 |
| --- | --- |
| schema_version | 정수 1 |
| mode | demo는 동봉된 합성 프로젝트, empty는 빈 상태, research는 지정한 로컬 루트 |
| root | research에서만 사용한다. 절대경로, 홈의 ~ 또는 설치 위치 기준 상대경로 |
| local_adapter | 기본 false. 관리자가 직접 검토해 설치한 .local/adapter.py만 활성화 |

```yaml
schema_version: 1
mode: research
root: ~/research
local_adapter: false
```

설정 파일은 `.local/config/portal.yaml`이다. 환경변수 SATGEO_ROOT가 있으면 해당 위치에 공통 규격만 사용한다. 이때 저장된 서비스, 전용 어댑터, 개인 View 오버레이는 적용되지 않는다. 한 번만 환경변수를 지정한 경우 후속 reindex에도 같은 값을 지정한다. 설정을 바꾼 뒤 기존 프로세스를 종료하고 다시 시작한다. 경로에는 링크, 클라우드 동기화 폴더, 외부 마운트를 사용하지 않는다.

- 개인 서비스는 `.local/config/services/*.yaml`, 개인 화면은 `.local/config/views/projects/<project_id>/` 아래에 둔다.
- 명시적으로 설치하는 외부 모듈 목록은 `.local/config/modules.json`에 둔다. 모듈은 설치 단위로 번들에 포함되므로 데모와도 공유된다. 개인 코드가 없는 배포는 별도 체크아웃에서 새로 빌드한다.
- 데이터 위치는 `ROOT/projects/<project_id>/experiments/<folder>/experiment.yaml`을 따른다. 형식이 다른 자료는 [로컬 어댑터](project-adapters.md)를 사용한다.
- `./portal configure --empty --replace` 또는 `./portal configure --demo --replace`는 현재 모드 설정만 바꾼다. 연구 원본과 기존 색인 파일은 삭제하지 않는다.

신뢰한 기관별 브라우저 검증을 추가하는 경우, 관리자가 직접 검토한 로컬 코드만 사용한다. research 모드에서 local_adapter가 true이고 `./portal browser-test --app-preview`를 명시적으로 실행했을 때만 `.local/checks/research_browser.py`를 실행한다. 일반 테스트에는 이 파일을 사용하지 않는다.

## 선택 기능

자동 갱신은 [discovery.yaml](discovery.md), 입력 위치는 [storage.yaml](storage-integration.md), 운영자 승인 대상은 [management/](service-management.md)에서 관리한다. 실험에는 제어 권한이 없다. 성과 원장은 프로젝트 폴더의 [publications.yaml](publications.md)에 둔다. 다른 설치로의 이동은 [개인 프로필 복구](personal-recovery.md)를 참고한다.
