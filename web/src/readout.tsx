import {
  createContext,
  useContext,
  useLayoutEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from 'react';

/** The last inspected instrument publishes labels only. Cursor updates never invalidate the workspace. */
export interface Readout {
  title: string;
  status: string[];
  values: [string, string][];
  cursor?: string;
}
function createReadout() {
  const listeners = new Set<() => void>();
  const instruments = new Map<symbol, Readout>();
  let active: symbol | undefined;
  const notify = () => listeners.forEach((listener) => listener());
  return {
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    get() {
      return active ? instruments.get(active) : undefined;
    },
    write(key: symbol, info: Readout) {
      instruments.set(key, info);
      if (!active) active = key;
      if (active === key) notify();
    },
    point(key: symbol, cursor?: string) {
      const info = instruments.get(key);
      if (!info || (key === active && cursor === info.cursor)) return;
      active = key;
      instruments.set(key, {...info, cursor});
      notify();
    },
    remove(key: symbol) {
      instruments.delete(key);
      if (key !== active) return;
      active = instruments.keys().next().value;
      notify();
    },
  };
}

const ReadoutContext = createContext<ReturnType<typeof createReadout> | null>(null);
export function Instruments({children}: {children: ReactNode}) {
  const store = useMemo(createReadout, []);
  return <ReadoutContext.Provider value={store}>{children}</ReadoutContext.Provider>;
}
export function useInstrument(info: Readout | undefined) {
  const store = useContext(ReadoutContext);
  const key = useRef(Symbol()).current;
  useLayoutEffect(() => () => store?.remove(key), [key, store]);
  useLayoutEffect(() => {
    if (info) store?.write(key, info);
    else store?.remove(key);
  }, [key, store, info]);
  return (cursor?: string) => store?.point(key, cursor);
}
function empty() {
  return undefined;
}
function noop() {
  return empty;
}
export function useReadout() {
  const store = useContext(ReadoutContext);
  return useSyncExternalStore(store?.subscribe ?? noop, store?.get ?? empty, empty);
}
