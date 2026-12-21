import {useMemo} from 'react';
import {ZoomControls} from '../../image-viewport.tsx';
import type {ModuleProps} from '../../module-api.ts';
import {readGraph} from '../../science/data.ts';
import {Details, Document, transform, useCamera} from '../../science/shared.tsx';

function Network({data, props}: {data: ReturnType<typeof readGraph>; props: ModuleProps}) {
  const {state, emit} = props;
  const {nodes, edges} = data;
  const camera = useCamera(state.viewport, emit);
  const selected =
    nodes.find((n) => n.id === state.selection) ??
    edges.find((e) => e.id === state.selection);
  const related = useMemo(() => {
    const ids = new Set<string>();
    for (const edge of edges) {
      if (selected && [edge.id, edge.a.id, edge.b.id].includes(selected.id)) {
        ids.add(edge.id);
        ids.add(edge.a.id);
        ids.add(edge.b.id);
      }
    }
    return ids;
  }, [selected, edges]);
  const choose = (id: string) =>
    emit({type: 'selection', value: !id || selected?.id === id ? null : id});
  function opacity(id: string) {
    return !selected || selected.id === id || related.has(id) ? 1 : 0.25;
  }
  return (
    <>
      <div className="row wrap module-controls">
        <ZoomControls {...props} />
        <select
          aria-label="노드 또는 연결"
          value={selected?.id ?? ''}
          onChange={(e) => choose(e.target.value)}
        >
          <option value="">전체 관계</option>
          <optgroup label="노드">
            {nodes.map((n) => (
              <option value={n.id} key={n.id}>
                {n.label}
              </option>
            ))}
          </optgroup>
          <optgroup label="연결">
            {edges.map((e) => (
              <option value={e.id} key={e.id}>
                {e.label}
              </option>
            ))}
          </optgroup>
        </select>
      </div>
      <svg
        className="science-map"
        tabIndex={0}
        viewBox="0 0 640 380"
        aria-label="결과 관계망"
        {...camera}
      >
        <g transform={transform(state.viewport, 640, 380)}>
          {edges.map(({id, label, a, b}) => (
            <line
              data-feature={id}
              key={id}
              x1={a.x}
              x2={b.x}
              y1={a.y}
              y2={b.y}
              stroke={
                id === selected?.id
                  ? 'var(--bright)'
                  : related.has(id)
                    ? 'var(--network-edge)'
                    : 'var(--dim)'
              }
              strokeWidth={id === selected?.id ? 6 : 3}
              vectorEffect="non-scaling-stroke"
              opacity={opacity(id)}
              onClick={() => choose(id)}
            >
              <title>{label}</title>
            </line>
          ))}
          {nodes.map(({id, label, x, y, color}) => (
            <g
              data-feature={id}
              key={id}
              transform={'translate(' + x + ' ' + y + ')'}
              opacity={opacity(id)}
              onClick={() => choose(id)}
            >
              <circle
                r={8}
                fill={color}
                stroke={id === selected?.id ? 'white' : 'var(--canvas)'}
                strokeWidth={2}
              >
                <title>{label}</title>
              </circle>
              {(props.config.labels || selected?.id === id) && (
                <text
                  y={-13}
                  fontSize="13"
                  textAnchor={x > 500 ? 'end' : x < 140 ? 'start' : 'middle'}
                  fill="var(--bright)"
                >
                  {label}
                </text>
              )}
            </g>
          ))}
        </g>
      </svg>
      <Details item={selected} />
      {selected && 'a' in selected && (
        <div className="row wrap">
          <button onClick={() => choose(selected.a.id)}>{selected.a.label}</button>↔
          <button onClick={() => choose(selected.b.id)}>{selected.b.label}</button>
        </div>
      )}
      <small>
        노드 {nodes.length}개 · 연결 {edges.length}개
      </small>
    </>
  );
}

export default function NetworkGraph(props: ModuleProps) {
  return (
    <Document file={props.inputs.file} parse={readGraph}>
      {(data) => <Network {...{data, props}} />}
    </Document>
  );
}
