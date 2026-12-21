import type {GraphNode, Edge} from './model.ts';

/** Deterministic force layout for a bounded neighborhood. Larger graphs retain
 * their grouped spiral layout to keep interaction independent of pair count.
 */
export function layout(nodes: GraphNode[], edges: Edge[], focus?: string, relax = true) {
  const count = nodes.length;
  const order = focus
    ? [...nodes].sort((a, b) => Number(b.id === focus) - Number(a.id === focus))
    : nodes;
  const points = order.map((node, i) => {
    const r = 38 * Math.sqrt(i);
    return {
      node,
      x: r * Math.cos(2.4 * i),
      y: r * Math.sin(2.4 * i),
      vx: 0,
      vy: 0,
      degree: 0,
      origin: undefined as Position | undefined,
    };
  });
  const index = new Map(points.map((p) => [p.node.id, p]));
  const lines = edges.flatMap((edge) => {
    const a = index.get(edge.source),
      b = index.get(edge.target);
    if (!a || !b || a === b) return [];
    a.degree++;
    b.degree++;
    return [{a, b, edge}];
  });
  if (relax && count < 450) {
    for (let round = 0; round < 96; round++) {
      const cool = 1 - round / 102;
      for (let i = 0; i < count; i++) {
        const a = points[i];
        for (let j = i + 1; j < count; j++) {
          const b = points[j],
            dx = a.x - b.x,
            dy = a.y - b.y;
          const d2 = Math.max(1, dx * dx + dy * dy);
          const push = 170 / (d2 * Math.sqrt(d2)) + Math.max(0, 42 - Math.sqrt(d2)) * 0.007;
          a.vx += dx * push;
          a.vy += dy * push;
          b.vx -= dx * push;
          b.vy -= dy * push;
        }
      }
      for (const {a, b} of lines) {
        const dx = a.x - b.x,
          dy = a.y - b.y;
        const spring = (1 - 80 / Math.max(1, Math.hypot(dx, dy))) * 0.064;
        const forceA = spring / Math.sqrt(a.degree),
          forceB = spring / Math.sqrt(b.degree);
        a.vx -= dx * forceA;
        a.vy -= dy * forceA;
        b.vx += dx * forceB;
        b.vy += dy * forceB;
      }
      for (const p of points) {
        if (p.node.id === focus) {
          p.x = p.y = 0;
          continue;
        }
        p.vx = 0.67 * (p.vx - p.x * 0.008);
        p.vy = 0.67 * (p.vy - p.y * 0.008);
        p.x += Math.max(-15, Math.min(15, p.vx)) * cool;
        p.y += Math.max(-15, Math.min(15, p.vy)) * cool;
      }
    }
  }
  const width = points.reduce((max, p) => Math.max(max, Math.abs(p.x)), 0);
  const height = points.reduce((max, p) => Math.max(max, Math.abs(p.y)), 0);
  const scale = Math.min(1.55, 395 / Math.max(1, width), 255 / Math.max(1, height));
  for (const p of points) {
    p.x = 450 + p.x * scale;
    p.y = 300 + p.y * scale;
  }
  return {points, lines};
}

export type Frame = ReturnType<typeof layout>;
export type Position = {x: number; y: number};

/**
 * Keep already displayed nodes pinned on an index refresh. Place new
 * experiments in free space beside their explicitly linked project.
 */
export function stableLayout(
  nodes: GraphNode[],
  edges: Edge[],
  previous?: ReadonlyMap<string, Position>,
): Frame {
  if (!previous?.size || !nodes.some((n) => previous.has(n.id))) return layout(nodes, edges);
  // No need to re-simulate points that are already pinned.
  const frame = layout(nodes, edges, undefined, false);
  const settled: Position[] = [];
  const added = [];
  for (const point of frame.points) {
    const old = previous.get(point.node.id);
    if (old) {
      point.x = old.x;
      point.y = old.y;
      settled.push(point);
    } else added.push(point);
  }
  const parents = new Map(
    edges
      .filter((e) => e.type === 'included_in' && e.target.startsWith('project:'))
      .map((e) => [e.source, e.target]),
  );
  const index = new Map(frame.points.map((p) => [p.node.id, p]));
  // Position new parents first, so their children can use their final anchors.
  added.sort((a, b) => Number(b.node.kind === 'project') - Number(a.node.kind === 'project'));
  for (const point of added) {
    const parent =
      point.node.kind === 'experiment' && index.get(parents.get(point.node.id) || '');
    const origin = parent || point;
    if (parent) point.origin = {x: parent.x, y: parent.y};
    const spacing = nodes.length >= 450 ? 18 : 34;
    for (let i = parent ? 1 : 0; i < 48; i++) {
      const r = spacing * 1.3 * Math.sqrt(i);
      const x = origin.x + r * Math.cos(2.4 * i),
        y = origin.y + r * Math.sin(2.4 * i);
      if (x < 55 || y < 45 || x > 845 || y > 555) continue;
      if (settled.every((p) => (p.x - x) ** 2 + (p.y - y) ** 2 >= spacing ** 2)) {
        point.x = x;
        point.y = y;
        break;
      }
    }
    settled.push(point);
  }
  return frame;
}

/** Reframe a subset as a group. Preserve its relative positions and keep the focus centered. */
export function frameCamera(points: Frame['points'], focus: string) {
  if (!points.length) return {x: 0, y: 0, z: 1};
  const xs = points.map((p) => p.x),
    ys = points.map((p) => p.y);
  const center = points.find((p) => p.node.id === focus) || {
    x: (Math.min(...xs) + Math.max(...xs)) / 2,
    y: (Math.min(...ys) + Math.max(...ys)) / 2,
  };
  const width = Math.max(1, ...xs.map((x) => Math.abs(x - center.x)));
  const height = Math.max(1, ...ys.map((y) => Math.abs(y - center.y)));
  const z = Math.min(2.4, 395 / width, 255 / height);
  return {x: (450 - center.x) * z, y: (300 - center.y) * z, z};
}
