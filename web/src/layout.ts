import type {GraphNode, Edge} from './model.ts';

/** Deterministic force layout for a bounded neighborhood. Larger graphs retain
 * their grouped spiral layout to keep interaction independent of pair count.
 */
export function layout(nodes: GraphNode[], edges: Edge[], focus?: string) {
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
  if (count < 450) {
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
