import {link, viewerUrl} from './model.ts';

export type Application = {
  id: string;
  kind: 'system' | 'simulation';
  title: string;
  description: string;
  path: string;
  service_id: string;
  project_id?: string;
  documentation: string;
  experiment_keys?: string[];
  archive?: boolean;
  signals?: {collector: string; api: string};
};
export type Service = {
  id: string;
  title: string;
  description: string;
  type: 'web' | 'api' | 'collector' | 'engine' | 'job';
  application_id?: string;
  project_id?: string;
  cwd: string;
  environment: string;
  host?: '127.0.0.1' | 'localhost';
  port?: number;
  url?: string;
  health?: {path: string; expected_status?: string};
  identity: {executable: string; argument: string; pid_file?: string};
  dependencies: string[];
  capabilities: string[];
  permissions: ['observe'];
  interval: number;
  timeout: number;
  documentation: string;
  log?: string;
  warning?: string;
  managed_display?: boolean;
  operational?: boolean;
  allow_popups?: boolean;
  observation?: 'operational' | 'process' | 'health' | 'display' | 'blocked';
};
export type Action = 'start' | 'stop' | 'restart';
export type State = {
  management?: {
    blocked?: boolean;
    reason?: string;
    automatic?: boolean;
    owned?: boolean;
    backend?: string;
    policy?: string;
    restart?: string;
    generation?: string;
    actions?: Action[];
  };
  status:
    | 'running'
    | 'stopped'
    | 'starting'
    | 'stopping'
    | 'failed'
    | 'degraded'
    | 'unreachable'
    | 'unknown';
  last_healthy?: string;
  checked_at: string;
  verified: boolean;
  pid?: number;
  started_at?: number;
  port?: number;
  cpu_percent?: number;
  memory_bytes?: number;
  uptime_seconds?: number;
  process_only?: boolean;
  child_pid?: number;
  stale?: boolean;
  responding?: boolean;
  latency_ms?: number;
  error?: string;
  embed?: 'allowed' | 'blocked' | 'unknown';
  jobs?: number;
  history: {at: string; cpu_percent?: number; memory_bytes?: number; latency_ms?: number}[];
  errors: string[];
  updated_at?: string;
  cycle?: {
    phase: 'busy' | 'idle';
    at: string;
    interval_seconds: number;
    outcome: 'ok' | 'failed' | 'pending' | 'unknown';
    overdue: boolean;
  };
  engine?: 'ready' | 'unavailable' | 'starting';
  children?: {role: string; pid: number}[];
  last_message_at?: string;
  last_analysis_at?: string;
  database?: string;
};
export type ObservationNote = {
  label: string;
  detail: string;
  artifact?: string;
  common?: string;
  run?: string;
};
export const observationLabels = {
  operational: '실제 앱',
  process: '프로세스만 확인',
  health: '상태 응답 확인',
  display: '표시 전용 웹',
  blocked: '조회 보류',
};
export type ServicesResponse = {
  build?: string;
  observation?: {
    build: string;
    notes: Record<string, ObservationNote>;
    roles: {title: string; detail: string}[];
  };
  error?: string;
  applications: Application[];
  services: Service[];
  states: Record<string, State>;
};

export const emptyServices: ServicesResponse = {applications: [], services: [], states: {}};
export const unknown: State = {
  status: 'unknown',
  verified: false,
  checked_at: '',
  history: [],
  errors: [],
};
export const serviceLabels: Record<State['status'], string> = {
  running: '정상',
  stopped: '중지',
  starting: '시작 중',
  stopping: '종료 중',
  failed: '실패',
  degraded: '주의',
  unreachable: '응답 없음',
  unknown: '미확인',
};
export function applicationPath(app: Application) {
  return link(app.kind === 'system' ? 'systems' : 'simulations', app.id);
}
export function stateFor(data: ServicesResponse, id: string): State {
  return Object.hasOwn(data.states, id) ? data.states[id] : unknown;
}
export function status(state: State) {
  return state.status === 'running' && (!state.verified || state.process_only)
    ? 'unknown'
    : state.status;
}
export function matchesFilter(state: State, filter: string) {
  const value = status(state);
  if (filter === 'attention')
    return value === 'degraded' || value === 'unreachable' || value === 'failed';
  if (filter === 'jobs') return state.jobs != null && state.jobs > 0;
  return !filter || value === filter;
}
export function counts(data: ServicesResponse) {
  const states = data.services.map((s) => stateFor(data, s.id));
  const known = states.filter((s) => s.jobs != null);
  const incomplete = data.services.some(
    (service, i) => service.capabilities?.includes('jobs') && states[i].jobs == null,
  );
  return {
    running: states.filter((s) => matchesFilter(s, 'running')).length,
    attention: states.filter((s) => matchesFilter(s, 'attention')).length,
    unknown: states.filter((s) => matchesFilter(s, 'unknown')).length,
    jobs:
      known.length && !incomplete ? known.reduce((sum, s) => sum + s.jobs!, 0) : undefined,
  };
}
/** Stale observations may still be useful for history, never for opening an app. */
export function expiry(service: Service, state: State) {
  return Date.parse(state.checked_at) + Math.max(90, service.interval * 2) * 1000;
}
export function freshSample(service: Service, state: State, now: number) {
  const checked = Date.parse(state.checked_at);
  return !state.stale && checked <= now + 5000 && now < expiry(service, state);
}

/** A signed automatic-start choice can always be revoked after a fresh status check. */
export function canSetAutomatic(service: Service, state: State, now: number) {
  if (!service.operational || !freshSample(service, state, now)) return false;
  const management = state.management;
  return management?.automatic === true || (!!management?.generation && !management.blocked);
}

export function expireObservations(data: ServicesResponse, now: number) {
  const states = {...data.states};
  for (const s of data.services) {
    const state = stateFor(data, s.id);
    if (
      (state.status !== 'unknown' || state.verified || state.management) &&
      !freshSample(s, state, now)
    )
      states[s.id] = {
        ...unknown,
        checked_at: state.checked_at,
        stale: true,
        last_healthy: state.last_healthy,
        history: state.history,
        errors: state.errors,
        error: '확인 시간이 지나 상태를 다시 조회해야 합니다.',
      };
  }
  return {...data, states};
}
/** Preserve newer individual checks without losing other services' updates. */
export function mergeSnapshot(
  previous: ServicesResponse,
  snapshot: ServicesResponse,
  completed: ReadonlySet<string>,
  now: number,
) {
  const states = {...snapshot.states};
  if (previous.build === snapshot.build) {
    for (const service of snapshot.services) {
      if (!completed.has(service.id)) continue;
      const old = previous.services.find((s) => s.id === service.id);
      if (!old || JSON.stringify(old) !== JSON.stringify(service)) continue;
      const checked = stateFor(previous, service.id);
      const incoming = stateFor(snapshot, service.id);
      if (!(Date.parse(incoming.checked_at) > Date.parse(checked.checked_at))) {
        states[service.id] = checked;
      }
    }
  }
  return expireObservations({...snapshot, states}, now);
}

/** An app must refer back to the same registry entry. Never use producer URL strings. */
export function serviceFor(data: ServicesResponse, app: Application) {
  return data.services.find(
    (s) => s.id === app.service_id && s.application_id === app.id && s.type === 'web',
  );
}
/** Popup windows inherit the originating frame's sandbox, including navigation limits. */
export function frameSandbox(service?: Service) {
  const base = 'allow-scripts allow-same-origin';
  if (service?.operational !== true) return base;
  const live = base + ' allow-downloads allow-forms allow-modals';
  return service.allow_popups === true ? live + ' allow-popups' : live;
}
export function verifiedUrl(service: Service | undefined, state: State) {
  if (
    !service ||
    service.type !== 'web' ||
    (service.observation !== undefined &&
      service.observation !== 'display' &&
      !(service.observation === 'operational' && service.operational)) ||
    !service.capabilities.includes('open') ||
    state.verified !== true ||
    state.process_only ||
    state.stale ||
    typeof state.pid !== 'number' ||
    !Number.isSafeInteger(state.pid) ||
    state.pid <= 0 ||
    typeof state.started_at !== 'number' ||
    !Number.isFinite(state.started_at) ||
    state.started_at <= 0 ||
    (service.operational &&
      (state.management?.owned !== true ||
        typeof state.management.generation !== 'string' ||
        !state.management.generation)) ||
    (state.status !== 'running' &&
      !(service.operational && ['starting', 'degraded'].includes(state.status))) ||
    state.responding !== true
  )
    return;
  if (!freshSample(service, state, Date.now())) return;
  const href = viewerUrl(service.url);
  if (!href || !service.host || !service.port) return;
  const parsed = new URL(href);
  if (
    parsed.hostname !== service.host ||
    Number(parsed.port) !== service.port ||
    (state.port != null && state.port !== service.port)
  )
    return;
  return parsed.href;
}
/** A legacy viewer may add a single, plain experiment identifier to the exact URL. */
export function navigationUrl(service: Service | undefined, state: State, url?: string) {
  const requested = viewerUrl(url);
  const expected = verifiedUrl(service, state);
  if (!requested || !expected) return;
  if (requested === expected) return requested;
  if (service?.observation) return;
  const parsed = new URL(requested);
  if (/^\?exp=[A-Za-z0-9][A-Za-z0-9_-]{0,95}$/.test(parsed.search)) {
    parsed.search = '';
    if (parsed.href === expected) return requested;
  }
}
export function viewerTarget(data: ServicesResponse, url?: string) {
  if (!url) return;
  for (const service of data.services) {
    const href = navigationUrl(service, stateFor(data, service.id), url);
    if (href) return {href, service};
  }
}
export function duration(seconds?: number) {
  if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '미확인';
  if (seconds < 60) return Math.floor(seconds) + '초';
  if (seconds < 3600) return Math.floor(seconds / 60) + '분';
  const days = Math.floor(seconds / 86400);
  return (
    (days ? days + '일 ' : '') +
    (Math.floor(seconds / 3600) % 24) +
    '시간 ' +
    (Math.floor(seconds / 60) % 60) +
    '분'
  );
}
export function validResponse(data: ServicesResponse) {
  return (
    data &&
    (!data.observation ||
      (typeof data.observation.build === 'string' &&
        data.observation.notes &&
        Object.values(data.observation.notes).every(
          (n) =>
            typeof n?.label === 'string' &&
            typeof n.detail === 'string' &&
            [n.artifact, n.run, n.common].every(
              (v) => v === undefined || typeof v === 'string',
            ),
        ) &&
        Array.isArray(data.observation.roles) &&
        data.observation.roles.every(
          (r) => typeof r?.title === 'string' && typeof r.detail === 'string',
        ))) &&
    Array.isArray(data.services) &&
    Array.isArray(data.applications) &&
    !!data.states &&
    typeof data.states === 'object' &&
    data.services.every(
      (s) =>
        typeof s?.id === 'string' &&
        typeof s.title === 'string' &&
        (!data.observation ||
          (!!s.observation && Object.hasOwn(observationLabels, s.observation))) &&
        s.identity &&
        typeof s.identity.executable === 'string' &&
        Number.isFinite(s.interval) &&
        Array.isArray(s.capabilities) &&
        Array.isArray(s.dependencies) &&
        (s.warning === undefined || typeof s.warning === 'string'),
    ) &&
    data.applications.every(
      (a) =>
        typeof a?.id === 'string' &&
        typeof a.title === 'string' &&
        (!a.signals ||
          (typeof a.signals.collector === 'string' && typeof a.signals.api === 'string')),
    ) &&
    Object.values(data.states).every(
      (s) =>
        s &&
        Object.hasOwn(serviceLabels, s.status) &&
        typeof s.verified === 'boolean' &&
        Array.isArray(s.errors) &&
        Array.isArray(s.history),
    )
  );
}

export function approvedViewer(data: ServicesResponse, url?: string) {
  return viewerTarget(data, url)?.href;
}
/** Authorize just one explicit navigation against the same live process instance. */
export async function verifyNavigation(
  service: Service,
  previous: State,
  embed: boolean,
  signal: AbortSignal,
  request: typeof fetch = fetch,
) {
  const expected = verifiedUrl(service, previous);
  if (!expected || signal.aborted) return false;
  try {
    const response = await request(
      '/api/services/' + encodeURIComponent(service.id) + '/verify',
      {
        method: 'GET',
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.any([signal, AbortSignal.timeout(6500)]),
      },
    );
    if (!response.ok) return false;
    const current: State = await response.json();
    return (
      !signal.aborted &&
      current.pid === previous.pid &&
      current.started_at === previous.started_at &&
      current.port === previous.port &&
      current.management?.generation === previous.management?.generation &&
      verifiedUrl(service, current) === expected &&
      (!embed ||
        (service.capabilities.includes('embed') &&
          previous.embed === 'allowed' &&
          current.embed === 'allowed'))
    );
  } catch {
    return false;
  }
}

/** Manual mode permits the initial registry fetch, then only explicit refreshes. */
export function shouldPoll(
  poll: number,
  initialized: boolean,
  force: boolean,
  hidden: boolean,
) {
  return !hidden && (force || !initialized || poll > 0);
}

export type OpenRequest = {generation: string; expires: number};
/** Only the explicitly requested run can open, within a short preparation window. */
export function canOpenRequested(request: OpenRequest | undefined, state: State) {
  return (
    !!request?.generation &&
    request.expires > Date.now() &&
    state.management?.policy === 'on_demand' &&
    state.management.owned === true &&
    state.management.generation === request.generation &&
    state.status === 'running' &&
    state.verified &&
    state.responding === true &&
    state.embed === 'allowed'
  );
}
