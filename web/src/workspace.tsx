import {useLayoutEffect, useEffect, useRef, useState, type ReactNode} from 'react';
import {OpenPicker} from './palette.tsx';
import {moveFocus} from './keys.tsx';
import {Star, X, ListFilter} from 'lucide-react';
import {
  link,
  route,
  type Catalog,
  type Choice,
  type Experiment,
  type Route,
} from './model.ts';
import {useMotion} from './motion/provider.tsx';
import {play, reordered} from './motion/transitions.ts';
import {resizeTab, shiftTab} from './motion/presets.ts';
import {times} from './motion/tokens.ts';

/** Avoid flashing a busy indicator on fast local responses. Never delay real content. */
function Opening() {
  const [pending, setPending] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setPending(true), times.fast);
    return () => window.clearTimeout(timer);
  }, []);
  if (!pending) return null;
  return (
    <div className="opening" role="status">
      <svg viewBox="0 0 88 64" fill="none" stroke="currentColor" aria-hidden="true">
        <circle cx="44" cy="32" r="21" strokeWidth="2" />
        <path d="M24 39 36 21 45 34 51 25 64 43" strokeWidth="2" strokeLinejoin="round" />
        <path
          className="orbit"
          pathLength="1"
          d="M28 25C-21 67 29 62 67 24Q95 0 65 10"
          strokeWidth="1.4"
        />
        <circle cx="65" cy="10" r="2.2" fill="currentColor" />
      </svg>
      <strong>SATGEO</strong>
      <span>연구 색인을 여는 중…</span>
    </div>
  );
}

type IndexState = {
  enabled: boolean;
  state: string;
  indexed_at: string;
  error?: string;
};
type Changes = {
  indexed?: IndexState;
  pending: boolean;
  disconnected: boolean;
  apply: () => void;
  refresh: () => void;
};

/** Keep the last valid snapshot visible if the local server stops. */
export function WorkspaceSource({
  children,
}: {
  children: (catalog: Catalog, change: Changes) => ReactNode;
}) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [indexed, setIndexed] = useState<IndexState>();
  const [offline, setOffline] = useState(false);
  const [pending, setPending] = useState(false);
  const reload = useRef(() => {});
  useEffect(() => {
    let live = true,
      reading = false;
    let pollTimer: number;
    const controller = new AbortController();
    let stamp = '';
    async function load() {
      if (reading) return;
      reading = true;
      try {
        const response = await fetch('/api/catalog', {
          cache: 'no-store',
          headers: {'X-Portal-Mode': 'summary'},
          signal: controller.signal,
        });
        if (!response.ok) throw Error();
        const data: Catalog = await response.json();
        data.workspace = response.headers.get('X-Portal-Workspace') || 'isolated';
        if (!live) return;
        if (data.compact) {
          // Keep compact payloads compatible with the same explorer and selector components.
          for (const e of data.experiments) {
            for (const r of [e, ...e.runs])
              Object.assign(r, {
                artifacts: [],
                parameters: {},
                configuration: {},
                metrics: {},
              });
            e.parent_experiments = [];
          }
        }
        stamp = data.indexed_at;
        setCatalog(data);
        setPending(false);
        setOffline(false);
      } catch {
        if (live) setOffline(true);
      } finally {
        reading = false;
      }
    }
    async function poll() {
      if (!live) return;
      try {
        if (!document.hidden && !reading) {
          const r = await fetch('/api/index', {signal: controller.signal});
          if (!r.ok) throw Error();
          const info: IndexState = await r.json();
          if (!live) return;
          setIndexed((prev) =>
            prev?.indexed_at === info.indexed_at &&
            prev?.state === info.state &&
            prev?.error === info.error
              ? prev
              : info,
          );
          setOffline(false);
          if (stamp !== info.indexed_at) {
            const v = route(location.hash);
            const working =
              v.page === 'compare' ||
              (v.page === 'experiments' &&
                (v.id || v.query.has('entry')) &&
                (v.query.has('tab') ||
                  !!document.querySelector(
                    'dialog[open], [data-native-panel], .view-panels',
                  )));
            if (working && stamp) setPending(true);
            else await load();
          }
        }
      } catch {
        if (live) setOffline(true);
      } finally {
        if (live) pollTimer = window.setTimeout(poll, 3000);
      }
    }
    reload.current = () => void load();
    void load().then(poll);
    return () => {
      live = false;
      window.clearTimeout(pollTimer);
      controller.abort();
    };
  }, []);
  async function refresh() {
    try {
      const r = await fetch('/api/index/refresh', {
        method: 'POST',
        headers: {'X-Portal-Refresh': '1'},
      });
      if (!r.ok) throw Error();
      setIndexed((prev) => (prev ? {...prev, state: 'pending'} : prev));
    } catch {
      setOffline(true);
    }
  }
  if (!catalog)
    return offline ? (
      <div className="empty">
        색인을 열지 못했습니다. 포털 실행 상태를 확인하세요.{' '}
        <button onClick={() => reload.current()}>다시 시도</button>
      </div>
    ) : (
      <Opening />
    );
  return children(catalog, {
    indexed,
    pending,
    disconnected: offline,
    apply: () => reload.current(),
    refresh,
  });
}

export function IndexNotice({change}: {change: Changes}) {
  const {indexed, pending, disconnected, apply} = change;
  if (disconnected)
    return (
      <button className="notice" onClick={apply}>
        연결 실패 · 재시도
      </button>
    );
  if (pending)
    return (
      <button className="notice" data-refresh-ready="" onClick={apply}>
        새 결과 반영
      </button>
    );
  if (indexed?.error)
    return (
      <span className="notice" title={indexed.error}>
        색인 오류
      </span>
    );
  if (indexed && ['pending', 'indexing'].includes(indexed.state))
    return <span className="notice">색인 중…</span>;
  return null;
}
export type {Changes};

export function useSection(catalog: Catalog, view: Route, checked: Choice[]) {
  const [active, setActive] = useState<{url: string; source: Catalog; data?: Catalog}>();
  const params = new URLSearchParams({page: view.page});
  if (view.page === 'experiments' && view.id) params.append('keys', view.id);
  if (view.page === 'compare') {
    for (const [i, k] of ['a', 'b'].entries()) {
      const id = view.query.get(k) || checked[i]?.key;
      if (id) params.append('keys', id);
    }
  }
  const url = '/api/section?' + params;
  useEffect(() => {
    if (!catalog.compact) {
      setActive({source: catalog, url, data: catalog});
      return;
    }
    const abort = new AbortController();
    fetch(url, {signal: abort.signal})
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((data) => {
        if (abort.signal.aborted) return;
        if (data.indexed_at !== catalog.indexed_at) throw Error();
        const entries = new Map<string, Experiment>(
          (data.experiments || []).map((e: Experiment) => [e.key, e]),
        );
        const experiments = catalog.experiments.map((e) => entries.get(e.key) || e);
        setActive({source: catalog, url, data: {...catalog, ...data, experiments}});
      })
      .catch(() => {
        if (!abort.signal.aborted) setActive({source: catalog, url});
      });
    return () => abort.abort();
  }, [url, catalog]);
  if (!catalog.compact) return {catalog};
  // Retain the complete previous section while its replacement is in flight.
  // Never merge a fresh summary with an older detail or cross workspace boundaries.
  if (active?.url === url && active.data && active.source.workspace === catalog.workspace)
    return {catalog: active.data};
  if (active?.source !== catalog || active?.url !== url) return {catalog, loading: true};
  return active.data ? {catalog: active.data} : {catalog, error: true};
}

function stored(key: string): string[] {
  try {
    const data = JSON.parse(localStorage.getItem(key) || '[]');
    if (Array.isArray(data))
      return data
        .filter((x) => typeof x === 'string' && /^#\/(experiments|projects)\//.test(x))
        .slice(0, 40);
  } catch {
    /* Private windows may not allow local storage. */
  }
  return [];
}

export function useLinks(scope: string, name: string) {
  const key = 'satgeo.' + scope + '.' + name;
  const [items, set] = useState(() => stored(key));
  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(items));
    } catch {
      /* In-memory navigation is still available. */
    }
  }, [key, items]);
  return [items, set] as const;
}

export function TabsBar({
  scope,
  hash,
  current,
  toggle,
  starred,
  catalog,
}: {
  scope: string;
  hash: string;
  current?: Experiment;
  toggle: () => void;
  starred: boolean;
  catalog: Catalog;
}) {
  const [picking, setPicking] = useState(false);
  const [overflow, setOverflow] = useState(false);
  const [tabs, setTabs] = useLinks(scope, 'open');
  useEffect(() => {
    if (!current) return;
    setTabs((old) => {
      const match = old.findIndex((h) => route(h).id === current.key);
      if (match !== -1) return old.map((h, i) => (i === match ? hash : h));
      return [...old.slice(-23), hash];
    });
  }, [current, hash, setTabs]);
  const keys = new Set(catalog.experiments.map((e) => e.key));
  const valid = tabs.filter((h) => keys.has(route(h).id));
  const motion = useMotion();
  const strip = useRef<HTMLElement>(null);
  const prior = useRef<Map<string, number>>(new Map());
  const dragging = useRef<{id: string; over: string} | null>(null);
  const closing = useRef(new Set<string>());
  const signature = JSON.stringify(valid);
  const opened = useRef(valid);
  useLayoutEffect(() => {
    opened.current = valid;
  }, [signature]);
  useLayoutEffect(() => {
    const row = strip.current;
    if (!row) {
      prior.current = new Map(valid.map((h) => [route(h).id, 0]));
      return;
    }
    const items = Array.from(row.querySelectorAll<HTMLElement>('[data-tab-id]'));
    const previous = prior.current;
    const positions = new Map(items.map((el) => [el.dataset.tabId!, el.offsetLeft]));
    prior.current = positions;
    const selected = row.querySelector<HTMLElement>('[data-selected=true]');
    function reveal() {
      if (
        !row ||
        !selected ||
        !selected.isConnected ||
        dragging.current ||
        selected.dataset.selected !== 'true'
      )
        return;
      const left = selected.offsetLeft;
      const end = left + selected.offsetWidth + (row.lastElementChild?.clientWidth || 0);
      if (left < row.scrollLeft) row.scrollLeft = left;
      else if (end > row.scrollLeft + row.clientWidth) row.scrollLeft = end - row.clientWidth;
    }
    function resize() {
      if (!row?.clientWidth) return;
      setOverflow(row.scrollWidth > row.clientWidth + 1);
      reveal();
    }
    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(row);
    resize();
    for (const el of items) {
      const id = el.dataset.tabId!;
      const before = previous.get(id);
      const delta = (before ?? el.offsetLeft) - el.offsetLeft;
      if (closing.current.has(id)) continue;
      if (before === undefined && id === current?.key)
        play(el, resizeTab(el.offsetWidth, true), motion)?.finished.then(reveal, reveal);
      else if (before && delta && previous.size === positions.size)
        play(el, shiftTab(delta), motion);
    }
    return () => resizeObserver.disconnect();
  }, [signature, current?.key, motion]);
  function move(id: string, by: number) {
    if (closing.current.size) return;
    setTabs((old) => {
      const from = old.findIndex((h) => route(h).id === id);
      return reordered(old, from, from + by);
    });
  }
  function close(tab: HTMLElement, id: string) {
    if (closing.current.has(id)) return;
    closing.current.add(id);
    const animation = play(tab, resizeTab(tab.offsetWidth, false), motion);
    const finish = () => {
      closing.current.delete(id);
      const remaining = opened.current.filter((h) => !closing.current.has(route(h).id));
      opened.current = opened.current.filter((h) => route(h).id !== id);
      const i = remaining.findIndex((h) => route(h).id === id);
      setTabs((old) => old.filter((t) => route(t).id !== id));
      const view = route(location.hash);
      if (i >= 0 && view.page === 'experiments' && view.id === id)
        location.hash = remaining[i + 1] || remaining[i - 1] || link('experiments');
    };
    if (animation) animation.finished.then(finish, finish);
    else finish();
  }
  if (!valid.length || !current) return null;
  return (
    <div className="tab-shelf">
      <nav
        ref={strip}
        onKeyDown={(e) => moveFocus(e, '[data-tab-id] a')}
        className="open-tabs row"
        aria-label="열린 실험"
      >
        {valid.map((h) => {
          const item = route(h),
            active = item.id === current.key;
          return (
            <div
              className="row"
              key={item.id}
              data-tab-id={item.id}
              data-selected={active}
              draggable
              onDragStart={(event) => {
                dragging.current = {id: item.id, over: item.id};
                event.dataTransfer.effectAllowed = 'move';
                event.dataTransfer.setData('text/plain', item.id);
              }}
              onDragOver={(event) => {
                const drag = dragging.current;
                if (!drag) return;
                event.preventDefault();
                if (drag.over === item.id || item.id === drag.id) return;
                drag.over = item.id;
                const ids = tabs.map((t) => route(t).id);
                move(drag.id, ids.indexOf(item.id) - ids.indexOf(drag.id));
              }}
              onDrop={(event) => {
                event.preventDefault();
                dragging.current = null;
              }}
              onDragEnd={() => {
                dragging.current = null;
              }}
              onKeyDown={(e) => {
                if (e.nativeEvent.isComposing || e.ctrlKey || e.metaKey) return;
                if (e.key === 'Delete') {
                  e.preventDefault();
                  close(e.currentTarget, item.id);
                }
                if (e.altKey && ['ArrowLeft', 'ArrowRight'].includes(e.key)) {
                  e.preventDefault();
                  move(item.id, e.key === 'ArrowLeft' ? -1 : 1);
                }
              }}
            >
              <a
                href={h}
                draggable={false}
                title={item.id + ' · 방향키로 이동 · ⌥ ← / → 순서 변경 · Delete 닫기'}
                aria-current={active ? 'page' : undefined}
              >
                {item.id.split('/').at(-1)}
                {item.query.get('run') && ' · ' + item.query.get('run')}
              </a>
              <button
                className="quiet"
                aria-label={item.id + ' 닫기'}
                onClick={(e) => close(e.currentTarget.parentElement!, item.id)}
              >
                <X />
              </button>
            </div>
          );
        })}
        <button
          className="quiet"
          title="즐겨찾기"
          aria-label="즐겨찾기"
          aria-pressed={starred}
          onClick={toggle}
        >
          <Star fill={starred ? 'currentColor' : 'none'} />
        </button>
      </nav>
      {(valid.length > 1 || overflow) && (
        <button
          className="open-switch quiet"
          aria-label="열린 실험 검색"
          title="열린 실험 검색"
          aria-haspopup="dialog"
          aria-expanded={picking}
          onClick={() => setPicking(true)}
        >
          <ListFilter />
          {valid.length}
        </button>
      )}
      {picking && <OpenPicker links={valid} close={() => setPicking(false)} />}
    </div>
  );
}
