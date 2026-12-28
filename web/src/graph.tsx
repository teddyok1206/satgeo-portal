import {useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject} from 'react';
import {ArrowUpRight, Focus, HardDrive, Minus, Plus, Scan, Search} from 'lucide-react';
import {
  change,
  display,
  includesAll,
  isResolvedNode,
  kinds,
  link,
  target,
  projectNodes,
  relationLabels,
  type GraphNode,
} from './model.ts';
import {Empty, Glyph, Head, Relations, Section, Select, Viewer, usePortal} from './ui.tsx';
import {frameCamera, stableLayout, type Frame, type Position} from './layout.ts';
import {useMotion} from './motion/provider.tsx';
import {easeOut} from './motion/transitions.ts';
import {recall, remember, record} from './preferences.ts';
import {useSave} from './use-save.ts';
import {traceProvenance} from './provenance.ts';

const palette: Record<string, string> = {
  project: '#b4a2fe',
  plan: '#69dcff',
  decision: '#c6a5e8',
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
function label(node: GraphNode) {
  const text =
    node.kind === 'experiment' && node.experiment_key
      ? node.experiment_key.split('/').at(-1)!
      : node.label;
  return text.length > 22 ? text.slice(0, 21) + '…' : text;
}
type Camera = ReturnType<typeof frameCamera> & {fly?: boolean};
const transform = (view: Camera) =>
  `translate(${450 + view.x} ${300 + view.y}) scale(${view.z}) translate(-450 -300)`;
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;

/** Each motion is finite. Panning, wheel zoom, and tab changes cancel it. */
function tween(duration: number, paint: (progress: number) => void) {
  const start = performance.now();
  let request = 0;
  function step(now: number) {
    const t = (now - start) / duration;
    paint(easeOut(t));
    if (t < 1) request = requestAnimationFrame(step);
  }
  step(start);
  return () => cancelAnimationFrame(request);
}

function useCamera(canvas: RefObject<SVGSVGElement | null>, view: Camera, duration: number) {
  const rendered = useRef(view);
  useLayoutEffect(() => {
    const camera = canvas.current?.querySelector<SVGGElement>('[data-graph-camera]');
    if (!camera) return;
    const from = rendered.current;
    const paint = (next: Camera) => {
      rendered.current = next;
      camera.setAttribute('transform', transform(next));
      camera.style.setProperty('--inverse', String(1 / next.z));
    };
    if (
      !view.fly ||
      !duration ||
      (from.x === view.x && from.y === view.y && from.z === view.z)
    ) {
      paint(view);
      return;
    }
    // Only change the SVG camera and inverse glyph scale, never React state per frame.
    return tween(duration, (t) =>
      paint({
        x: lerp(from.x, view.x, t),
        y: lerp(from.y, view.y, t),
        z: lerp(from.z, view.z, t),
      }),
    );
  }, [canvas, view, duration]);
  return rendered;
}

/** Move only arriving experiments and their incident line ends on a fresh index. */
function useNewNodes(
  canvas: RefObject<SVGSVGElement | null>,
  frame: Frame,
  snapshot: GraphNode[],
  duration: number,
) {
  const prior = useRef(snapshot);
  useLayoutEffect(() => {
    const root = canvas.current;
    const previous = prior.current;
    prior.current = snapshot;
    if (!root || previous === snapshot || !duration || !frame.points.some((p) => p.origin))
      return;
    const known = new Set(previous.map((n) => n.id));
    const nodes = root.querySelectorAll<SVGGElement>('.node');
    const lines = root.querySelectorAll<SVGLineElement>('line');
    const moves = frame.points.flatMap((p, i) =>
      p.origin && !known.has(p.node.id) ? [{p, start: p.origin, element: nodes[i]}] : [],
    );
    const incident = frame.lines.flatMap(({a, b}, i) =>
      [a, b].flatMap((p, j) =>
        p.origin && !known.has(p.node.id)
          ? [{p, start: p.origin, element: lines[i], end: j + 1}]
          : [],
      ),
    );
    function paint(t: number) {
      for (const {p, start, element} of moves)
        element.setAttribute(
          'transform',
          `translate(${lerp(start.x, p.x, t)} ${lerp(start.y, p.y, t)})`,
        );
      for (const {p, start, element, end} of incident) {
        element.setAttribute('x' + end, String(lerp(start.x, p.x, t)));
        element.setAttribute('y' + end, String(lerp(start.y, p.y, t)));
      }
    }
    if (!moves.length) return;
    const stop = tween(duration, paint);
    return () => {
      stop();
      paint(1);
    };
  }, [canvas, frame, snapshot, duration]);
}

function useTraceStep(key: string, last: number, delay: number) {
  const [step, setStep] = useState(last);
  const shown = useRef('');
  useLayoutEffect(() => {
    if (!delay || !last || shown.current === key) {
      shown.current = key;
      setStep(last);
      return;
    }
    setStep(0);
    const timers = Array.from({length: last}, (_, i) =>
      window.setTimeout(
        () => {
          if (i + 1 === last) shown.current = key;
          setStep(i + 1);
        },
        delay * (i + 1),
      ),
    );
    return () => timers.forEach((timer) => clearTimeout(timer));
  }, [key, last, delay]);
  return step;
}

export function Graph() {
  const {catalog, route, updateQuery} = usePortal();
  const firstClick = useRef('');
  const {nodes, edges} = catalog.graph;
  const [search, setSearch] = useState('');
  const filter = route.query.get('kind') || '';
  const project = route.query.get('project') || '';
  const motion = useMotion();
  const [onScreen, setOnScreen] = useState(true);
  const [instant, setInstant] = useState(false);
  const [replay, setReplay] = useState(0);
  const [hover, setHover] = useState('');
  const [legend, setLegend] = useState('');
  const [labelScale, setLabelScale] = useState(1);
  const drag = useRef<{x: number; y: number; px: number; py: number; moved: boolean} | null>(
    null,
  );
  const canvas = useRef<SVGSVGElement>(null);
  const id = route.query.get('node');
  const selected = nodes.find((n) => n.id === id && isResolvedNode(n, catalog));
  const local = !!selected && route.query.get('local') === '1';
  const focus = local ? selected!.id : '';
  const trace = useMemo(() => traceProvenance(catalog, selected), [catalog, selected]);
  const delay = onScreen && !instant ? motion.duration('fast') : 0;
  const step = useTraceStep(JSON.stringify([id, replay]), trace?.last ?? 0, delay);
  const traced = (key: string) => (trace?.nodeSteps.get(key) ?? Infinity) <= step;
  const active = (trace ? undefined : hover) || selected?.id;
  const scoped = useMemo(
    () => projectNodes(catalog.graph, project),
    [catalog.graph, project],
  );
  const matches = useMemo(
    () =>
      search
        ? scoped.filter(
            (n) =>
              (!filter || filter === n.kind) &&
              includesAll(search, n.id, n.label, n.kind, n.path),
          )
        : [],
    [scoped, filter, search],
  );
  const matchIds = useMemo(() => new Set(matches.map((n) => n.id)), [matches]);
  const neighbors = useMemo(() => {
    const graph = new Map<string, Set<string>>();
    for (const node of nodes) graph.set(node.id, new Set());
    for (const edge of edges) {
      graph.get(edge.source)?.add(edge.target);
      graph.get(edge.target)?.add(edge.source);
    }
    return graph;
  }, [nodes, edges]);
  const subset = useMemo(
    () =>
      scoped.filter(
        (n) =>
          (!focus || focus === n.id || neighbors.get(focus)?.has(n.id)) &&
          (!filter || filter === n.kind || focus === n.id),
      ),
    [scoped, focus, neighbors, filter],
  );
  const bounded = useMemo(() => {
    if (nodes.length <= 600) return nodes;
    if (!selected) return subset.slice(0, 600);
    const priority = (n: GraphNode) =>
      n === selected
        ? 3
        : trace?.nodeSteps.has(n.id)
          ? 2
          : neighbors.get(selected.id)?.has(n.id)
            ? 1
            : 0;
    return [...subset].sort((a, b) => priority(b) - priority(a)).slice(0, 600);
  }, [nodes, subset, selected, trace, neighbors]);
  const previous = useRef(new Map<string, Position>());
  const atlas = useMemo(
    () => stableLayout(bounded, edges, previous.current),
    [bounded, edges],
  );
  useLayoutEffect(() => {
    previous.current = new Map(atlas.points.map((p) => [p.node.id, p]));
  }, [atlas]);
  const frame = useMemo(() => {
    if (!focus && !filter && !project) return atlas;
    const ids = new Set(subset.map((n) => n.id));
    return {
      points: atlas.points.filter((p) => ids.has(p.node.id)),
      lines: atlas.lines.filter(({edge}) => ids.has(edge.source) && ids.has(edge.target)),
    };
  }, [atlas, subset, focus, filter, project]);
  const {points, lines} = frame;
  // A camera change transforms one SVG group. Edge identity and evidence stay fixed.
  const connections = useMemo(
    () =>
      lines.map(({a, b, edge}) => {
        const inTrace = (trace?.edgeSteps.get(edge) ?? Infinity) <= step;
        const highlight = trace ? inTrace : active === a.node.id || active === b.node.id;
        const isPlanning = edge.evidence === 'planning';
        return (
          <line
            key={JSON.stringify([edge.source, edge.target, edge.type])}
            data-traced={inTrace}
            data-evidence={edge.evidence || 'catalog'}
            x1={a.x}
            x2={b.x}
            y1={a.y}
            y2={b.y}
            stroke={highlight ? 'var(--accent)' : 'var(--graph-edge)'}
            strokeDasharray={isPlanning ? '5 4' : undefined}
            opacity={highlight ? 0.95 : active ? 0.2 : isPlanning ? 0.7 : 0.85}
            strokeWidth={highlight ? 1.6 : 1}
            vectorEffect="non-scaling-stroke"
          >
            <title>
              {display(relationLabels, edge.type) +
                ' · ' +
                (isPlanning ? '계획 연결(비증거)' : edge.type)}
            </title>
          </line>
        );
      }),
    [lines, trace, step, active],
  );
  const byKind = (kind: string) =>
    change(route, {
      kind: kind || undefined,
      node: local ? id || undefined : undefined,
    });
  const hiddenSteps =
    trace && trace.stages.some(({node}) => !points.some((p) => p.node.id === node.id));
  const fit = () => frameCamera(points, focus);
  const scope = catalog.workspace || 'session';
  const scene = JSON.stringify([focus, filter, project]);
  const activeScene = useRef(scene);
  const [view, setView] = useState<Camera>(() => {
    const stored = recall(scope, 'graph-camera', scene);
    if (record(stored) && stored.revision === catalog.indexed_at) {
      const {x, y, z} = stored;
      if (
        typeof x === 'number' &&
        typeof y === 'number' &&
        typeof z === 'number' &&
        Number.isFinite(x) &&
        Number.isFinite(y) &&
        z > 0 &&
        z <= 8 &&
        points.some(
          (p) => Math.abs((p.x - 450) * z + x) < 450 && Math.abs((p.y - 300) * z + y) < 300,
        )
      )
        return {x, y, z};
    }
    return fit();
  });
  useSave(scene, view, () =>
    remember(scope, 'graph-camera', scene, {
      x: view.x,
      y: view.y,
      z: view.z,
      revision: catalog.indexed_at,
    }),
  );
  const travel = onScreen ? motion.duration('extended') : 0;
  const rendered = useCamera(canvas, view, travel);
  useNewNodes(canvas, frame, nodes, travel);
  useLayoutEffect(() => {
    if (activeScene.current === scene) return;
    activeScene.current = scene;
    setView({...fit(), fly: true});
    setHover('');
  }, [scene]);
  const labels = new Map<string, number>();
  const areas: number[][] = [];
  const emphasized = (n: GraphNode) =>
    !active || n.id === active || (trace ? traced(n.id) : neighbors.get(active)?.has(n.id));
  const radius = (n: GraphNode) =>
    n.id === active
      ? 10
      : traced(n.id)
        ? 7
        : n.kind === 'project'
          ? 8
          : n.kind === 'experiment'
            ? 5
            : 4;
  const priority = (n: GraphNode) =>
    n.id === active
      ? 10
      : n.kind === legend
        ? 9.5
        : n.kind === 'project'
          ? 9
          : n.kind === 'experiment'
            ? 5
            : 1;
  const candidates = points.filter(
    (p) => emphasized(p.node) && (!search || matchIds.has(p.node.id)),
  );
  candidates.sort((a, b) => priority(b.node) - priority(a.node));
  for (const {node, x, y} of candidates) {
    const half =
      Math.min(162, label(node).replace(/[^\x00-\x7f]/g, 'aa').length * 4.25) * labelScale;
    const left = (x - 450) * view.z + 450 + view.x;
    const top = (y - 300) * view.z + 300 + view.y;
    if (left < 0 || left > 900 || top < 0 || top > 600) continue;
    const below = radius(node) + 15;
    const above = -radius(node) - 8;
    // Prefer the familiar baseline, but avoid placing a label through an adjacent node.
    const choices = [below, above].filter((offset) => {
      const baseline = top + offset * labelScale;
      return (
        baseline >= 12 * labelScale &&
        baseline < 600 - 4 * labelScale &&
        !areas.some(
          ([a, b, size]) =>
            Math.abs(a - left) < half + size + 6 && Math.abs(b - baseline) < 18 * labelScale,
        )
      );
    });
    const offset =
      choices.find(
        (d) =>
          !points.some(
            (p) =>
              p.node.id !== node.id &&
              Math.abs((p.x - x) * view.z) < half + 5 &&
              Math.abs((p.y - y) * view.z - (d - 4) * labelScale) <
                radius(p.node) + 7 * labelScale,
          ),
      ) ??
      (node.id === active || node.kind === 'project' || traced(node.id)
        ? choices[0]
        : undefined);
    if (offset === undefined) continue;
    labels.set(node.id, offset);
    areas.push([left, top + offset * labelScale, half]);
  }
  function zoom(scale: number, px = 450, py = 300) {
    const current = rendered.current;
    setView((previous) => {
      const last = previous.fly ? current : previous;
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
    const visible = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting));
    visible.observe(element);
    element.addEventListener('wheel', wheel, {passive: false});
    return () => {
      observer.disconnect();
      visible.disconnect();
      element.removeEventListener('wheel', wheel);
    };
  }, []);
  function center(node: GraphNode, replace = false) {
    if (focus === node.id) {
      setView({...fit(), fly: true});
      return;
    }
    const next = change(route, {node: node.id, local: '1'});
    // A double-click is one navigation, even when its first click selected the node.
    if (replace && updateQuery) updateQuery(next);
    else location.hash = next;
  }
  const clear = change(route, {node: undefined, local: undefined});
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
          title="프로젝트"
          empty="전체 프로젝트"
          value={project}
          options={catalog.projects.map((p) => [p.id, p.title])}
          select={(value) =>
            (location.hash = change(route, {
              project: value || undefined,
              node: undefined,
              local: undefined,
            }))
          }
        />
        <Select
          title="노드 유형"
          empty="모든 유형"
          value={filter}
          options={[...new Set(nodes.map((n) => n.kind))].map((k) => [k, display(kinds, k)])}
          select={(value) => (location.hash = byKind(value))}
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
          onClick={() => selected && center(selected)}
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
      <div className="graph" data-static={!onScreen || (!!trace && !delay)}>
        <svg
          aria-label="연구 관계망"
          tabIndex={0}
          onKeyDown={(e) => {
            if (
              e.target !== e.currentTarget ||
              e.nativeEvent.isComposing ||
              e.ctrlKey ||
              e.metaKey ||
              e.altKey
            )
              return;
            if (e.key === '0') setView({...fit(), fly: true});
            else if (e.key === '+' || e.key === '=') zoom(1.3);
            else if (e.key === '-') zoom(1 / 1.3);
            else if (['ArrowLeft', 'ArrowRight', 'ArrowDown', 'ArrowUp'].includes(e.key)) {
              const {x, y, z} = rendered.current;
              setView({
                x: x + (e.key === 'ArrowLeft' ? 24 : e.key === 'ArrowRight' ? -24 : 0),
                y: y + (e.key === 'ArrowUp' ? 24 : e.key === 'ArrowDown' ? -24 : 0),
                z,
              });
            } else return;
            e.preventDefault();
          }}
          ref={canvas}
          viewBox="0 0 900 600"
          onPointerDown={(e) => {
            // Freeze the rendered camera before recording a gesture mid-flight.
            if (view.fly) {
              const {x, y, z} = rendered.current;
              setView({x, y, z});
            }
            drag.current = {
              x: rendered.current.x,
              y: rendered.current.y,
              px: e.clientX,
              py: e.clientY,
              moved: false,
            };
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
            setView({
              z: rendered.current.z,
              x: start.x + dx / factor,
              y: start.y + dy / factor,
            });
          }}
          onPointerUp={(e) => {
            if (e.target === e.currentTarget && !drag.current?.moved) location.hash = clear;
          }}
          onPointerCancel={() => (drag.current = null)}
        >
          <g
            data-graph-camera=""
            transform={transform(view)}
            style={{'--inverse': 1 / view.z} as React.CSSProperties}
          >
            {connections}
            {points.map(({node, x, y}) => (
              <g
                key={node.id}
                className="node"
                role="button"
                tabIndex={labels.has(node.id) ? 0 : -1}
                aria-label={node.label}
                data-id={node.id}
                data-match-kind={node.kind === legend || undefined}
                aria-pressed={selected === node}
                transform={`translate(${x} ${y})`}
                data-traced={traced(node.id)}
                onPointerEnter={() => setHover(node.id)}
                onPointerLeave={() => setHover('')}
                onClick={(event) => {
                  if (drag.current?.moved || event.detail > 1) return;
                  firstClick.current = id === node.id ? '' : node.id;
                  select(node);
                }}
                onDoubleClick={() => center(node, firstClick.current === node.id)}
                onKeyDown={(e) => {
                  if (!e.nativeEvent.isComposing && (e.key === 'Enter' || e.key === ' ')) {
                    e.preventDefault();
                    select(node);
                  }
                }}
              >
                <title>{node.label + ' · ' + display(kinds, node.kind)}</title>
                <g className="node-shape">
                  <circle r={Math.max(12, 12 * labelScale)} fill="transparent" />
                  <circle
                    r={radius(node)}
                    fill={color(node.kind)}
                    opacity={
                      emphasized(node) && (!search || matchIds.has(node.id)) ? 1 : 0.23
                    }
                    stroke={
                      selected === node
                        ? '#fff'
                        : traced(node.id)
                          ? 'var(--accent)'
                          : '#20212a'
                    }
                    strokeWidth={selected === node || traced(node.id) ? 2 : 1}
                  />
                  {labels.has(node.id) && (
                    <text
                      transform={`scale(${labelScale})`}
                      y={labels.get(node.id)}
                      textAnchor="middle"
                    >
                      {label(node)}
                    </text>
                  )}
                </g>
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
          <button aria-label="화면 맞춤" onClick={() => setView({...fit(), fly: true})}>
            <Scan />
          </button>
        </div>
        <nav className="legend row" aria-label="그래프 범례">
          <span title="그래프 배율">{Math.round(view.z * 100)}%</span>
          {[...new Set(points.map((p) => p.node.kind))].map((kind) => (
            <a
              key={kind}
              href={byKind(filter === kind ? '' : kind)}
              aria-current={filter === kind ? 'true' : undefined}
              title={filter === kind ? '유형 필터 해제' : display(kinds, kind) + '만 보기'}
              onPointerEnter={() => setLegend(kind)}
              onPointerLeave={() => setLegend('')}
              onFocus={() => setLegend(kind)}
              onBlur={() => setLegend('')}
              onClick={() => setLegend('')}
            >
              <svg aria-hidden="true" width="10" height="10">
                <circle cx="5" cy="5" r="4" fill={color(kind)} />
              </svg>
              {display(kinds, kind)}
            </a>
          ))}
        </nav>
        {trace && (
          <section data-trace="" aria-label="근거 기반 출처 추적">
            <div className="trace-heading row wrap">
              <button
                data-action="trace"
                title="출처 순서대로 다시 강조"
                onClick={() => {
                  setInstant(false);
                  setReplay((n) => n + 1);
                }}
              >
                <Focus />
                Trace Provenance
              </button>
              <button
                data-action="trace-now"
                aria-pressed={!delay}
                disabled={!motion.spatial}
                onClick={() => {
                  setInstant(!instant);
                  setReplay((n) => n + 1);
                }}
              >
                즉시 표시
              </button>
              {hiddenSteps && (
                <a href={link('graph', '', {node: selected?.id})}>전체 경로 보기</a>
              )}
              {!trace.stages.some((s) => s.scope) && (
                <small>입력 데이터 연결 기록 없음</small>
              )}
              <small>강조 순서 · 연결선은 기록된 관계만 표시</small>
            </div>
            <div className="trace-chain">
              {trace.stages.map(({node, scope, planning, step: index}) => (
                <a
                  key={node.id}
                  className="trace-stage"
                  data-active={index <= step}
                  data-planning={planning || undefined}
                  href={link('graph', '', {node: node.id})}
                  title={node.label}
                >
                  <small>
                    {display(kinds, node.kind)}
                    {scope && ' · ' + (scope === 'run' ? '실행' : '실험') + ' 기준'}
                    {planning && ' · 비증거'}
                  </small>
                  <span>{node.label}</span>
                </a>
              ))}
            </div>
          </section>
        )}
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
            <a className="button" href={clear}>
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
