# 문제 해결

| 증상 | 먼저 확인할 내용 |
| --- | --- |
| `conda` 또는 PORTAL을 찾지 못함 | `conda info --base`, `conda env list`를 확인한다. 설치가 없다면 [설치 절차](installation.md)를 따른다. |
| 이미 PORTAL이 있음 | 소유자와 용도가 맞으면 `./scripts/environment.sh check` 후 `./setup.sh --use-existing`을 실행한다. 다른 프로젝트 환경에 패키지를 추가하지 않는다. |
| 환경 검증 실패 | `./scripts/environment.sh verify`의 차이가 Conda 빌드인지 pip 버전인지 확인한다. 재현이 필요하면 별도 설치에서 잠금을 복원한다. |
| npm 오프라인 설치 실패 | 일반 캐시에 필요한 패키지가 없을 수 있다. 승인된 패키지 저장소에 연결할 수 있을 때 `--offline`을 빼고 다시 설치한다. |
| 웹 빌드 실패 | `uname -sm`, `node -p process.arch`, `node --version`을 확인한다. 지원 플랫폼에서 `cd web && npm run build`로 오류를 확인한다. |
| 포털 접속 실패 | `./portal status`와 `./doctor.sh`를 확인한다. 다른 앱이 포트를 쓰면 기존 앱에 영향을 주지 말고 포트 충돌을 먼저 해결한다. |
| 중지 후 설치가 차단됨 | `.local/service.json`이 남아 있을 수 있다. 다른 프로세스의 PID를 종료하지 않는다. 이 설치에서 서버가 실행되지 않음을 별도로 확인한 후 오래된 기록을 로컬에 따로 보관한다. |
| 연구 자료가 보이지 않음 | 설정 모드와 현재 셸의 `SATGEO_ROOT`를 확인한다. `./portal validate PATH`로 선언을 점검하고 `./portal reindex` 후 화면을 새로고침한다. |
| 특정 탭만 표시되지 않음 | `./portal validate-view PATH`, `./portal inspect-view PROJECT/EXPERIMENT`, `./portal modules`로 입력과 버전을 확인한다. |
| 앱 상태가 미확인임 | `./portal validate-services`로 등록을 먼저 검사한다. 포트, 프로세스 신원, 허용된 상태 조회와 프레임 정책은 각각 확인한다. |
| 업데이트가 거부됨 | `git status --short`, `git branch --show-current`, `./version.sh`로 현재 작업을 확인한다. [별도 체크아웃](updating.md)으로 복구할 수 있다. |

문제를 공유할 때는 버전과 실패 단계, 비밀값을 지운 오류 요약만 사용한다. 원본 설정, 전체 명령행, 로그, 연구 자료, 실제 화면 캡처를 외부 이슈에 첨부하지 않는다.
