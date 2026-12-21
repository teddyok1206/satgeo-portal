import type {Experiment, Run} from '../model.ts';
import {
  clampView,
  initial,
  interactionKey,
  type Events,
  type ViewTab,
} from '../module-api.ts';
import {record} from '../preferences.ts';
import {validTime} from './clock.ts';

/** Replacing an input at the same logical path must not reuse an old camera or selection. */
export function panelRevision(exp: Experiment, run: Run | undefined, tab: ViewTab) {
  const view = run?.view ?? exp.view;
  return JSON.stringify([
    exp.key,
    run?.run_id,
    tab.id,
    view?.sources.map((x) => x.sha256),
    tab.panels.map((p) => [
      p.id,
      p.module,
      p.sync_group,
      p.version ?? view?.versions[p.module],
      p.digest,
      p.inputs,
      p.config?.originMs,
    ]),
  ]);
}
export function serialise(groups: Events) {
  return Array.from(groups, ([key, {time, viewport, selection}]) => [
    key,
    {time, selection, viewport: viewport === initial.viewport ? undefined : viewport},
  ]);
}
export function restoreGroups(tab: ViewTab, value: unknown): Events {
  const states: Events = new Map();
  if (!Array.isArray(value)) return states;
  const keys = new Set(tab.panels.map(interactionKey));
  for (const row of value.slice(0, tab.panels.length)) {
    if (!Array.isArray(row) || !keys.has(row[0]) || !record(row[1])) continue;
    const {time, selection, viewport: v} = row[1];
    const viewport =
      record(v) &&
      typeof v.zoom === 'number' &&
      typeof v.x === 'number' &&
      typeof v.y === 'number'
        ? clampView({x: v.x, y: v.y, zoom: v.zoom})
        : initial.viewport;
    states.set(row[0], {
      ...initial,
      viewport,
      time: validTime(time) ? time : undefined,
      selection: typeof selection === 'string' && selection.length <= 256 ? selection : null,
    });
  }
  return states;
}

export function timeLink(tab: ViewTab, key: string, run: Run | undefined, time: number) {
  const panel = tab.panels.find((p) => interactionKey(p) === key && p.inputs.file);
  if (!panel || !validTime(time)) return;
  return JSON.stringify([
    tab.id,
    panel.id,
    panel.inputs.file,
    run?.run_id ?? null,
    time,
    panel.module,
    panel.config?.originMs ?? null,
    panel.sync_group ?? null,
  ]);
}
export function linkedTime(tab: ViewTab, run: Run | undefined, link: string) {
  try {
    const a: unknown = JSON.parse(link);
    if (!Array.isArray(a) || !validTime(a[4])) return;
    const panel = tab.panels.find((p) => p.id === a[1]);
    if (!panel) return;
    const key = interactionKey(panel);
    if (timeLink(tab, key, run, a[4]) === link)
      return {key, event: {type: 'time' as const, value: a[4]}};
  } catch {
    /* Invalid bookmarks cannot select a frame. */
  }
}
