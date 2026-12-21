# 개인 환경 백업과 복원

Git에서 소프트웨어를 복원해도 개인 장치의 연구 연결 정보는 복원되지 않는다. 설치를 옮기거나 기존 설치를 정리하기 전에 아래 항목을 확인한다.

| 구분 | 대상 | 복구 방법 |
|---|---|---|
| A · Git | 공통 코드, 기본 모듈, 스키마, 템플릿, 데모, 환경 잠금 | 원하는 태그나 커밋을 별도 디렉터리에 복제한다. |
| B · 개인 자산 | `.local/config/`의 `portal.yaml`, `discovery.yaml`, `storage.yaml`, `services/*.yaml`, `management/*.json`, `views/projects/…/view.yaml`, `modules.json`, 별도 `.local/adapter.py`와 등록한 `.local/modules/`의 현재 소스 | 아래 개인 ZIP으로 보존한다. 복원 시 실행 권한을 다시 검토한다. |
| B · 별도 보존 | 실제 원본 연구 폴더, 연구별 어댑터의 외부 의존성, 개발 중이거나 과거 버전인 모듈 원본, 산출물의 메타데이터를 포함할 수 있는 View 스냅샷, 감사 기록 | 연구별 접근 권한과 보존 정책에 맞춰 별도로 관리한다. 이 ZIP에서는 제외한다. |
| C · 파생물 | 색인, 임시 파일, 빌드 산출물, 패키지, 프로세스 기록 | 설치·빌드·재색인으로 구성한다. 과거 로그와 실행 내역은 복원되지 않는다. |
| D · 보안 자산 | 환경 변수 값, 키체인, 인증 키, 비밀번호, 서비스 제어 승인과 일회용 키 | 안전한 별도 수단으로 관리한다. 새 장치에서 승인과 인증을 다시 수행한다. |

## 내보내기

개인 모듈과 설정의 변경을 마친 뒤 로컬 설치 루트에서 실행한다. 새 파일 이름을 지정한다. ZIP을 클라우드 동기화 경로나 저장소에 두지 않는다.

```sh
./portal personal-check
./portal personal-export ../portal-profile-v01.zip
./portal personal-check ../portal-profile-v01.zip
```

- 인자 없는 `personal-check`는 현재 보존 대상의 내용을 검사하고 경로를 출력한다. ZIP을 생성하지 않는다. 경로에도 개인 정보가 있을 수 있으므로 출력 공유에 유의한다.
- 백업은 허용한 상대경로에서만 일반 파일을 읽는다. YAML·JSON 설정은 데이터로 다시 기록하므로 주석과 서식이 보존되지 않는다. 검토 대기 중인 구형 모듈 경로는 [모듈 등록](module-development.md)을 먼저 완료한다.
- 의심되는 인증값이나 비공개 필드가 발견되면 등록 자산의 내보내기를 중지한다. 실행 환경 변수는 참조 이름만 보존한다. 코드에 삽입한 임의의 비밀값과 미공개 내용을 전부 탐지할 수는 없다. 개인 코드와 설정을 직접 검토하고 키체인 등에서 인증정보를 관리한다.
- ZIP에는 항목별 크기와 SHA-256을 담은 `manifest.json`이 있다. 압축하지 않은 일반 항목 512개, ZIP 32 MiB까지 허용한다. 검사에서 손상과 경로 이탈, 링크, 미등록 코드, 중복 경로를 거부한다. ZIP은 소유자만 읽고 쓸 수 있게 만들며 암호화하거나 전자서명하지 않는다. 신뢰한 원본에서 받은 파일만 사용한다.
- 실제 결과, 원본 데이터, Git 이력, 운영 DB, 서비스 제어 승인, 설치한 LaunchAgent, 캐시와 로그는 포함하지 않는다. 내보내기와 복원 명령은 원격 전송을 수행하지 않는다.

## 다른 Mac 또는 별도 설치에 복원

개인 ZIP과 연구 루트는 설치 디렉터리 외부에 준비한다. 새 체크아웃에서 **초기 설정을 만들기 전에** 복원한다. 이미 `./setup.sh`를 실행해 데모 설정이 생성되었다면 그 설치를 보존하고 새 체크아웃에서 수행한다. 환경 검증에 사용한 빈 `.local/`은 허용한다.

1. Apple Silicon macOS, Miniforge, Node와 Git을 준비한다. 전용 PORTAL이 없으면 `./scripts/environment.sh restore`로 생성한다. 기존 전용 환경이 있으면 `./scripts/environment.sh check`로 확인한다.
2. 현재 컴퓨터의 연구 디렉터리를 `NEW_ROOT`로 지정하고 다음 절차를 따른다. `--root`를 생략하면 기록된 루트를 사용한다. 상대경로는 새 설치 폴더 기준이다.

```sh
./portal personal-check ../portal-profile-v01.zip
./portal personal-import ../portal-profile-v01.zip --root "$NEW_ROOT"
./portal personal-import ../portal-profile-v01.zip --root "$NEW_ROOT" --apply
./portal module-list
```

3. 미리보기는 적용 대상 파일, 설정 충돌, 루트 변경 여부와 실행 권한 해제 여부를 보여준다. 적용은 검증한 파일로 만든 새 프로필 디렉터리를 한 번에 발행한다. 기존 설정과 병합하거나 같은 이름의 파일을 덮어쓰지 않는다.
4. `--root`는 연구 루트만 바꾼다. 장치 이름, 앱 경로, 작업 디렉터리, 실행 파일과 환경 변수의 실제 값은 새 컴퓨터에서 확인한다. 개인 어댑터와 모듈은 코드 검토 후에만 허용한다. 어댑터는 `.local/config/portal.yaml`의 `local_adapter`를 명시적으로 활성화한다. 모듈은 `./portal module-check .local/modules/<sha256>/<id>` 결과를 검토한 후 `./portal module-enable ID --trust SHA256`으로 승인한다. 승인하지 않은 모듈은 해당 패널에 오류를 표시할 수 있다.
5. 기존 서비스는 조회 권한만 유지한다. [서비스 관리](service-management.md)의 승인 절차를 새로 진행한다. 복원 과정에서는 서비스를 실행하지 않는다.
6. `./setup.sh --use-existing`으로 웹을 빌드한 다음 `./doctor.sh`와 `./start.sh`로 확인한다. 새 설치에 데이터와 설정이 있는지 먼저 확인하고 기존 프로필은 보존한다.

## 재현 시험

PORTAL 환경에서 `python -m pytest -q tests/test_personal.py tests/test_extensions.py`를 실행한다. 기존 파일과 설정 충돌, 무결성 오류, 링크, 민감정보 및 신뢰 해제를 합성 자료로 검사한다. 재설치·새 루트 연결과 브라우저 검증은 `python -I scripts/extension_check.py`로 진행한다. 이 시험은 npm 캐시와 Chrome을 사용한다.
