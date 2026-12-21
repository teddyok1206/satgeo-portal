# 기존 자료의 읽기 전용 연동

표준 실험은 projects 바로 아래의 프로젝트 ID와 그 아래 experiments 한 단계에서 발견한다. 실험과 실행의 출처는 해당 선언 폴더다. 명시적 결과만 미리보기에 등록한다. 등록과 생성을 [공통 계약](experiment-contract.md)으로 해결할 수 있으면 어댑터는 필요 없다.

형식이 다른 로컬 원장은 포털 관리자가 검토한 `.local/adapter.py`에 연결한다. 이 파일은 Python 실행 권한이 있는 신뢰 코드다. 연구 폴더의 코드를 불러오지 않는다. research 모드에서 local_adapter를 명시적으로 활성화해야 한다.

```python
def collect(root, projects, issues):
    """Return projects, extra catalog experiments and system IDs with viewer URLs."""
    return projects, [], {}


def storage(root, projects, storage):
    """Append verified audit records to the local storage list."""
    return storage
```

반환 구조는 app/adapters.py와 web/src/model.ts를 기준으로 확인한다. 모든 프로젝트의 id와 실험 key를 일관되게 구성한다. 경로는 루트 기준 상대경로로 제한한다. 기존 실행 위치가 다르면 legacy_path에 해당 실행 폴더를 기록한다. 파일은 app.safe의 제한을 적용하고 app.artifacts.describe로 등록한다. 실험 전용 결과와 공통 결과를 혼합하지 않는다. 상태 근거가 없으면 unknown으로 둔다. 처리할 수 없는 항목은 issues에 요약만 남긴다. 어댑터 전체가 실패하면 표준 기록으로 복귀한다.

개인 어댑터와 그 테스트는 저장소 밖에서 보존한다. 독립 앱은 [서비스 등록](service-integration.md)을 사용한다. 운영 서비스 제어와 연구 모듈 import는 어댑터 역할에 포함되지 않는다.
