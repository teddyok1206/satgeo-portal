export type PlanningCriterion = {
  metric: string;
  unit?: string | null;
  condition?: string | null;
  direction?: 'min' | 'max' | null;
  target?: number | string | null;
};
export type PlanningSnapshot = {
  plan_id: string;
  plan_sha256: string;
  fingerprint_version: number;
  captured_at?: string;
  criteria?: PlanningCriterion[];
};
export type PlanningSummary = {
  items: {id: string; type: string; title: string; status: string; dataset_id?: string}[];
  decisions: {
    id: string;
    title: string;
    status: string;
    decided_at?: string;
    items: string[];
    supersedes: string[];
  }[];
  plans: {
    id: string;
    title: string;
    status: string;
    series_id?: string;
    system_id?: string;
    decisions: string[];
    plan_sha256: string;
    fingerprint_version: number;
  }[];
};
export type Project = {
  frame?: boolean;
  planning?: boolean;
  planning_summary?: PlanningSummary;
  direct?: boolean;
  status?: string;
  project_type?: string;
  id: string;
  title: string;
  path: string;
  description: string;
  viewer?: string;
  series?: {id: string; title: string}[];
};
export type Metric = {
  value: number;
  unit?: string;
  condition?: string;
  direction?: 'min' | 'max';
};
export type Artifact = {
  former_id?: string;
  id: string;
  title: string;
  path: string;
  kind: string;
  size: number;
  preview: 'image' | 'csv' | 'text' | 'metadata';
  modified: string;
};
export type Result = {
  working_tree_dirty?: boolean;
  datasets?: string[];
  artifact_count?: number;
  view?: import('./module-api.ts').ResolvedView;
  status: string;
  parameters: Record<string, unknown>;
  configuration: Record<string, unknown>;
  metrics: Record<string, Metric>;
  artifacts: Artifact[];
  interpretation?: string;
  updated_at?: string;
  created_at?: string;
  code_version?: string;
  git_commit?: string;
  environment?: string;
};
export type Run = Result & {run_id: string};
export type Experiment = Result & {
  reservation_status?: string;
  snapshot_note?: string;
  source_application?: string;
  key: string;
  project_id: string;
  series_id: string;
  experiment_id: string;
  title: string;
  path: string;
  objective?: string;
  hypothesis?: string;
  method?: string;
  limitations?: string;
  next_steps?: string;
  status_note?: string;
  viewer?: string;
  plan_snapshot?: PlanningSnapshot;
  plan_changed?: boolean;
  runs: Run[];
  datasets: string[];
  parent_experiments: string[];
};
export type GraphNode = {
  verification?: 'verified' | 'unverified';
  run_id?: string;
  viewer?: string;
  id: string;
  label: string;
  kind: string;
  project_id?: string;
  experiment_key?: string;
  artifact_id?: string;
  path?: string;
};
export type Edge = {source: string; target: string; type: string; evidence?: string};
export type Storage = {
  medium?: string;
  checked_at?: string;
  evidence?: string;
  external?: boolean;
  id: string;
  title: string;
  status: string;
  source: string;
  indexed_at?: string;
  total?: number;
  available?: number;
  entries: {
    path: string;
    dataset_id?: string;
    availability?: string;
    size?: number;
    project_id?: string;
  }[];
  missing: string[];
};
export type Catalog = {
  project_links?: boolean;
  collections?: import('./collection.tsx').Collection[];
  snapshot_at?: string;
  publications?: import('./publications.tsx').Publication[];
  compact?: boolean;
  workspace?: string;
  indexed_at: string;
  projects: Project[];
  experiments: Experiment[];
  issues: string[];
  graph: {nodes: GraphNode[]; edges: Edge[]};
  storage: Storage[];
};

/** Hash routes survive refresh without exposing a filesystem path to the HTTP server. */
export function route(hash: string) {
  const [raw, query] = hash.replace(/^#\/?/, '').split('?');
  const [page = 'overview', ...ids] = raw
    .split('/')
    .filter(Boolean)
    .map((x) => {
      try {
        return decodeURIComponent(x);
      } catch {
        return '';
      }
    });
  return {page, id: ids.join('/'), query: new URLSearchParams(query)};
}
type Params = Record<string, string | undefined>;
export function link(page: string, id = '', params: Params = {}) {
  const entries = new URLSearchParams();
  for (const [name, v] of Object.entries(params)) if (v) entries.set(name, v);
  return (
    '#/' +
    page +
    (id ? '/' + id.split('/').map(encodeURIComponent).join('/') : '') +
    (entries.size ? '?' + entries : '')
  );
}
export type Route = ReturnType<typeof route>;
export function change(current: Route, changes: Params) {
  const existing = Object.fromEntries(current.query);
  if (['tab', 'run'].some((k) => Object.hasOwn(changes, k) && changes[k] !== existing[k]))
    delete existing.moment;
  return link(current.page, current.id, {...existing, ...changes});
}

export const statuses: Record<string, string> = {
  paused: '일시 정지',
  cancelled: '취소',
  archived: '보관',
  planned: '계획',
  running: '실행 중',
  partial: '부분 완료',
  completed: '완료',
  failed: '실패',
  interrupted: '중단',
  unknown: '미확인',
  connected: '연결됨',
  disconnected: '연결 안 됨',
  future: '예정',
  candidate: '후보',
  selected: '선정',
  rejected: '제외',
  open: '미결정',
  decided: '확정',
  superseded: '대체됨',
  draft: '초안',
  ready: '준비됨',
  dropped: '중단',
};
export const kinds: Record<string, string> = {
  project: '프로젝트',
  series: '시리즈',
  plan: '계획',
  decision: '결정',
  experiment: '실험',
  run: '실행',
  dataset: '데이터셋',
  code: '코드',
  figure: '그림',
  table: '표',
  report: '보고서',
  output: '출력',
  conference: '학회',
  technical_report: '기술 보고서',
  manuscript: '논문',
  presentation: '발표',
  submission: '제출본',
  poster: '포스터',
  funded_project: '연구과제',
  system: '시스템',
  publication: '출판물',
  configuration: '설정',
  artifact: '산출물',
  metric: '지표',
};
export const relationLabels: Record<string, string> = {
  generated_by: '생성 주체',
  included_in: '포함된 곳',
  derived_from: '파생 출처',
  uses: '사용',
  funded_by: '지원 과제',
  compares_with: '비교 대상',
  extends: '확장 대상',
  submitted_to: '제출처',
  presented_at: '발표 학회',
  cites: '인용',
};
export function display(map: Record<string, string>, id: string) {
  return Object.hasOwn(map, id.toLowerCase()) ? map[id.toLowerCase()] : id;
}
export function bytes(n?: number) {
  if (n === undefined || n == null || !Number.isFinite(n)) return '미확인';
  const power = Math.min(5, Math.max(0, Math.floor(Math.log10(Math.max(1, n)) / 3)));
  return (
    (n / 1000 ** power).toLocaleString('en', {maximumFractionDigits: power === 0 ? 0 : 1}) +
    ' ' +
    ['B', 'KB', 'MB', 'GB', 'TB', 'PB'][power]
  );
}
export function usage(device: Pick<Storage, 'total' | 'available'>) {
  const {total, available} = device;
  if (
    total == null ||
    available == null ||
    !Number.isSafeInteger(total) ||
    !Number.isSafeInteger(available) ||
    total <= 0 ||
    available < 0 ||
    available > total
  )
    return;
  const used = total - available;
  const fraction = used / total;
  return {used, total, available, fraction, percent: (fraction * 100).toFixed(1) + '%'};
}
export function capacitySource(d: Storage) {
  if (d.status === 'future' || d.evidence === 'planned') return '계획 장치';
  if (d.evidence === 'historical') return '과거 조사';
  if (d.evidence === 'registry') return '등록 정보';
  if (d.evidence === 'index') return '색인 당시';
  return '기준 미확인';
}
export function date(iso?: string, time = false) {
  if (!iso) return '—';
  if (!iso.includes('T') || Number.isNaN(Date.parse(iso))) return iso;
  const stamp = new Date(iso);
  return (
    stamp.toLocaleDateString('sv-SE') +
    (time ? ' ' + stamp.toLocaleTimeString('sv-SE').slice(0, 5) : '')
  );
}
export function includesAll(q: string, ...parts: (string | undefined)[]) {
  const value = parts.join(' ').normalize('NFC').toLowerCase();
  return q
    .normalize('NFC')
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .every((word) => value.includes(word));
}
export function title(e: Experiment) {
  return e.title.startsWith(e.experiment_id)
    ? e.title.slice(e.experiment_id.length).replace(/^\s*[·:–-]?\s*/, '') || e.title
    : e.title;
}
export function files(e: Experiment) {
  return [e, ...e.runs].flatMap((result) =>
    result.artifacts.map((file) => ({
      file,
      exp: e,
      run: 'run_id' in result ? result.run_id : undefined,
    })),
  );
}
export type FileRef = ReturnType<typeof files>[number];
/** Resolve the same logical owner in the results list and the inspector. */
export function browserFiles(exp: Experiment, run: Run | undefined, query: URLSearchParams) {
  const id = query.get('artifact');
  const kind = query.get('kind');
  const entries = (run ? [run, exp] : [exp]).flatMap((owner) => {
    const scope = 'run_id' in owner ? owner.run_id : undefined;
    return owner.artifacts
      .filter((file) => !kind || file.kind === kind)
      .map((file) => ({file, scope, key: JSON.stringify([scope, file.id])}));
  });
  const common = query.get('scope') === 'common' || !query.has('run');
  const owner = common ? undefined : run?.run_id;
  if (id && query.get('scope') === 'run' && (!query.has('run') || !run))
    return {entries, index: -1, selected: undefined};
  let index = id
    ? entries.findIndex((item) => item.file.id === id && item.scope === owner)
    : 0;
  // Only a signed, revision-bound migration can alias a common artifact.
  if (id && index < 0 && (common || !query.has('scope'))) {
    const aliases = entries.filter((item) => !item.scope && item.file.former_id === id);
    if (aliases.length === 1) index = entries.indexOf(aliases[0]);
  }
  // Old links may specify a run as a list filter only.
  if (index < 0 && query.has('run') && !query.has('scope'))
    index = entries.findIndex((item) => item.file.id === id);
  return {entries, index, selected: entries[index]};
}

export function fileLink(ref: FileRef, selectedRun?: string) {
  return link('experiments', ref.exp.key, {
    tab: 'results',
    run: ref.run ?? selectedRun,
    scope: !ref.run && selectedRun ? 'common' : undefined,
    artifact: ref.file.id,
  });
}
const runOrder = new Intl.Collator('en', {numeric: true});
function runTime(run: Run) {
  for (const value of [run.updated_at, run.created_at]) {
    if (!value) continue;
    const time = Date.parse(value);
    if (Number.isFinite(time)) return time;
  }
  return -Infinity;
}
/** Prefer known timestamps. Break ties using numeric runs without modifying stored IDs. */
export function newestFirst(a: Run, b: Run) {
  return runTime(b) - runTime(a) || runOrder.compare(b.run_id, a.run_id);
}
export function selectRun(e: Experiment, id?: string | null) {
  if (id) return e.runs.find((run) => run.run_id === id);
  return e.runs.reduce<Run | undefined>(
    (best, current) => (!best || newestFirst(current, best) < 0 ? current : best),
    undefined,
  );
}
/** A publication or grant can have multiple owners. Follow direct evidence only. */
export function projectNodes(graph: Catalog['graph'], project: string) {
  if (!project) return graph.nodes;
  const owners = new Set(['project:' + project]);
  for (const node of graph.nodes) {
    if (
      (node.kind === 'experiment' || node.kind === 'run') &&
      (node.project_id === project || node.experiment_key?.startsWith(project + '/'))
    )
      owners.add(node.id);
  }
  const related = new Set<string>();
  for (const edge of graph.edges) {
    if (owners.has(edge.source)) related.add(edge.target);
    if (owners.has(edge.target)) related.add(edge.source);
  }
  return graph.nodes.filter((n) => n.project_id === project || related.has(n.id));
}
export function result(e: Experiment, run?: Run): Result {
  return run
    ? {
        ...e,
        ...run,
        // A run never inherits experiment-wide observations.
        git_commit: run.git_commit,
        working_tree_dirty: run.working_tree_dirty,
        interpretation: run.interpretation,
        metrics: run.metrics,
        parameters: {...e.parameters, ...run.parameters},
        configuration: {...e.configuration, ...run.configuration},
        artifacts: [...run.artifacts, ...e.artifacts],
      }
    : e;
}
/** Preserve scope as well as revision when a file belongs to both a run and its parent. */
export function comparisonImages(exp: Experiment, run?: Run) {
  return (run ? [run, exp] : [exp]).flatMap((owner) => {
    const scope = 'run_id' in owner ? owner.run_id : undefined;
    return owner.artifacts
      .filter((file) => file.preview === 'image')
      .map((file) => ({key: JSON.stringify([scope, file.id]), scope, file}));
  });
}

export function treeState(data: Result) {
  return data.working_tree_dirty === undefined
    ? '미기록'
    : data.working_tree_dirty
      ? '변경 있음'
      : '변경 없음';
}

/** Inherit only labelled defaults. A commit is never an environment default. */
export function provenance(
  data: Result,
  run: Run | undefined,
  field: 'code_version' | 'environment',
) {
  const value = data[field];
  return value && run && run[field] === undefined ? value + ' (실험 공통)' : value;
}

export function neighbors(node: string, catalog: Catalog) {
  return catalog.graph.edges.filter((e) => e.target === node || e.source === node);
}
/** Publication bookmarks must resolve through the exact current citation, never a placeholder. */
export function isResolvedNode(node: GraphNode, catalog: Catalog) {
  const citation = /^(?:figure|table):([^:]+:[^/]+\/[^/]+)\/([^/]+)$/.exec(node.id);
  if (!citation) return true;
  const [, publication, reference] = citation;
  if (!reference.startsWith('ref-')) return false;
  const record = catalog.publications?.find((p) => p.node_id === publication);
  return !!record?.sources.some(
    (source) =>
      source.source_node === node.id &&
      !source.missing &&
      source.verification !== 'mismatch' &&
      source.experiment_key === node.experiment_key &&
      source.run_id === node.run_id &&
      !!source.file_id &&
      source.file_id === node.artifact_id,
  );
}

export function target(node: GraphNode, catalog: Catalog) {
  if (!isResolvedNode(node, catalog)) return link('graph', '', {node: node.id});
  if (catalog.publications?.some((p) => p.node_id === node.id))
    return link('outputs', '', {publication: node.id});
  if (node.kind === 'series')
    return link('experiments', '', {
      project: node.project_id,
      series: node.id.split('/').at(-1),
    });
  if ((node.kind === 'plan' || node.kind === 'decision') && node.project_id)
    return link('projects', node.project_id, {tab: 'planning'});
  if (node.kind === 'configuration' && node.experiment_key)
    return link('experiments', node.experiment_key, {run: node.run_id, tab: 'config'});
  if (node.experiment_key) {
    const exp = catalog.experiments.find((e) => e.key === node.experiment_key);
    if (exp) {
      // A legacy graph reference may have no producer id. Only an unambiguous
      // file can identify its run. Publication references carry an exact scope.
      const refs = files(exp).filter((r) => r.file.id === node.artifact_id);
      const ref = refs.find((r) => r.run === node.run_id);
      if (ref) return fileLink(ref);
      const fixed = catalog.publications?.some((p) =>
        p.sources.some((s) => s.source_node === node.id),
      );
      if (!node.run_id && !fixed && refs.length === 1) return fileLink(refs[0]);
      if (node.artifact_id)
        return link('experiments', exp.key, {
          tab: 'results',
          artifact: node.artifact_id,
          scope: node.run_id ? 'run' : 'common',
          run: node.run_id,
        });
      return link('experiments', exp.key, {
        run:
          node.kind === 'run'
            ? exp.runs.find(
                (r) =>
                  node.id.endsWith(':' + r.run_id) ||
                  node.id.endsWith('/' + r.run_id) ||
                  node.label === r.run_id,
              )?.run_id
            : undefined,
      });
    }
  }
  return node.project_id
    ? link('projects', node.project_id)
    : link('graph', '', {node: node.id, local: '1'});
}
export function viewerUrl(url?: string) {
  if (!url) return;
  try {
    const parsed = new URL(url);
    if (
      parsed.protocol === 'http:' &&
      ['127.0.0.1', 'localhost'].includes(parsed.hostname) &&
      !parsed.username &&
      !parsed.password
    )
      return parsed.href;
  } catch {
    return;
  }
}
export function sharedKeys(...records: Record<string, unknown>[]) {
  return Array.from(new Set(records.flatMap((record) => Object.keys(record))));
}
/** Preserve type and sort nested keys before comparing configuration fragments. */
export function canonical(value: unknown): string {
  if (value === undefined) return '—';
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(canonical).join(', ') + ']';
  return (
    '{' +
    Object.entries(value)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([k, v]) => JSON.stringify(k) + ': ' + canonical(v))
      .join(', ') +
    '}'
  );
}
/** Only compare metrics with an explicit, matching evaluation contract. */
/**
 * Run declarations qualify experiment inputs. Unlabelled or redacted cohorts
 * cannot support a ranking, even if both metric files use the same units.
 */
export function cohort(a: Experiment, b: Experiment, runA?: Run, runB?: Run) {
  function ids(data: string[]) {
    if (!data.length || data.some((v) => !v.trim() || v.includes('[비공개]'))) return;
    return JSON.stringify([...new Set(data)].sort());
  }
  const inputsA = runA?.datasets || [];
  const inputsB = runB?.datasets || [];
  const left = ids([...a.datasets, ...inputsA]);
  const right = ids([...b.datasets, ...inputsB]);
  if (!left || !right) return '데이터셋 미확인';
  if (left !== right) return '데이터셋 불일치';
  // An experiment can enumerate a pool of inputs while runs use different subsets.
  if (inputsA.length && inputsB.length && ids(inputsA) !== ids(inputsB))
    return '실행별 데이터셋 불일치';
  return '';
}
export function verdict(a?: Metric, b?: Metric) {
  if (!a || !b) return '누락';
  if (
    !a.unit?.trim() ||
    a.unit.includes('[비공개]') ||
    a.unit !== b.unit ||
    !a.condition?.trim() ||
    a.condition.includes('[비공개]') ||
    a.condition !== b.condition ||
    !a.direction ||
    a.direction !== b.direction ||
    !['min', 'max'].includes(a.direction) ||
    !Number.isFinite(a.value) ||
    !Number.isFinite(b.value)
  )
    return '판정 보류';
  if (a.value === b.value) return '동일';
  return a.value > b.value === (a.direction === 'min') ? '개선' : '악화';
}
export type Choice = {key: string; run?: string};
export function comparison(a?: Choice, b?: Choice) {
  return link('compare', '', {a: a?.key, b: b?.key, ra: a?.run, rb: b?.run});
}
export const same = (a: Choice, b: Choice) => a.key === b.key && a.run === b.run;
export function choose(list: Choice[], next: Choice) {
  return list.some((x) => same(x, next))
    ? list.filter((x) => !same(x, next))
    : [...list.slice(-1), next];
}
export type Tree = {
  name: string;
  path: string;
  children: Map<string, Tree>;
  entries: Storage['entries'];
  entry?: Storage['entries'][number];
};
export function tree(entries: Storage['entries']) {
  const root: Tree = {name: '', path: '', children: new Map(), entries: []};
  for (const entry of entries) {
    let parent = root;
    for (const name of entry.path.split('/').filter(Boolean)) {
      if (!parent.children.has(name))
        parent.children.set(name, {
          name,
          path: parent.path ? parent.path + '/' + name : name,
          children: new Map(),
          entries: [],
        });
      parent = parent.children.get(name)!;
    }
    parent.entries.push(entry);
    parent.entry = parent.entries.length === 1 ? entry : undefined;
  }
  return [...root.children.values()];
}

/** Prefer two comparable records without embedding a particular research identifier. */
export function defaultPair(experiments: Experiment[]) {
  const matches = new Map<string, string>();
  for (const exp of experiments) {
    const run = selectRun(exp);
    const record = result(exp, run);
    if (!record.artifacts.some((file) => file.preview === 'image')) continue;
    for (const metric of Object.keys(record.metrics)) {
      const key = JSON.stringify([exp.project_id, exp.series_id, metric]);
      const first = matches.get(key);
      if (first && first !== exp.key) return [first, exp.key];
      matches.set(key, exp.key);
    }
  }
  return experiments.slice(0, 2).map((exp) => exp.key);
}
