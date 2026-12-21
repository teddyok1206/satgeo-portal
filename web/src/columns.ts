import {title, type Experiment} from './model.ts';
import {record} from './preferences.ts';

export const columns = ['experiment_id', 'title', 'status', 'runs', 'files'] as const;
export type Column = (typeof columns)[number];
export const headings = {
  experiment_id: '실험 ID',
  title: '연구 주제',
  status: '상태',
  runs: '실행',
  files: '결과물',
};
export const sizes = {experiment_id: 148, title: 200, status: 124, runs: 84, files: 96};
export const optional: Column[] = ['status', 'runs', 'files'];

type Settings = {
  hidden: Column[];
  sizes: typeof sizes;
  fixed: boolean;
  sort?: Column;
  desc: boolean;
};
const compare = new Intl.Collator('ko', {numeric: true, sensitivity: 'base'});

export function width(key: Column, px: unknown) {
  const min = {experiment_id: 104, title: 160, status: 100, runs: 78, files: 90};
  return typeof px === 'number' && Number.isFinite(px)
    ? Math.max(min[key], Math.min(640, Math.round(px)))
    : sizes[key];
}

export function settings(value?: unknown): Settings {
  const raw = record(value) ? value : {};
  const size = {...sizes};
  if (record(raw.sizes)) for (const k of columns) size[k] = width(k, raw.sizes[k]);
  return {
    hidden: optional.filter((k) => Array.isArray(raw.hidden) && raw.hidden.includes(k)),
    sizes: size,
    fixed: raw.fixed === true,
    sort: columns.find((k) => k === raw.sort),
    desc: raw.desc === true,
  };
}
export function totalFiles(e: Experiment) {
  return (
    e.artifact_count ??
    e.runs.reduce(
      (sum, run) => sum + (run.artifact_count ?? run.artifacts.length),
      e.artifacts.length,
    )
  );
}

/** Sort the filtered list before slicing. Equal values retain the catalog order. */
export function ordered(list: Experiment[], {sort, desc}: Settings) {
  if (!sort) return list;
  const order = desc ? -1 : 1;
  return [...list].sort((a, b) => {
    switch (sort) {
      case 'runs':
        return order * (a.runs.length - b.runs.length);
      case 'files':
        return order * (totalFiles(a) - totalFiles(b));
      case 'title':
        return order * compare.compare(title(a), title(b));
      default:
        return order * compare.compare(a[sort], b[sort]);
    }
  });
}

export function experimentQuery(value: unknown) {
  if (typeof value !== 'string' || value.length > 4096) return '';
  const params = new URLSearchParams(value);
  for (const key of params.keys())
    if (!['q', 'status', 'series', 'project', 'p'].includes(key)) return '';
  return params.toString();
}
