# 독립 연구 에이전트 예제

포털 설치 폴더에서 다음 블록을 순서대로 실행한다. 고유한 임시 폴더에 합성 데이터만 생성하며 현재 서버의 설정과 색인을 변경하지 않는다.

## 신규 프로젝트와 안전한 ID 배정

```sh
work="$(mktemp -d)"
work="$(cd "$work" && pwd -P)"
project="$work/projects/sample-lab"
./portal init-project "$project" --title '모의 관측 연구'
./portal init-series "$project/series/OBS" --title '표본 검산'
./portal next-id "$project" --series-id OBS
folder="$(./portal allocate-experiment "$project" --series-id OBS --slug count --title '표본 수 확인')"
experiment="$project/experiments/$folder"
run="$experiment/runs/r01"
./portal init-run "$run"
./portal add-dataset "$run" synthetic-points-v1
./portal set-status "$experiment" running --expected planned
./portal set-status "$run" running --expected planned
```

`next-id`는 확인용이다. 다음 번호의 생성과 예약은 `allocate-experiment`가 한 번에 수행한다. 출력은 생성한 폴더 이름이다. 실험 번호가 연구 원장에서 이미 지정됐다면 [기존 ID 방식](agent-integration.md)을 사용한다.

## 합성 결과 준비와 검산

```sh
printf 'sample,value\nA,1\nB,2\n' > "$run/points.csv"
printf 'samples: 2\n' > "$run/config.yaml"
printf '%s\n' '{"count":{"value":2,"unit":"count","condition":"synthetic-points-v1"}}' > "$run/metrics.json"
./portal add-artifact "$run" points.csv --kind table --artifact-id points --title '두 개의 표본'
./portal attach-files "$run" --metrics --config
./portal validate "$experiment"
```

## 선언형 화면과 완료

```sh
cat > "$run/view.yaml" <<'YAML'
schema_version: 1
tabs:
  - id: count-check
    title: 표본 수
    panels:
      - id: counts
        module: metrics-table
        inputs: {metrics: metrics}
YAML
./portal validate-view "$run/view.yaml"
./portal set-status "$run" completed --expected running
./portal set-status "$experiment" completed --expected running
./portal validate "$experiment"
SATGEO_ROOT="$work" ./portal inspect-view sample-lab/OBS-001 --run r01
```

실제 프로젝트에서는 측정한 결과와 검산을 사용한다. 위 임시 디렉터리는 자동으로 실제 연구 프로필에 포함되지 않는다. 화면 반영은 포털에 연결된 루트에서만 이루어진다.

[연구 담당 공통 프롬프트](agent-prompt.md) · [위성영상·AIS 항적·PSF·그래프·MP4·두 실행 예제](science-modules.md)
