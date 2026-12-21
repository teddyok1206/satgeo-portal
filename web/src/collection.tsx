/** Native, revision-pinned research panels. No document, frame or viewer server. */
import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Minimize2,
  Search,
  FolderOpen,
} from 'lucide-react';
import {change, includesAll, link, type Catalog, type Route} from './model.ts';
import {Expandable, usePortal} from './ui.tsx';

interface StudyView {
  id: string;
  type: string;
  label: string;
  src: string;
  layer: string;
  artifact?: string;
}
export interface Entry {
  id: string;
  key?: string;
  title: string;
  description?: string;
  date?: string;
  views: StudyView[];
}
export interface Collection {
  id: string;
  version: string;
  title: string;
  entries: Entry[];
}
export function collectionFor(catalog: Catalog, key: string) {
  for (const collection of catalog.collections || []) {
    const entry = collection.entries.find((item) => item.key === key);
    if (entry) return {collection, entry};
  }
}
export function destination(c: Collection, e: Entry, view?: string, state?: string) {
  return link('experiments', e.key || '', {
    tab: 'analysis',
    view,
    state,
    collection: e.key ? undefined : c.id,
    entry: e.key ? undefined : e.id,
  });
}

interface Renderer {
  mount: (
    target: ShadowRoot,
    options: {
      signal: AbortSignal;
      view: StudyView;
      base: string;
      experiment: string;
      query: string;
      replace: (query: string) => void;
      link: (experiment: string, view: string, query: string) => string;
    },
  ) => void | Promise<void>;
}
interface Selection {
  collection: Collection;
  entry: Entry;
  view: StudyView;
}
function Mounted({
  collection,
  entry,
  view,
  standalone = false,
}: Selection & {standalone?: boolean}) {
  const ref = useRef<HTMLDivElement>(null);
  const {route, updateQuery} = usePortal();
  const latest = useRef({route, updateQuery});
  latest.current = {route, updateQuery};
  const [error, setError] = useState(false);
  // Changes emitted by the mounted renderer are already visible. Only explicit
  // navigation to another configuration should reconstruct expensive canvases.
  const state = standalone ? '' : route.query.get('state') || '';
  const local = useRef(state);
  const revision = useRef(0);
  if (state !== local.current) {
    local.current = state;
    revision.current++;
  }
  const request = revision.current;
  useLayoutEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    const host = ref.current!;
    const root = host.shadowRoot || host.attachShadow({mode: 'open'});
    const base = '/api/collections/' + encodeURIComponent(collection.id) + '/';
    setError(false);
    function replace(query: string) {
      if (standalone || signal.aborted || query.length > 4096 || local.current === query)
        return;
      const {route: current, updateQuery: replaceRoute} = latest.current;
      local.current = query;
      replaceRoute?.(
        change(current, {tab: 'analysis', view: view.id, state: query || undefined}),
      );
    }
    function destinationFor(id: string, tab: string, query: string) {
      const target = collection.entries.find((x) => x.id === id);
      if (!target) return link('experiments');
      return destination(collection, target, tab, query);
    }
    async function mount() {
      const code: Renderer = await import(base + 'renderer.mjs?v=' + collection.version);
      if (signal.aborted) return;
      await code.mount(root, {
        signal,
        view,
        base: location.origin + base + 'data-root/',
        experiment: entry.id,
        query: local.current,
        replace,
        link: destinationFor,
      });
    }
    mount().catch(() => {
      if (!signal.aborted) setError(true);
    });
    return () => {
      controller.abort();
      for (const video of root.querySelectorAll('video')) {
        video.pause();
        video.removeAttribute('src');
        video.load();
      }
      root.replaceChildren();
    };
  }, [collection, entry, view, standalone, request]);
  return (
    <>
      {error && (
        <p role="alert" className="observation-note">
          등록된 분석 모듈 또는 자료를 확인하세요. 다른 탭은 계속 사용할 수 있습니다.
        </p>
      )}
      <div data-native-panel="" data-scientific="" data-renderer={view.type} ref={ref} />
    </>
  );
}

/** A registered module can also put an individual panel in a composed dashboard. */
export function CollectionPanel({config}: {config: Record<string, unknown>}) {
  const {catalog} = usePortal();
  const collection = catalog.collections?.find((c) => c.id === config.collection);
  const entry = collection?.entries.find((item) => item.id === config.entry);
  const view = entry?.views.find((item) => item.id === config.view);
  if (!collection || !entry || !view)
    return <p role="status">로컬 프로필에서 승인된 보기와 일치하지 않습니다.</p>;
  return <Mounted key={view.id} {...{collection, entry, view}} standalone />;
}

export function CollectionLinks() {
  const {catalog} = usePortal();
  return (
    <>
      {catalog.collections?.map((c) => (
        <div className="collection-links row wrap" key={c.id}>
          <FolderOpen />
          <a href={destination(c, c.entries[0])}>{c.title} 분석 열기</a>
          {c.entries
            .filter((e) => !e.key)
            .map((e) => (
              <a key={e.id} href={destination(c, e)}>
                {e.title}
              </a>
            ))}
        </div>
      ))}
    </>
  );
}

export function SharedEntry({route, catalog}: {route: Route; catalog: Catalog}) {
  const collection = catalog.collections?.find((c) => c.id === route.query.get('collection'));
  const entry = collection?.entries.find((e) => !e.key && e.id === route.query.get('entry'));
  if (!collection || !entry)
    return <a href={link('experiments')}>등록된 실험 목록으로 돌아가기</a>;
  return (
    <>
      <div className="row">
        <a href={link('experiments')}>실험</a> / {collection.title} · 공통 자료
      </div>
      <h1>{entry.title}</h1>
      <Analysis key={entry.id} {...{entry, collection}} />
    </>
  );
}

export function Analysis({collection, entry}: {collection: Collection; entry: Entry}) {
  const {route} = usePortal();
  const [expanded, setExpanded] = useState(false);
  const [query, setQuery] = useState('');
  const active = route.query.get('view') || entry.views[0].id;
  const view = entry.views.find((v) => v.id === active);
  const tabs = entry.views.filter((v) => includesAll(query, v.label, v.type, v.id, v.src));
  const nav = useRef<HTMLElement>(null);
  const position = tabs.findIndex((x) => x.id === active);
  const url = (id: string) => change(route, {tab: 'analysis', view: id, state: undefined});
  const step = (offset: number) => {
    const item = tabs[position + offset];
    if (item) location.hash = url(item.id);
  };
  useEffect(() => {
    const el = nav.current?.querySelector<HTMLElement>('[aria-current=page]');
    const list = nav.current;
    if (
      el &&
      list &&
      (el.offsetLeft < list.scrollLeft ||
        el.offsetLeft + el.offsetWidth > list.scrollLeft + list.clientWidth)
    ) {
      list.scrollLeft = el.offsetLeft - 16;
    }
  }, [active, query, expanded]);
  return (
    <Expandable
      expanded={expanded}
      cls="analysis-expanded"
      title={entry.title}
      close={() => setExpanded(false)}
    >
      <div className="analysis" data-collection={collection.id}>
        <div className="analysis-bar row wrap">
          <select
            aria-label="분석 항목"
            value={entry.id}
            onChange={(event) => {
              const item = collection.entries.find((e) => e.id === event.target.value);
              if (item) location.hash = destination(collection, item);
            }}
          >
            {collection.entries.map((e) => (
              <option key={e.id} value={e.id}>
                {e.key && e.title.startsWith(e.key.split('/').pop()!)
                  ? e.title
                  : (e.key?.split('/').pop() || '공통') + ' · ' + e.title}
              </option>
            ))}
          </select>
          <label className="filter row">
            <Search />
            <input
              type="search"
              placeholder="이 실험의 탭·파일 검색"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && tabs[0]) location.hash = url(tabs[0].id);
              }}
            />
          </label>
          <small>
            {position < 0 ? '–' : position + 1} / {tabs.length}
          </small>
          <button title="이전 보기" disabled={position <= 0} onClick={() => step(-1)}>
            <ChevronLeft />
          </button>
          <button
            title="다음 보기"
            disabled={position >= tabs.length - 1}
            onClick={() => step(1)}
          >
            <ChevronRight />
          </button>
          <button
            title={expanded ? '작업 영역 복귀' : '분석 최대화'}
            data-analysis-expand=""
            onClick={() => setExpanded(!expanded)}
          >
            {expanded ? <Minimize2 /> : <Maximize2 />}
          </button>
        </div>
        <nav
          ref={nav}
          className="analysis-tabs"
          aria-label="분석 보기"
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
              // A second arrow can arrive before the previous hashchange reaches React.
              const links = Array.from(e.currentTarget.querySelectorAll('a'));
              const focused = links.findIndex((anchor) => anchor === e.target);
              const next =
                (focused < 0 ? position : focused) + (e.key === 'ArrowLeft' ? -1 : 1);
              if (tabs[next]) {
                e.preventDefault();
                location.hash = url(tabs[next].id);
                links[next]?.focus();
              }
            }
          }}
        >
          {tabs.map((item) => (
            <a
              key={item.id}
              title={item.label}
              data-analysis-view={item.id}
              href={url(item.id)}
              aria-current={item.id === active ? 'page' : undefined}
            >
              {item.label}
            </a>
          ))}
          {!tabs.length && <small>일치하는 보기가 없습니다.</small>}
        </nav>
        {!view ? (
          <p>
            등록되지 않은 보기입니다. <a href={url(entry.views[0].id)}>첫 탭 열기</a>
          </p>
        ) : (
          <>
            <details className="analysis-origin">
              <summary>
                {entry.key ? '실험 공통' : '공통 자료'} · {view.label}{' '}
                <span>{view.type}</span>
              </summary>
              <p>{entry.description}</p>
              <p>
                {entry.date} · {collection.title} · {entry.id} / {view.id} ·{' '}
                {collection.version}
              </p>
              <code className="filepath">{view.src}</code>
              {view.artifact && (
                <a
                  href={change(route, {
                    tab: 'results',
                    artifact: view.artifact,
                    scope: 'common',
                    kind: undefined,
                    view: undefined,
                    state: undefined,
                  })}
                >
                  결과물에서 보기
                </a>
              )}
            </details>
            <Mounted key={entry.id + '/' + view.id} {...{collection, entry, view}} />
          </>
        )}
      </div>
    </Expandable>
  );
}
