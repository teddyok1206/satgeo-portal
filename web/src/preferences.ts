/** Bounded, per-installation UI preferences. No producer content or control state. */
const prefix = 'satgeo.workspace.v1.';

export function readPreference(scope: string, name: string): unknown {
  try {
    if (!scope) return;
    return JSON.parse(localStorage.getItem(prefix + scope + '.' + name) ?? 'null');
  } catch {
    return;
  }
}
export function savePreference(scope: string, name: string, value: unknown) {
  if (!scope) return false;
  try {
    localStorage.setItem(prefix + scope + '.' + name, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function historyRows(scope: string, name: string) {
  const rows = readPreference(scope, name);
  return Array.isArray(rows)
    ? rows
        .filter(
          (r): r is [string, unknown] =>
            Array.isArray(r) &&
            typeof r[0] === 'string' &&
            r[0].length <= 8192 &&
            r.length === 2,
        )
        .slice(0, 48)
    : [];
}
export function recall(scope: string, name: string, revision: string) {
  if (!scope || !revision) return;
  return historyRows(scope, name).find(([key]) => key === revision)?.[1];
}
export function remember(scope: string, name: string, revision: string, value: unknown) {
  if (!scope || !revision || revision.length > 8192) return;
  const rows = historyRows(scope, name).filter(([key]) => key !== revision);
  rows.unshift([revision, value]);
  if (JSON.stringify(rows[0]).length > 16384) return;
  savePreference(scope, name, rows.slice(0, 48));
}
