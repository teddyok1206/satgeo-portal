# SATGEO Design System · Quiet · Precise · Responsive

이 문서와 [화면 규격](design-system.md)은 포털과 연구별 모듈이 함께 따르는 기준이다. 선택과 계층은 움직임이 끝난 뒤에도 색, 선, 문구로 식별할 수 있어야 한다. 연구자가 이동을 요청했을 때만 관측 화면의 카메라를 움직인다.

## 설정과 적용 범위

**설정 → 화면 동작**에서 방향키로 선택한다. 선택값은 현재 브라우저의 같은 출처에 `satgeo.motion.v1`로 저장하고 열린 탭과 동기화한다. 저장할 수 없으면 탭에서만 유지한다. 원장이나 실험 설정에는 기록하지 않는다.

| 선택 | 화면 동작 |
|---|---|
| Full | 기본 이동 거리의 1.5배. 카메라 목표 위치와 실제 데이터에는 배율을 적용하지 않는다. |
| Subtle · 기본 | 제목 6px, 짧은 목록 3px. 빠르게 시작해 감속한다. |
| Reduced | 공간 이동과 순차 재생이 없다. 색상 피드백만 최대 80ms 허용한다. |
| Off | 시간 보간 없이 최종 상태를 표시한다. |
| Follow System | 운영체제의 동작 줄이기를 브라우저가 보고하면 Reduced, 그 외에는 Subtle을 적용한다. |

숨긴 탭은 진행 표시와 카메라, 강조 예약을 멈추고 최종 상태를 유지한다. 화면 밖 그래프도 같은 원칙을 따른다. 정상 상태를 알리기 위해 반복 모션을 사용하지 않는다.

## 토큰과 진입점

시간과 거리는 [tokens.ts](../web/src/motion/tokens.ts) 한 곳에서 정한다. 새 컴포넌트가 시간을 직접 정하지 않는다.

| 토큰 | ms | 적용 |
|---|---:|---|
| instant | 0 | 수치, 포인터, 프레임, 분할선 |
| micro | 80 | 누름 |
| fast | 120 | 색상, 아이콘, 검색, 출처 강조 간격 |
| normal | 180 | 탭, 메뉴 선택선, 폴더 트리 |
| medium | 240 | 탐색기와 속성 패널, 대화상자 도구 모음 |
| slow | 320 | 집중 모드 진입 |
| extended | 450 | 그래프 카메라, 새 실험 노드, 시작 화면의 궤도 |
| fit | 200 | 명시적인 화면 맞춤과 초기화 |
| highlight | 1000 | 새 색인에서 처음 본 실험 행 |
| cycle / stopping | 960 / 1600 | 서비스 시작 및 종료 대기 중 표시만 반복 |

- [provider.tsx](../web/src/motion/provider.tsx)가 실제 표시 정책과 CSS 변수 `--motion-*`, `--travel-*`, `--motion-feedback`, `--ease-out`, `--ease-in-out`을 주입한다. 공통 색·글자·선·여백은 [styles.css](../web/src/styles.css)의 `:root`를 참조한다.
- [presets.ts](../web/src/motion/presets.ts)는 진입·폭·자리 이동을 정의한다. [transitions.ts](../web/src/motion/transitions.ts)의 `play`는 같은 요소의 이전 동작을 취소한다. React 상태가 화면의 기준이며, 전환이 생략되거나 중단돼도 입력 처리는 완료한다.
- [hooks.ts](../web/src/motion/hooks.ts)는 메뉴와 탭 위치, 스크롤 복원, 검색 결과 진입과 신규 ID를 다룬다. 셸·그래프·뷰어·상태 규칙은 각 기능의 motion CSS에 둔다. 화면 전체 캡처를 겹치는 전환과 `transition: all`은 사용하지 않는다.
- 공용 컴포넌트는 `useMotion()`을 사용한다. 외부 모듈은 기존 `ModuleProps`의 선택 필드 `motion`에서 읽기 전용 정책을 받는다. 별도 import나 View 변경은 필요 없다. 정책을 받지 못한 경우 즉시 표시한다.

```tsx
// Apply only to control chrome, never to the image or a container of measurements.
const duration = props.motion?.feedback ?? 0;
return <button style={{transition: `color ${duration}ms var(--ease-out)`}}>범례</button>;
```

## 장면별 동작과 검토 기준

1. **열기와 탐색**　초기 색인 응답이 fast 이후에도 대기 중이면 궤도를 한 번만 그린다. 응답이 도착하면 즉시 콘텐츠로 전환한다. 본문 제목과 필터에만 짧은 진입을 적용한다. 실험 탭은 드래그 또는 ⌥/Alt와 좌우 방향키로 정렬한다. 목록은 검색·필터·페이지를 주소에 보존하고 실행별 스크롤은 현재 작업공간에서 최대 80개까지 기억한다.
2. **관측**　이미지와 지표 및 그 조상 요소에 페이드·블러·밝기 보간을 적용하지 않는다. `data-scientific` 표시는 검토 경계다. 확대·드래그·휠·계측·데이터 교체는 즉시 전달한다. 오직 맞춤 명령에만 `{type:'viewport', value:{zoom:1,x:0,y:0}, fit:true}`를 보낸다. 동기 그룹이 같은 카메라를 공유하고 중간에 새 입력을 받으면 화면에 보이는 지점부터 제어권을 넘긴다. 분할선은 드래그·방향키로 조절하고 Enter로 균등 분할한다.
3. **출처**　연구 성과의 Figure 또는 Table에서 **출처 추적**을 누른다. 그래프의 **Trace Provenance**로 다시 재생하거나 **즉시 표시**를 고른다. [provenance.ts](../web/src/provenance.ts)가 기록된 인용, 원본, 소유 실행, 실험과 입력을 검증한다. 강조 순서는 의존 관계를 읽는 순서다. 연결선은 실제 방향과 근거를 유지한다. 실험 공통 입력은 별도 표시한다. 지문 불일치와 누락을 추측으로 연결하지 않는다. 필터로 가려진 경로는 **전체 경로 보기**에서 확인한다.
4. **서비스와 저장공간**　감시 결과가 상태를 결정한다. 작업 수와 용량 숫자는 즉시 갱신한다. 오류·재연결은 상태가 바뀔 때만 한 번 표시한다. 독립 앱 내부는 그대로 두고 포털이 소유한 도구 모음만 전환한다. 권한이 사라지면 프레임을 즉시 제거한다. 저장공간에서 네트워크 아이콘은 선택한 프로젝트의 등록 경로를 뜻한다. 미연결·미확인은 별도 상태로 둔다.
5. **성능**　그래프는 최대 600개 노드의 고정 배치를 재사용한다. 화면 밖이거나 안정화된 상태에서 반복 계산을 돌리지 않는다. 인덱스 변경을 프레임마다 감시하지 않는다. 관측값을 렌더링하는 코드와 이동 효과를 분리한다.

## 격리 검증

개인 설정이 없는 데모 설치에서 PORTAL Python을 사용한다. Chrome 검사마다 임시 데이터와 별도 루프백 포트를 쓴다. 상태 검사는 합성 응답과 모의 가시성 이벤트를 사용한다. 운영 장비와 독립 앱에서의 실측은 별도 검증한다.

```sh
make check
python -IB scripts/motion_check.py
python -IB scripts/viewer_motion_check.py
python -IB scripts/status_motion_check.py
python -IB scripts/extension_check.py
python -IB scripts/isolated_check.py
python -IB scripts/rc2_browser.py
```
