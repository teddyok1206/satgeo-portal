# 설치와 첫 실행

## 요구사항

현재 지원하는 설치 대상은 Apple Silicon macOS다. Git, Miniforge의 Conda, arm64 Node.js 22.18 이상과 npm을 준비한다. Node.js 24.x를 권장한다. 테스트 명령에는 Make, 브라우저 검증에는 Google Chrome이 필요하다. 새 설치에는 저장소 접근 권한과 패키지 다운로드 연결이 필요하다. 포털의 기본 UI는 로컬 파일을 사용한다.

저장소의 복제 주소를 `REPOSITORY`에 설정한 뒤 로컬 디스크에서 실행한다. 주소에 인증정보를 포함하지 않는다.

```sh
git clone "$REPOSITORY" satgeo-portal
cd satgeo-portal
./setup.sh
./start.sh
```

새 설치는 전용 PORTAL 환경을 복원하고, 로컬 설정을 초기화하고, 웹 의존성을 설치해 빌드한 뒤 진단한다. 이미 설치된 PORTAL은 자동으로 변경하지 않는다. 서버를 바로 시작하려면 `./setup.sh --start`를 쓸 수 있다. 기본 주소는 [http://127.0.0.1:18787/](http://127.0.0.1:18787/)이다. 시작 명령은 포털 서버만 실행한다.

## 설치 옵션

| 명령 | 최초 설정 |
| --- | --- |
| `./setup.sh --demo` | 기본값. 포함된 합성 결과를 읽는다. |
| `./setup.sh --empty` | 연구 자료가 없는 상태에서 화면을 확인한다. |
| `./setup.sh --root "$RESEARCH_ROOT"` | 사용자가 지정한 기존 로컬 디렉터리의 연구 기록을 읽는다. |
| `./setup.sh --use-existing` | 포털용으로 확인한 기존 PORTAL에서 패키지 검사만 수행하고 웹을 설치·빌드한다. |
| `./setup.sh --use-existing --demo --offline` | 준비된 환경과 npm 캐시에 잠금 파일의 모든 배포본이 있을 때 사용한다. |

기존 `.local/config/portal.yaml`은 설치를 반복해도 유지된다. 설치 모드는 설정이 없을 때만 적용된다. 이미 포털을 실행 중이면 `./portal stop` 후 재설치한다. npm은 이 체크아웃의 `web/node_modules`를 잠금 파일 기준으로 교체한다. 운영 중인 다른 서비스나 연구 프로젝트의 패키지를 설치 대상으로 삼지 않는다.

## 연구 자료 연결

포털과 연구 폴더는 서로 다른 위치에 두어도 된다. `RESEARCH_ROOT`에는 `projects/`를 포함한 기존 로컬 루트의 절대경로를 지정한다. 원본 실험의 관리 규칙은 [실험 계약](experiment-contract.md)을 따른다.

```sh
./portal stop
./portal configure --root "$RESEARCH_ROOT" --replace
./doctor.sh
./start.sh
```

`--replace`는 개인 설정 파일을 새 프로필로 교체한다. 직접 추가한 설정은 먼저 별도 보관한다. 데모로 돌아가려면 두 번째 명령에서 `./portal configure --demo --replace`를 사용한다. 한 번만 다른 경로를 사용하려면 `SATGEO_ROOT="$RESEARCH_ROOT" ./start.sh`처럼 지정한다. 이때 개인 어댑터와 서비스 등록은 적용되지 않는다. 설치 시 `SATGEO_ROOT`가 설정돼 있으면 별도 모드 옵션 없이 해당 경로로 초기화한다. 데모 검증 전에는 이 변수를 해제한다.

## 확인

- `./version.sh`는 버전과 사용 가능한 Git 커밋을 표시한다.
- `./doctor.sh`는 현재 설치, View와 서비스 등록, 색인 대상을 검사한다.
- `./portal status`와 `./portal stop`은 이 체크아웃에서 기동한 포털만 식별한다.
- `make check`는 Git 체크아웃에서 웹 빌드, 정적 검사, 예제 검증, 테스트와 추적 파일 검사를 실행한다.
- `./scripts/verify-local.sh`는 별도 테스트 서비스를 만들어 포털 재시작 시 독립성을 확인하고 Chrome 검증을 수행한다. 포털에 연결해 둔 화면이 있으면 먼저 작업을 마친다.

[환경 복원](../environment/README.md) · [업데이트와 복귀](updating.md) · [문제 해결](troubleshooting.md)

## 개발 후보 검증

```sh
git clone --branch feature/v0.2-research-workflow "$REPOSITORY" portal-candidate
cd portal-candidate
./setup.sh --use-existing --demo
./start.sh
```

기존 PORTAL이 준비된 Mac의 예시다. 전용 환경이 없는 새 Mac은 `--use-existing`을 생략한다. 복원할 개인 ZIP이 있으면 설정 초기화 전에 [복구 안내](personal-recovery.md)를 먼저 따른다. 이전 버전의 개인 모듈은 [이행 문서](migration.md)를 확인한다.
