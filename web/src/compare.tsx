import {useState, useRef} from 'react';
import {ArrowLeftRight, GitCompareArrows} from 'lucide-react';
import {
  canonical,
  comparison,
  cohort,
  defaultPair,
  link,
  result,
  provenance,
  treeState,
  same,
  selectRun,
  sharedKeys,
  title,
  verdict,
  type Choice,
  type Experiment,
  type Metric,
  type Run,
} from './model.ts';
import {Empty, Head, RunSelect, Section, Select, Status, usePortal} from './ui.tsx';
import {ComparisonPictures} from './comparison-pictures.tsx';
import {useInstrument} from './readout.tsx';
import {MetricValue} from './research.tsx';

function Diff({
  left,
  right,
}: {
  left: Record<string, unknown>;
  right: Record<string, unknown>;
}) {
  const [only, setOnly] = useState(false);
  const keys = sharedKeys(left, right);
  if (!keys.length) return <Empty>기록된 값이 없습니다.</Empty>;
  const rows = keys
    .map((k) => {
      const a = canonical(Object.hasOwn(left, k) ? left[k] : undefined);
      const b = canonical(Object.hasOwn(right, k) ? right[k] : undefined);
      return {k, a, b, changed: a !== b};
    })
    .filter((row) => !only || row.changed);
  return (
    <>
      <label className="check row">
        <input type="checkbox" checked={only} onChange={() => setOnly(!only)} />
        다른 값만
      </label>
      {!rows.length ? (
        <Empty>다른 값이 없습니다.</Empty>
      ) : (
        <table className="diff" data-scientific="">
          <thead>
            <tr>
              <th>항목</th>
              <th>A</th>
              <th>B</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({k, a, b, changed}) => (
              <tr className={changed ? 'changed' : ''} key={k}>
                <th>
                  <code>{k}</code>
                </th>
                <td>
                  <code>{a}</code>
                </td>
                <td>
                  <code>{b}</code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
function MetricDiff({
  left,
  right,
  eligible,
}: {
  left: Record<string, Metric>;
  right: Record<string, Metric>;
  eligible: boolean;
}) {
  const keys = sharedKeys(left, right);
  if (!keys.length) return <Empty>기록된 정량 지표가 없습니다.</Empty>;
  return (
    <>
      <table className="diff metrics" data-scientific="">
        <thead>
          <tr>
            <th>지표</th>
            <th>A</th>
            <th>B</th>
            <th>판정</th>
          </tr>
        </thead>
        <tbody>
          {keys.map((k) => {
            const a = Object.hasOwn(left, k) ? left[k] : undefined,
              b = Object.hasOwn(right, k) ? right[k] : undefined;
            const state = eligible ? verdict(a, b) : '판정 보류';
            return (
              <tr key={k}>
                <th>
                  <code>{k}</code>
                </th>
                <td>
                  <MetricValue metric={a} />
                </td>
                <td>
                  <MetricValue metric={b} />
                </td>
                <td data-state={state}>{state}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
interface Side {
  exp: Experiment;
  run?: Run;
  label: string;
}
function Picker({side, onChange}: {side: Side; onChange: (next: Choice) => void}) {
  const {catalog} = usePortal();
  const {exp, run, label} = side;
  return (
    <div className="picker">
      <div className="row">
        <b>{label}</b>
        <Select
          title={'실험 ' + label}
          value={exp.key}
          options={catalog.experiments.map((e) => [
            e.key,
            e.experiment_id + ' · ' + title(e) + ' (' + e.project_id + ')',
          ])}
          select={(key) =>
            onChange({
              key,
              run: selectRun(catalog.experiments.find((e) => e.key === key)!)?.run_id,
            })
          }
        />
      </div>
      <div className="row wrap">
        <Status value={run?.status || exp.status} />
        <RunSelect
          label={'실행 ' + label}
          experiment={exp}
          run={run}
          onChange={(run) => onChange({key: exp.key, run})}
        />
        <a
          className="topic clip"
          title={title(exp)}
          href={link('experiments', exp.key, {run: run?.run_id})}
        >
          실험 열기 ↗
        </a>
      </div>
    </div>
  );
}
function ComparisonFacts({a, b, reason}: {a: Side; b: Side; reason: string}) {
  const describe = (s: Side) =>
    [s.exp.experiment_id, s.run?.run_id || '실험 공통'].join(' · ');
  const unit = (s: Side) =>
    [
      ...new Set(Object.values((s.run ?? s.exp).metrics).map((m) => m.unit || '단위 미기록')),
    ].join(' · ') || '미기록';
  useInstrument({
    title: '실험 비교',
    status: [describe(a), describe(b)],
    values: [
      ['기준 A', describe(a)],
      ['비교 B', describe(b)],
      ['단위 A', unit(a)],
      ['단위 B', unit(b)],
      ['입력', reason || '데이터셋 ID 일치'],
      ['판정', '완료된 기록의 단위·평가 조건·목표 방향을 지표별로 대조합니다.'],
    ],
  });
  return null;
}
export function Compare() {
  const {
    catalog: {experiments},
    route: {query},
    checked,
  } = usePortal();
  const area = useRef<HTMLDivElement>(null);
  if (!experiments.length) return <Empty>비교할 실험이 없습니다.</Empty>;
  const defaults = defaultPair(experiments);
  function side(i: number, label: string): Side | undefined {
    const explicit = query.get(label.toLowerCase());
    const preferred = explicit || checked[i]?.key || defaults[i];
    const exp =
      experiments.find((e) => e.key === preferred) ||
      (!explicit ? experiments[i] || experiments[0] : undefined);
    if (!exp) return;
    const id = explicit ? query.get('r' + label.toLowerCase()) : checked[i]?.run;
    const run = selectRun(exp, id);
    if (id && !run) return;
    return {exp, run, label};
  }
  const a = side(0, 'A'),
    b = side(1, 'B');
  if (!a || !b)
    return (
      <Empty>
        등록되지 않은 실험 또는 실행입니다. <a href="#/compare">기본 비교 열기</a>
      </Empty>
    );
  const ca = {key: a.exp.key, run: a.run?.run_id},
    cb = {key: b.exp.key, run: b.run?.run_id};
  const left = result(a.exp, a.run),
    right = result(b.exp, b.run);
  const reason = cohort(a.exp, b.exp, a.run, b.run);
  return (
    <>
      <ComparisonFacts a={a} b={b} reason={reason} />
      <Head
        actions={
          <>
            {!same(ca, cb) && (
              <button
                onClick={() => {
                  area.current?.scrollIntoView({block: 'start'});
                  area.current
                    ?.querySelector<HTMLElement>('button, select')
                    ?.focus({preventScroll: true});
                }}
              >
                그림으로 이동
              </button>
            )}
            <a className="button" href={comparison(cb, ca)}>
              <ArrowLeftRight />
              순서 교환
            </a>
          </>
        }
      >
        실험 비교
      </Head>
      <div className="split pickers">
        <Picker side={a} onChange={(c) => (location.hash = comparison(c, cb))} />
        <Picker side={b} onChange={(c) => (location.hash = comparison(ca, c))} />
      </div>
      {same(ca, cb) ? (
        <p className="hint row">
          <GitCompareArrows />
          서로 다른 실험이나 실행을 선택하세요.
        </p>
      ) : (
        <>
          <Section>정량 지표</Section>
          <p className={reason ? 'hint' : 'subtle'}>
            {reason
              ? '판정 보류 · ' + reason + ' — 입력 데이터셋을 확인하세요.'
              : 'A 대비 B · 입력 데이터셋 ID 일치 · 완료된 두 기록의 단위, 평가 조건, 목표 방향이 일치할 때만 판정합니다.'}
          </p>
          {(a.run || b.run) && (
            <>
              <h3>실행 지표</h3>
              <MetricDiff
                left={a.run?.metrics || {}}
                right={b.run?.metrics || {}}
                eligible={
                  !reason && a.run?.status === 'completed' && b.run?.status === 'completed'
                }
              />
            </>
          )}
          {((!a.run && !b.run) ||
            Object.keys(a.exp.metrics).length > 0 ||
            Object.keys(b.exp.metrics).length > 0) && (
            <>
              <h3>실험 공통 지표</h3>
              {(a.run || b.run) && (
                <p className="subtle">
                  공통 지표는 참고용으로 표시하며 선택한 실행의 판정에서 제외합니다.
                </p>
              )}
              <MetricDiff
                left={a.exp.metrics}
                right={b.exp.metrics}
                eligible={
                  !reason &&
                  !a.run &&
                  !b.run &&
                  a.exp.status === 'completed' &&
                  b.exp.status === 'completed'
                }
              />
            </>
          )}
          <div ref={area} className="comparison-area">
            <ComparisonPictures a={a} b={b} key={comparison(ca, cb)} />
          </div>
          <Section>실험 노트</Section>
          <div className="split notes">
            {[a, b].map((s) => (
              <div key={s.label}>
                <strong>
                  {s.label} · {s.exp.experiment_id}
                </strong>
                <p>{s.exp.objective}</p>
                <p>{s.exp.method}</p>
                <p>{s.exp.interpretation || s.exp.status_note || '해석 기록 없음'}</p>
                {s.run?.interpretation && (
                  <p>
                    실행 {s.run.run_id} · {s.run.interpretation}
                  </p>
                )}
                <p>{s.exp.limitations}</p>
              </div>
            ))}
          </div>
          <Section>코드와 환경</Section>
          <div className="split">
            {[a, b].map((side) => {
              const data = result(side.exp, side.run);
              return (
                <div key={side.label} data-run-evidence="">
                  <strong>
                    {side.label} · {side.run?.run_id || '실험 공통'}
                  </strong>
                  <p>
                    커밋 <code>{data.git_commit || '미기록'}</code> · 작업 트리{' '}
                    {treeState(data)}
                  </p>
                  <p>
                    코드 {provenance(data, side.run, 'code_version') || '미기록'} · 환경{' '}
                    {provenance(data, side.run, 'environment') || '미기록'}
                  </p>
                </div>
              );
            })}
          </div>
          <Section>파라미터 차이</Section>
          {(a.run || b.run) && (
            <p className="subtle">
              파라미터와 설정은 같은 키에 실행 값이 있으면 해당 값을 사용합니다.
            </p>
          )}
          <Diff left={left.parameters} right={right.parameters} />
          <Section>설정 차이</Section>
          <Diff left={left.configuration} right={right.configuration} />
        </>
      )}
    </>
  );
}
