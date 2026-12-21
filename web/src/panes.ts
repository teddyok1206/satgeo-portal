import {record} from './preferences.ts';
import type {Catalog, Choice, Route} from './model.ts';

export type Side = 'left' | 'right';
const contexts = [
  'overview',
  'experiments',
  'detail',
  'analysis',
  'projects',
  'compare',
  'graph',
  'services',
  'systems',
  'simulations',
  'settings',
  'storage',
  'outputs',
];
export type Panes = {
  width: Partial<Record<Side, number>>;
  opened: Record<string, Partial<Record<Side, boolean>>>;
};
export const minimum = 200;
export const maximum = 470;
export const defaultSize = {left: 226, right: 278};
export const sizeLimit = (n: number) => Math.max(minimum, Math.min(maximum, Math.round(n)));

/** Respect explicit choices for each workspace. A new selection does not reset the panels. */
export function paneContext({page, id, query}: Route, nativeDefault: boolean) {
  const tab = query.get('tab');
  if (page === 'experiments') {
    if (tab === 'analysis' || (!tab && nativeDefault) || tab?.startsWith('view:'))
      return 'analysis';
    return id ? 'detail' : 'experiments';
  }
  if (page === 'publications') return 'outputs';
  return contexts.includes(page) ? page : 'overview';
}
export function parsePanes(value: unknown): Panes {
  const panes: Panes = {width: {}, opened: {}};
  if (!record(value)) return panes;
  for (const side of ['left', 'right'] as const) {
    const size = record(value.width) && value.width[side];
    if (typeof size === 'number' && Number.isFinite(size))
      panes.width[side] = sizeLimit(size);
    if (!record(value.opened)) continue;
    for (const name of contexts) {
      const pair = value.opened[name];
      if (record(pair) && typeof pair[side] === 'boolean') {
        panes.opened[name] ??= {};
        panes.opened[name][side] = pair[side];
      }
    }
  }
  return panes;
}
export function paneDefaults(context: string, view: Route, width: number, prefs: Panes) {
  const {query, id} = view;
  const selected =
    context === 'graph'
      ? query.has('node')
      : context === 'services'
        ? !!id
        : context === 'storage'
          ? query.has('device')
          : context === 'outputs' && query.has('publication');
  const slim = width < 1360;
  return {
    left: prefs.opened[context]?.left ?? !['analysis', 'compare'].includes(context),
    right:
      prefs.opened[context]?.right ?? (selected || ['overview', 'detail'].includes(context)),
    leftSize: prefs.width.left ?? (slim ? 204 : defaultSize.left),
    rightSize: prefs.width.right ?? (slim ? 248 : defaultSize.right),
  };
}
export function selectedChoices(value: unknown, catalog: Catalog): Choice[] {
  if (!Array.isArray(value)) return [];
  return value.slice(0, 2).flatMap((item) => {
    if (!record(item) || typeof item.key !== 'string') return [];
    const exp = catalog.experiments.find((e) => e.key === item.key);
    if (
      !exp ||
      (item.run === undefined
        ? exp.runs.length > 0
        : !exp.runs.some((r) => r.run_id === item.run))
    )
      return [];
    return [{key: exp.key, run: typeof item.run === 'string' ? item.run : undefined}];
  });
}

/** Manual tab activation. Movement must not mount another expensive analysis panel. */
export function nextIndex(key: string, current: number, count: number) {
  if (current < 0 || count < 1) return;
  if (key === 'Home') return 0;
  if (key === 'End') return count - 1;
  if (key === 'ArrowRight') return (current + 1) % count;
  if (key === 'ArrowLeft') return (current + count - 1) % count;
}
