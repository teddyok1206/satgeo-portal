import {record} from '../preferences.ts';

type Layer = {key: string; opacity: number};
/** Apply only a complete permutation for this scene, with valid opacity values. */
export function loadLayers<T extends Layer>(initial: T[], saved: unknown): T[] {
  if (!Array.isArray(saved) || saved.length !== initial.length) return initial;
  const available = new Map(initial.map((l) => [l.key, l]));
  const next: T[] = [];
  for (const s of saved) {
    if (
      !record(s) ||
      typeof s.key !== 'string' ||
      typeof s.opacity !== 'number' ||
      !Number.isInteger(s.opacity) ||
      s.opacity < 0 ||
      s.opacity > 100
    )
      return initial;
    const layer = available.get(s.key);
    if (!layer) return initial;
    available.delete(s.key);
    next.push({...layer, opacity: s.opacity});
  }
  return next;
}
export function saveLayers(layers: Layer[]) {
  return layers.map(({key, opacity}) => ({key, opacity}));
}
