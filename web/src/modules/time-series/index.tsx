import {useState} from 'react';
import {Content} from '../../artifacts.tsx';
import type {ModuleProps} from '../../module-api.ts';

function Series({rows, config}: {rows: string[][]; config: ModuleProps['config']}) {
  const x = Number(config.x);
  const [y, setY] = useState(Number(config.y));
  const [cursor, setCursor] = useState(0);
  const header = rows[0] || [];
  const samples = rows.slice(1);
  if (x >= header.length || !samples.length)
    return (
      <p className="hint" data-panel-error="">
        시간 열과 자료 행을 확인하세요.
      </p>
    );
  const numeric = samples.every((row) => row[x]?.trim() && Number.isFinite(Number(row[x])));
  const points = samples.map((row, i) => {
    const t = row[x]?.trim();
    // Mixed numeric and local time axes must not be silently reinterpreted.
    const time = numeric
      ? Number(t)
      : /^\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d))?$/.test(t)
        ? Date.parse(t)
        : NaN;
    return {time, value: row[y]?.trim() ? Number(row[y]) : NaN, i};
  });
  const valid = points.filter((p) => Number.isFinite(p.value));
  const minimum = Math.min(...valid.map((p) => p.value)),
    maximum = Math.max(...valid.map((p) => p.value));
  const start = points[0].time,
    end = points[points.length - 1].time;
  const invalid =
    !Number.isFinite(end - start) ||
    points.some((p, i) => !Number.isFinite(p.time) || (i > 0 && p.time < points[i - 1].time));
  const selected = valid[Math.min(cursor, valid.length - 1)];
  const grid = valid.map(({time, value, i}) => ({
    x: 14 + 612 * (end === start ? 0.5 : (time - start) / (end - start)),
    y: 172 - 150 * (maximum === minimum ? 0.5 : (value - minimum) / (maximum - minimum)),
    i,
  }));
  return (
    <>
      <div className="row wrap module-controls">
        <small>{header[x]}</small>
        <select
          aria-label="수치 열"
          value={y}
          onChange={(e) => {
            setY(+e.target.value);
            setCursor(0);
          }}
        >
          {header.map((label, i) => (
            <option key={i} value={i} disabled={i === x}>
              {label || i + 1}
            </option>
          ))}
        </select>
      </div>
      {invalid ? (
        <p className="hint" data-panel-error="">
          시간 열은 오름차순 숫자 또는 시간대가 있는 ISO 시각이어야 합니다.
        </p>
      ) : !selected || x === y || !Number.isFinite(maximum - minimum) ? (
        <p className="hint" data-panel-error="">
          표시할 수치 열을 선택하세요.
        </p>
      ) : (
        <>
          <svg
            width="100%"
            viewBox="0 0 640 194"
            role="img"
            aria-label={header[y] + ' 시계열'}
            onPointerMove={(e) => {
              const rect = e.currentTarget.getBoundingClientRect();
              const px = ((e.clientX - rect.left) * 640) / rect.width;
              setCursor(
                grid.reduce(
                  (a, p, i) => (Math.abs(px - p.x) < Math.abs(px - grid[a].x) ? i : a),
                  0,
                ),
              );
            }}
          >
            <rect x="14" y="22" width="612" height="150" fill="currentColor" opacity=".045" />
            <path
              d={grid
                .map(
                  ({x, y, i}, n) => (n && grid[n - 1].i + 1 === i ? 'L' : 'M') + x + ' ' + y,
                )
                .join(' ')}
              fill="none"
              stroke="var(--series-mark)"
              strokeWidth="2"
            />
            {grid.map(({x, y, i}) => (
              <circle
                key={i}
                cx={x}
                cy={y}
                r={i === selected.i ? 5 : 2}
                fill={i === selected.i ? '#fff' : 'var(--series-mark)'}
              />
            ))}
            <text x="14" y="15" fontSize="12" fill="currentColor">
              {maximum}
            </text>
            <text x="14" y="190" fontSize="12" fill="currentColor">
              {minimum}
            </text>
          </svg>
          <input
            aria-label="시계열 측정점"
            type="range"
            min={0}
            max={valid.length - 1}
            value={Math.min(cursor, valid.length - 1)}
            onChange={(e) => setCursor(+e.target.value)}
          />
          <output className="plot-info" data-time-value="">
            {samples[selected.i][x]} · {header[y]} {selected.value}
          </output>
          <small>
            {samples[0][x]} – {samples[samples.length - 1][x]} · {valid.length}/
            {samples.length}개 값
          </small>
        </>
      )}
    </>
  );
}

export default function TimeSeries({inputs, config}: ModuleProps) {
  const {file} = inputs;
  if (file.type !== 'artifact' || file.artifact.preview !== 'csv')
    throw Error('Expected CSV');
  return (
    <Content
      key={file.artifact.id}
      file={file.artifact}
      renderRows={(rows) => <Series rows={rows} config={config} />}
    />
  );
}
