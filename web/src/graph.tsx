import {useEffect, useMemo, useRef, useState} from 'react';
import {ArrowUpRight, Focus, HardDrive, Minus, Plus, Scan, Search} from 'lucide-react';
import {
  change,
  display,
  includesAll,
  isResolvedNode,
  kinds,
  link,
  target,
  type GraphNode,
} from './model.ts';
import {Empty, Glyph, Head, Relations, Section, Select, Viewer, usePortal} from './ui.tsx';
import {layout} from './layout.ts';

const palette: Record<string, string> = {
  project: '#b4a2fe',
  experiment: '#82b7ee',
  run: '#ecad78',
  figure: '#dd8ea8',
  table: '#dd8ea8',
  system: '#68cabb',
  code: '#a8c88b',
  dataset: '#f0ce74',
  report: '#d5ad8e',
  funded_project: '#f0ce74',
};
const color = (kind: string) => (Object.hasOwn(palette, kind) ? palette[kind] : '#a7a9b6');
const home = {x: 0, y: 0, z: 1};
function label(node: GraphNode) {
  const text =
    node.kind === 'experiment' && node.experiment_key
      ? node.experiment_key.split('/').at(-1)!
      : node.label;
  return text.length > 22 ? text.slice(0, 21) + '…' : text;
}
export function Graph() {
  const {catalog, route} = usePortal();
  const {nodes, edges} = catalog.graph;
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('');
  const [hover, setHover] = useState('');
  const [view, setView] = useState(home);
  const [labelScale, setLabelScale] = useState(1);
  const drag = useRef<{x: number; y: number; px: number; py: number; moved: boolean} | null>(
    null,
  );
  const canvas = useRef<SVGSVGElement>(null);
  const id = route.query.get('node');
  const selected = nodes.find((n) => n.id === id && isResolvedNode(n, catalog));
  const local = !!selected && route.query.get('local') === '1';
  const focus = local ? selected!.id : '';
  const active = hover || selected?.id;
  const matches = nodes.filter(
    (n) =>
      (!filter || filter === n.kind) && includesAll(search, n.id, n.label, n.kind, n.path),
  );
  const matchIds = new Set(matches.map((n) => n.id));
  const neighbors = useMemo(() => {
    const graph = new Map<string, Set<string>>();
    for (const node of nodes) graph.set(node.id, new Set());
    for (const edge of edges) {
      graph.get(edge.source)?.add(edge.target);
      graph.get(edge.target)?.add(edge.source);
    }
    return graph;
  }, [nodes, edges]);
  const {points, lines} = useMemo(() => {
    const list = nodes.filter(
      (n) =>
        (!focus || focus === n.id || neighbors.get(focus)?.has(n.id)) &&
        (!filter || n.kind === filter || focus === n.id),
    );
    const key = focus || id;
    if (list.length > 600) {
      const shown = key
        ? [
            ...list.filter((n) => n.id === key || neighbors.get(key)?.has(n.id)),
            ...list.filter((n) => n.id !== key && !neighbors.get(key)?.has(n.id)),
          ]
        : list;
      if (key) shown.sort((a, b) => Number(b.id === key) - Number(a.id === key));
      return layout(shown.slice(0, 600), edges, focus);
    }
    return layout(list, edges, focus);
  }, [nodes, edges, neighbors, filter, focus, id]);
  const labels = new Set<string>();
  const areas: number[][] = [];
  const emphasized = (n: GraphNode) =>
    !active || n.id === active || neighbors.get(active)?.has(n.id);
  const radius = (n: GraphNode) =>
    n.id === active ? 10 : n.kind === 'project' ? 8 : n.kind === 'experiment' ? 5 : 4;
  const priority = (n: GraphNode) =>
    n.id === active ? 10 : n.kind === 'project' ? 9 : n.kind === 'experiment' ? 5 : 1;
  const candidates = points.filter(
    (p) => emphasized(p.node) && (!search || matchIds.has(p.node.id)),
  );
  candidates.sort((a, b) => priority(b.node) - priority(a.node));
  for (const {node, x, y} of candidates) {
    const half =
      Math.min(130, label(node).replace(/[^\x00-\x7f]/g, 'aa').length * 4.3) * labelScale;
    const left = (x - 450) * view.z + 450 + view.x;
    const top = (y - 300) * view.z + 300 + view.y;
    if (left < 0 || left > 900 || top < 0 || top > 600) continue;
    if (
      areas.some(
        ([a, b, size]) =>
          Math.abs(a - left) < half + size + 8 && Math.abs(b - top) < 23 * labelScale,
      )
    )
      continue;
    labels.add(node.id);
    areas.push([left, top, half]);
  }
  function zoom(scale: number, px = 450, py = 300) {
    setView((last) => {
      const z = Math.max(0.35, Math.min(8, last.z * scale));
      const ratio = z / last.z;
      return {
        x: (last.x - px + 450) * ratio + px - 450,
        y: (last.y - py + 300) * ratio + py - 300,
        z,
      };
    });
  }
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const pt = new DOMPoint(e.clientX, e.clientY).matrixTransform(
        element.getScreenCTM()!.inverse(),
      );
      zoom(Math.exp(-e.deltaY * 0.002), pt.x, pt.y);
    };
    const observer = new ResizeObserver(() => {
      const scale = element.getScreenCTM()?.a;
      if (scale) setLabelScale(Math.min(2.5, Math.max(0.9, 1 / scale)));
    });
    observer.observe(element);
    element.addEventListener('wheel', wheel, {passive: false});
    return () => {
      observer.disconnect();
      element.removeEventListener('wheel', wheel);
    };
  }, []);
  useEffect(() => {
    setView(home);
    setHover('');
  }, [focus, filter]);
  function select(node: GraphNode) {
    location.hash = change(route, {node: node.id});
  }
  const detail = selected ? target(selected, catalog) : '';
  const storage = link('storage', '', {project: selected?.project_id});
  return (
    <>
      <Head
        actions={
          <a className="button" href={storage}>
            <HardDrive />
            저장공간
          </a>
        }
      >
        연구 그래프
      </Head>
      <div className="filters row wrap">
        <label className="filter row">
          <Search />
          <input
            type="search"
            placeholder="노드 검색"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing && matches[0]) {
                select(matches[0]);
                setSearch('');
              }
            }}
          />
        </label>
        <Select
          title="노드 유형"
          empty="모든 유형"
          value={filter}
          options={[...new Set(nodes.map((n) => n.kind))].map((k) => [k, display(kinds, k)])}
          select={setFilter}
        />
        <a
          className="button"
          aria-current={!local ? 'page' : undefined}
          href={change(route, {local: undefined})}
        >
          전체 그래프
        </a>
        <button
          title={!selected ? '노드를 먼저 선택하세요' : '한 단계 이웃 보기'}
          disabled={!selected}
          aria-pressed={local}
          onClick={() => (location.hash = change(route, {local: '1'}))}
        >
          <Focus />
          로컬 그래프
        </button>
      </div>
      {!local && nodes.length > 600 && (
        <small>
          한 번에 최대 600개 표시 · 전체 검색 후 노드를 선택하면 주변 관계를 표시합니다.
        </small>
      )}
      {search && (
        <div className="matches">
          {matches.length ? (
            matches.slice(0, 8).map((n) => (
              <button
                key={n.id}
                onClick={() => {
                  select(n);
                  setSearch('');
                }}
              >
                <Glyph kind={n.kind} />
                {n.label}
              </button>
            ))
          ) : (
            <Empty>검색 결과가 없습니다.</Empty>
          )}
        </div>
      )}
      <div className="graph">
        <svg
          aria-label="연구 관계망"
          ref={canvas}
          viewBox="0 0 900 600"
          onPointerDown={(e) => {
            drag.current = {x: view.x, y: view.y, px: e.clientX, py: e.clientY, moved: false};
          }}
          onPointerMove={(e) => {
            const start = drag.current;
            if (!start || !e.buttons) return;
            const dx = e.clientX - start.px,
              dy = e.clientY - start.py;
            if (!start.moved && Math.abs(dx) + Math.abs(dy) < 4) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            start.moved = true;
            const factor = e.currentTarget.getScreenCTM()!.a;
            setView({...view, x: start.x + dx / factor, y: start.y + dy / factor});
          }}
          onPointerUp={(e) => {
            if (e.target === e.currentTarget && !drag.current?.moved)
              location.hash = '#/graph';
          }}
          onPointerCancel={() => (drag.current = null)}
        >
          <g
            transform={`translate(${450 + view.x} ${300 + view.y}) scale(${view.z}) translate(-450 -300)`}
          >
            {lines.map(({a, b, edge}, i) => {
              const highlight = active === a.node.id || active === b.node.id;
              return (
                <line
                  key={i}
                  x1={a.x}
                  x2={b.x}
                  y1={a.y}
                  y2={b.y}
                  stroke={highlight ? '#b9abf4' : '#77778c'}
                  opacity={highlight ? 0.9 : active ? 0.12 : 0.45}
                  strokeWidth={highlight ? 1.6 : 1}
                  vectorEffect="non-scaling-stroke"
                >
                  <title>{edge.type}</title>
                </line>
              );
            })}
            {points.map(({node, x, y}) => (
              <g
                key={node.id}
                className="node"
                role="button"
                tabIndex={labels.has(node.id) ? 0 : -1}
                aria-label={node.label}
                data-id={node.id}
                aria-pressed={selected === node}
                transform={`translate(${x} ${y}) scale(${1 / view.z})`}
                onPointerEnter={() => setHover(node.id)}
                onPointerLeave={() => setHover('')}
                onClick={() => {
                  if (!drag.current?.moved) select(node);
                }}
                onDoubleClick={() =>
                  (location.hash = change(route, {node: node.id, local: '1'}))
                }
                onKeyDown={(e) => {
                  if (e.key === 'Enter') select(node);
                }}
              >
                <title>{node.label + ' · ' + display(kinds, node.kind)}</title>
                <circle r="12" fill="transparent" />
                <circle
                  r={radius(node)}
                  fill={color(node.kind)}
                  opacity={emphasized(node) && (!search || matchIds.has(node.id)) ? 1 : 0.23}
                  stroke={selected === node ? '#fff' : '#20212a'}
                  strokeWidth={selected === node ? 2 : 1}
                />
                {labels.has(node.id) && (
                  <text
                    transform={`scale(${labelScale})`}
                    y={radius(node) + 15}
                    textAnchor="middle"
                  >
                    {label(node)}
                  </text>
                )}
              </g>
            ))}
          </g>
        </svg>
        <div className="graph-controls">
          <button aria-label="확대" onClick={() => zoom(1.3)}>
            <Plus />
          </button>
          <button aria-label="축소" onClick={() => zoom(1 / 1.3)}>
            <Minus />
          </button>
          <button aria-label="화면 맞춤" onClick={() => setView(home)}>
            <Scan />
          </button>
        </div>
        <div className="legend row wrap">
          {[...new Set(points.map((p) => p.node.kind))].map((kind) => (
            <span key={kind}>
              <svg width="10" height="10">
                <circle cx="5" cy="5" r="4" fill={color(kind)} />
              </svg>
              {display(kinds, kind)}
            </span>
          ))}
        </div>
      </div>
      {selected ? (
        <>
          <div className="row wrap node-heading">
            <h2>{selected.label}</h2>
            <small>{display(kinds, selected.kind)}</small>
            {selected.verification && (
              <span>
                {selected.verification === 'verified' ? '내용 지문 확인' : '내용 미검증'}
              </span>
            )}
            {selected.kind === 'system' && <Viewer url={selected.viewer} />}
            {!detail.startsWith('#/graph') && (
              <a className="button" href={detail}>
                상세 열기
                <ArrowUpRight />
              </a>
            )}
            <a className="button" href="#/graph">
              선택 해제
            </a>
          </div>
          {selected.path && <code className="filepath">{selected.path}</code>}
          <Section>연결과 백링크</Section>
          <Relations id={selected.id} />
        </>
      ) : id ? (
        <p role="status" data-unresolved-node="">
          미확인 링크 · 이전 순번 또는 사라진 출처입니다. 원장의 인용과 원본을 확인하세요.
        </p>
      ) : (
        <p className="subtle">
          드래그로 이동하고 휠로 확대합니다. 노드를 선택하면 관련 항목이 강조되고 두 번
          클릭하면 이웃만 남습니다.
        </p>
      )}
    </>
  );
}
