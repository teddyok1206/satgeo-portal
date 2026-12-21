import {useState, useEffect} from 'react';
import {measurements, type ModuleProps} from '../../module-api.ts';
/** Horizontal bars share one unit and condition. No cross-study ranking is inferred. */
export default function InteractivePlot(props: ModuleProps) {
  const {entries, source} = measurements(props);
  const [group, setGroup] = useState('');
  const groups = new Map<string, typeof entries>();
  for (const entry of entries) {
    const [key, m] = entry;
    const valid =
      m.unit &&
      m.condition &&
      !m.unit.includes('[비공개]') &&
      !m.condition.includes('[비공개]');
    const id = JSON.stringify(valid ? [m.unit, m.condition] : [key]);
    if (!groups.has(id)) groups.set(id, []);
    groups.get(id)!.push(entry);
  }
  const key = props.state.selection;
  const linkedGroup = [...groups].find(([, items]) => items.some(([k]) => k === key))?.[0];
  useEffect(() => {
    if (linkedGroup) setGroup(linkedGroup);
  }, [key, linkedGroup]);
  if (!entries.length) return <p className="empty">{source} · 표시할 지표가 없습니다.</p>;
  const selected = groups.has(group) ? group : [...groups.keys()][0];
  const rows = groups.get(selected)!;
  const min = rows.reduce((a, [, m]) => Math.min(a, m.value), 0);
  const max = rows.reduce((a, [, m]) => Math.max(a, m.value), 0);
  const span = max - min || 1;
  const active =
    rows.find(([k]) => props.state.hover === k) ||
    rows.find(([k]) => props.state.selection === k);
  return (
    <>
      <div className="row wrap module-controls">
        <small>{source}</small>
        {groups.size > 1 && (
          <select
            aria-label="단위와 평가 조건"
            value={selected}
            onChange={(e) => setGroup(e.target.value)}
          >
            {[...groups].map(([id, items]) => (
              <option value={id} key={id}>
                {items[0][0]}
                {items.length > 1 ? ' 외 ' + (items.length - 1) + '개' : ''} ·{' '}
                {items[0][1].unit || '단위 미기록'}
              </option>
            ))}
          </select>
        )}
      </div>
      <div
        className="bar-plot"
        role="group"
        aria-label="지표 그래프"
        style={{maxHeight: props.expanded ? '55vh' : Number(props.config.height || 280)}}
      >
        {rows.map(([name, m]) => {
          const hover = (value: string | null) => props.emit({type: 'hover', value});
          const pressed = props.state.selection === name;
          return (
            <button
              key={name}
              className="plot-row"
              data-metric={name}
              aria-pressed={pressed}
              onPointerEnter={() => hover(name)}
              onPointerLeave={() => hover(null)}
              onFocus={() => hover(name)}
              onBlur={() => hover(null)}
              onClick={() => props.emit({type: 'selection', value: pressed ? null : name})}
            >
              <code>{name}</code>
              <svg viewBox="0 0 100 12" preserveAspectRatio="none" aria-hidden="true">
                <line
                  x1={(-min / span) * 100}
                  x2={(-min / span) * 100}
                  y1="0"
                  y2="12"
                  stroke="currentColor"
                  vectorEffect="non-scaling-stroke"
                />
                <rect
                  x={((Math.min(0, m.value) - min) / span) * 100}
                  y="2"
                  width={(Math.abs(m.value) / span) * 100}
                  height="8"
                  rx=".6"
                />
              </svg>
              <span>
                {m.value} {m.unit}
              </span>
            </button>
          );
        })}
      </div>
      <div className="plot-info" data-plot-info="" aria-live="polite">
        {active ? (
          <>
            <strong>{active[0]}</strong> · {active[1].value} {active[1].unit}
            <small>{active[1].condition || '평가 조건 미기록'}</small>
          </>
        ) : (
          <small>지표에 마우스를 올려 조건을 확인하세요. 클릭하면 선택이 유지됩니다.</small>
        )}
      </div>
    </>
  );
}
