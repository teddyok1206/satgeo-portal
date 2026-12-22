import {useState} from 'react';
import type {ModuleProps} from '../../module-api.ts';
import {extent, histogram, readPlot} from '../../science/data.ts';
import {Document} from '../../science/shared.tsx';

type Plot = ReturnType<typeof readPlot>;
type Series = Plot['series'][number];
type Sample = Series['samples'][number];
const labels = {line: '선', scatter: '산점도', histogram: '히스토그램'};
function scale([a, b]: [number, number], start: number, end: number) {
  return (value: number) =>
    a === b ? (start + end) / 2 : start + ((value - a) / (b - a)) * (end - start);
}
function pathOf(series: Series, x: (n: number) => number, y: (n: number) => number) {
  return series.samples
    .map(({x: v, y: w}, i, items) =>
      w === null ? '' : (i === 0 || items[i - 1].y === null ? 'M' : 'L') + x(v) + ' ' + y(w),
    )
    .join(' ');
}
function ticks([min, max]: [number, number]) {
  return min === max ? [min] : [min, min + (max - min) / 2, max];
}
function tick(n: number) {
  return String(+n.toPrecision(5));
}
function Chart({data, props}: {data: Plot; props: ModuleProps}) {
  const [mode, setMode] = useState(String(props.config.mode));
  const [hidden, setHidden] = useState<string[]>([]);
  const [detail, setDetail] = useState('');
  const {state, emit} = props;
  const visible = data.series.filter((s) => !hidden.includes(s.id));
  const samples = visible.flatMap((s) => s.samples);
  const values = samples.flatMap((p) => (p.y === null ? [] : [p.y]));
  const hist = mode === 'histogram';
  const utc = data.time && !hist;
  const valueRange = values.length ? extent(values) : ([0, 1] as [number, number]);
  const bars = hist
    ? visible.map((s) =>
        histogram(
          s.samples.flatMap((p) => (p.y === null ? [] : [p.y])),
          valueRange,
          Number(props.config.bins),
        ),
      )
    : [];
  const xDomain = hist
    ? valueRange
    : samples.length
      ? extent(samples.map((p) => p.x))
      : ([0, 1] as [number, number]);
  const yDomain = hist ? extent([0, 1, ...bars.flat().map((b) => b.count)]) : valueRange;
  const x = scale(xDomain, 90, 616),
    y = scale(yDomain, 246, 20);
  const px = 526 / (bars[0]?.length || 1) / Math.max(visible.length, 1);
  function describe(name: string, p: Sample) {
    return (
      name +
      ' · ' +
      (utc ? new Date(p.x).toISOString() : p.x) +
      ' · ' +
      p.y +
      (p.id ? ' · ' + p.id : '')
    );
  }
  function pick(p: Sample) {
    if (p.id) emit({type: 'selection', value: p.id});
    if (utc) emit({type: 'time', value: p.x});
  }
  return (
    <>
      <div className="row wrap module-controls">
        <select
          aria-label="차트 유형"
          value={mode}
          onChange={(e) => {
            setMode(e.target.value);
            setDetail('');
          }}
        >
          {Object.entries(labels).map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
        {data.series.map((s) => (
          <button
            key={s.id}
            style={{color: s.color}}
            aria-pressed={!hidden.includes(s.id)}
            onClick={() => {
              setDetail('');
              setHidden((prev) =>
                prev.includes(s.id) ? prev.filter((id) => id !== s.id) : [...prev, s.id],
              );
            }}
          >
            {hidden.includes(s.id) ? '○' : '●'} {s.label}
          </button>
        ))}
      </div>
      {new Set(visible.map((s) => s.color.toLowerCase())).size < visible.length && (
        <small>같은 색의 계열이 있습니다. 범례에서 한 계열씩 선택해 확인하세요.</small>
      )}
      {!values.length ? (
        <p className="hint">표시할 측정값이 없습니다.</p>
      ) : (
        <>
          <small>{hist ? '빈도' : data.yLabel}</small>
          <svg
            viewBox="0 0 640 285"
            aria-label={labels[mode as keyof typeof labels]}
            className="science-plot"
          >
            {ticks(yDomain).map((v, i) => (
              <g key={i}>
                <line x1={90} x2={616} y1={y(v)} y2={y(v)} stroke="var(--border)" />
                <text x={82} y={y(v) + 4} textAnchor="end">
                  {tick(v)}
                </text>
              </g>
            ))}
            {(utc && xDomain[0] !== xDomain[1] ? xDomain : ticks(xDomain)).map((v, i, t) => (
              <text
                key={i}
                x={x(v)}
                y={268}
                textAnchor={
                  i === 0 && t.length > 1
                    ? 'start'
                    : i === t.length - 1 && i
                      ? 'end'
                      : 'middle'
                }
              >
                {utc ? new Date(v).toISOString() : tick(v)}
              </text>
            ))}
            {utc &&
              state.time !== undefined &&
              state.time >= xDomain[0] &&
              state.time <= xDomain[1] && (
                <line
                  x1={x(state.time)}
                  x2={x(state.time)}
                  y1={20}
                  y2={246}
                  stroke="var(--soft)"
                  strokeDasharray="3 3"
                />
              )}
            {visible.map((s, j) => (
              <g key={s.id} fill={s.color}>
                {mode === 'line' && (
                  <path d={pathOf(s, x, y)} stroke={s.color} strokeWidth={2} fill="none" />
                )}
                {hist
                  ? bars[j].map(({count, low, high}, i) => {
                      const label =
                        s.label +
                        ' · [' +
                        low +
                        ', ' +
                        high +
                        (i === bars[j].length - 1 ? ']' : ')') +
                        ' · ' +
                        count;
                      return (
                        <rect
                          key={i}
                          x={90 + (i * visible.length + j) * px}
                          y={y(count)}
                          width={px * 0.9}
                          height={246 - y(count)}
                          tabIndex={0}
                          onFocus={() => setDetail(label)}
                          onPointerEnter={() => setDetail(label)}
                        >
                          <title>{label}</title>
                        </rect>
                      );
                    })
                  : s.samples.map((p, i) => {
                      if (p.y === null) return null;
                      const active = p.id && state.selection === p.id;
                      const instant = utc && state.time === p.x;
                      const label = describe(s.label, p);
                      return (
                        <circle
                          key={i}
                          cx={x(p.x)}
                          cy={y(p.y)}
                          r={instant ? 6 : active ? 4 : 3}
                          stroke={active ? 'white' : 'none'}
                          tabIndex={0}
                          onClick={() => {
                            pick(p);
                            setDetail(label);
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') pick(p);
                          }}
                          onPointerEnter={() => setDetail(label)}
                          onFocus={() => setDetail(label)}
                        >
                          <title>{label}</title>
                        </circle>
                      );
                    })}
              </g>
            ))}
          </svg>
          <small>{hist ? data.yLabel : data.xLabel}</small>
          <output className="science-readout">
            {detail ||
              values.length + '개 값 · 결측 ' + (samples.length - values.length) + '개'}
          </output>
        </>
      )}
    </>
  );
}
export default function ScientificPlot(props: ModuleProps) {
  return (
    <Document file={props.inputs.file} parse={readPlot}>
      {(data) => <Chart key={String(props.config.mode)} {...{data, props}} />}
    </Document>
  );
}
