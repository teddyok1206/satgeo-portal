import {createContext, useContext, useEffect, useRef, useState, type ReactNode} from 'react';
import {
  emptyServices,
  validResponse,
  shouldPoll,
  expiry,
  expireObservations,
  stateFor,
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
}
export const MonitorContext = createContext<Monitor>({
  data: emptyServices,
  failed: false,
  pending: true,
  poll: 10,
  setPoll: () => {},
  retry: () => {},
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
      return state.status !== 'unknown' && Number.isFinite(timeout) ? [timeout] : [];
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
        const response = await fetch('/api/services' + (force ? '?refresh=true' : ''), {
          signal: controller.signal,
          cache: 'no-store',
        });
        if (!response.ok) throw Error();
        const payload: ServicesResponse = await response.json();
        if (!validResponse(payload)) throw Error();
        if (active) {
          setData(payload);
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
          setPending(false);
          if (!document.hidden && poll) timer = window.setTimeout(() => query(), poll * 1000);
        }
      }
    }
    refresh.current = () => query(true);
    const visibility = () => {
      if (document.hidden) window.clearTimeout(timer);
      else query();
    };
    document.addEventListener('visibilitychange', visibility);
    if (poll || !initialized.current) query();
    else setPending(false);
    return () => {
      active = false;
      controller?.abort();
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [poll]);
  return (
    <MonitorContext.Provider
      value={{data, pending, failed, poll, setPoll, retry: () => refresh.current()}}
    >
      {children}
    </MonitorContext.Provider>
  );
}
