import {
  createContext,
  useContext,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import {
  emptyServices,
  validResponse,
  shouldPoll,
  expiry,
  expireObservations,
  mergeSnapshot,
  stateFor,
  unknown,
  type Service,
  type State,
  type ServicesResponse,
} from './services.ts';

export const intervals = [5, 10, 30, 60, 0];
interface Monitor {
  data: ServicesResponse;
  failed: boolean;
  pending: boolean;
  poll: number;
  setPoll: (seconds: number) => void;
  retry: () => void;
  checking: ReadonlySet<string>;
  check: (service: Service) => void;
}
export const MonitorContext = createContext<Monitor>({
  data: emptyServices,
  failed: false,
  pending: true,
  poll: 10,
  setPoll: () => {},
  retry: () => {},
  checking: new Set(),
  check: () => {},
});
export const useMonitor = () => useContext(MonitorContext);
const preference = 'satgeo.portal.poll-seconds';
function readPoll() {
  try {
    const value = Number(localStorage.getItem(preference) ?? 10);
    return intervals.includes(value) ? value : 10;
  } catch {
    return 10;
  }
}
/** The catalog never waits for this secondary, view-only endpoint. */
export function MonitorProvider({children}: {children: ReactNode}) {
  const [data, setData] = useState<ServicesResponse>(emptyServices);
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState(true);
  const [poll, setPollValue] = useState(readPoll);
  const refresh = useRef(() => {});
  const initialized = useRef(false);
  const activeChecks = useRef(new Set<string>());
  const [checking, setChecking] = useState<ReadonlySet<string>>(new Set());
  const duringSnapshot = useRef<Set<string> | null>(null);
  const readOnly = useRef(false);
  // A list refresh must never trigger checks against the registered applications.
  const check = useCallback(async (service: Service) => {
    const id = service.id;
    if (
      !service.observation ||
      service.observation === 'blocked' ||
      activeChecks.current.has(id)
    )
      return;
    activeChecks.current.add(id);
    setChecking(new Set(activeChecks.current));
    let state: State;
    try {
      const response = await fetch('/api/services/' + encodeURIComponent(id) + '/verify', {
        cache: 'no-store',
        redirect: 'error',
        signal: AbortSignal.timeout(6500),
      });
      if (!response.ok) throw Error();
      const payload: State = await response.json();
      if (!validResponse({...emptyServices, states: {[id]: payload}})) throw Error();
      state = payload;
    } catch {
      state = {...unknown, error: '개별 확인에 실패했습니다. 연결 상태를 다시 확인하세요.'};
    }
    duringSnapshot.current?.add(id);
    setData((old) => {
      const registration = old.services.find((s) => s.id === id);
      if (JSON.stringify(service) !== JSON.stringify(registration)) return old;
      const previous = stateFor(old, id);
      if (Date.parse(previous.checked_at) > Date.parse(state.checked_at)) return old;
      return expireObservations({...old, states: {...old.states, [id]: state}}, Date.now());
    });
    activeChecks.current.delete(id);
    setChecking(new Set(activeChecks.current));
  }, []);
  function setPoll(seconds: number) {
    if (!intervals.includes(seconds)) return;
    setPollValue(seconds);
    try {
      localStorage.setItem(preference, String(seconds));
    } catch {
      /* The current tab still honors the preference. */
    }
  }
  useEffect(() => {
    const times = data.services.flatMap((s) => {
      const state = stateFor(data, s.id);
      const timeout = expiry(s, state);
      return (state.status !== 'unknown' || state.verified || state.management) &&
        Number.isFinite(timeout)
        ? [timeout]
        : [];
    });
    if (!times.length) return;
    const timer = window.setTimeout(
      () => setData((old) => (old === data ? expireObservations(data, Date.now()) : old)),
      Math.max(0, Math.min(...times) - Date.now() + 50),
    );
    return () => window.clearTimeout(timer);
  }, [data]);
  useEffect(() => {
    let timer: number | undefined;
    let active = true;
    let controller: AbortController | undefined;
    async function query(force = false) {
      if (
        !active ||
        controller ||
        !shouldPoll(poll, initialized.current, force, document.hidden)
      )
        return;
      initialized.current = true;
      window.clearTimeout(timer);
      controller = new AbortController();
      const timeout = window.setTimeout(() => controller?.abort(), 6500);
      if (force) setPending(true);
      try {
        const completed = new Set<string>();
        duringSnapshot.current = completed;
        const response = await fetch(
          '/api/services' + (force && !readOnly.current ? '?refresh=true' : ''),
          {
            signal: controller.signal,
            cache: 'no-store',
          },
        );
        if (!response.ok) throw Error();
        const payload: ServicesResponse = await response.json();
        if (!validResponse(payload)) throw Error();
        if (active) {
          readOnly.current =
            !!payload.observation && !payload.services.some((s) => s.operational);
          setData((old) => mergeSnapshot(old, payload, completed, Date.now()));
          setFailed(false);
        }
      } catch {
        if (active) {
          setData((old) => ({...old, states: {}}));
          setFailed(true);
        }
      } finally {
        window.clearTimeout(timeout);
        controller = undefined;
        if (active) {
          duringSnapshot.current = null;
          setPending(false);
          if (!document.hidden && poll) timer = window.setTimeout(() => query(), poll * 1000);
        }
      }
    }
    refresh.current = () => query(true);
    // Background timers can pause during sleep. Expire on resume even in manual mode.
    const expire = () => setData((old) => expireObservations(old, Date.now()));
    const visibility = () => {
      if (document.hidden) window.clearTimeout(timer);
      else {
        expire();
        void query();
      }
    };
    window.addEventListener('pageshow', expire);
    window.addEventListener('focus', expire);
    document.addEventListener('visibilitychange', visibility);
    if (poll || !initialized.current) query();
    else setPending(false);
    return () => {
      active = false;
      duringSnapshot.current = null;
      window.removeEventListener('pageshow', expire);
      window.removeEventListener('focus', expire);
      controller?.abort();
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [poll]);
  return (
    <MonitorContext.Provider
      value={{
        data,
        pending,
        failed,
        poll,
        setPoll,
        checking,
        check,
        retry: () => refresh.current(),
      }}
    >
      {children}
    </MonitorContext.Provider>
  );
}
