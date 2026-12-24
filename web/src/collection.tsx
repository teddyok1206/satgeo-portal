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

import {ListFilter, Star} from 'lucide-react';
import {Modal} from './ui.tsx';
import {useInstrument} from './readout.tsx';
import {moveFocus} from './keys.tsx';
import {
  category,
  referencedOwner,
  panelSession,
  entryHistory,
  tabRevision,
  type Collection,
  type Entry,
  type StudyView,
} from './analysis-index.ts';
import {recall, remember} from './preferences.ts';
export type {Collection, Entry} from './analysis-index.ts';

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
      session: ReturnType<typeof panelSession>;
      report?: (rows: [string, string][]) => void;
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
  const {route, updateQuery, catalog} = usePortal();
  const scope = standalone ? '' : catalog.workspace || 'session';
  const pin = tabRevision(collection, entry, view, catalog.snapshot_at || catalog.indexed_at);
  const readonlyState = new URLSearchParams(standalone ? '' : route.query.get('state') || '');
  const owner = referencedOwner(collection, entry, view);
  const values: [string, string][] = [
    ['자료 범위', owner ? '다른 실험에서 참조' : entry.key ? '실험 공통' : '공통 자료'],
    ...(owner ? [['원본 실험', owner] as [string, string]] : []),
    ['유형', category(view)],
  ];
  for (const [key, label] of [
    ['date', '관측일'],
    ['layer', '레이어'],
    ['method', '방법'],
    ['position', '위치 기준'],
    ['time', '시각'],
  ]) {
    const value = readonlyState.get(key);
    if (value) values.push([label, value]);
  }
  const [measure, setMeasure] = useState<[string, string][]>([]);
  const point = useInstrument({
    title: view.label,
    status: [
      ...(readonlyState.has('date') ? [readonlyState.get('date')!] : []),
      category(view),
    ],
    values: values.concat(measure),
  });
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
    const session = panelSession(scope, pin, signal, root);
    let timer: number | undefined;
    let previous = '';
    setMeasure([]);
    function report(rows: [string, string][]) {
      if (signal.aborted || !Array.isArray(rows)) return;
      const items = rows
        .slice(0, 20)
        .filter(
          (row) =>
            Array.isArray(row) &&
            row.length === 2 &&
            row.every((v) => typeof v === 'string' && v.length <= 1024),
        );
      const serialized = JSON.stringify(items);
      if (previous === serialized) return;
      previous = serialized;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (!signal.aborted) setMeasure(items);
      }, 90);
    }
    function replace(query: string) {
      if (standalone || signal.aborted || query.length > 4096 || local.current === query)
        return;
      const {route: current, updateQuery: replaceRoute} = latest.current;
      local.current = query;
      remember(scope, 'native-query', pin, query);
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
        session,
        report,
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
      window.clearTimeout(timer);
      controller.abort();
      for (const video of root.querySelectorAll('video')) {
        video.pause();
        video.removeAttribute('src');
        video.load();
      }
      root.replaceChildren();
    };
  }, [collection, entry, view, standalone, request, pin, scope]);
  return (
    <>
      {owner && (
        <a
          className="hint"
          href={link('experiments', owner, {
            tab: 'results',
            scope: 'common',
            artifact: view.artifact,
          })}
        >
          원본 실험 · {owner}
        </a>
      )}
      {error && (
        <p role="alert" className="observation-note">
          등록된 분석 모듈 또는 자료를 확인하세요. 다른 탭은 계속 사용할 수 있습니다.
        </p>
      )}
      <div
        onPointerEnter={() => point()}
        data-native-panel=""
        data-scientific=""
        data-renderer={view.type}
        ref={ref}
      />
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

type AnalysisProps = {collection: Collection; entry: Entry};
export function Analysis(props: AnalysisProps) {
  const {catalog} = usePortal();
  return (
    <AnalysisContent
      key={JSON.stringify([
        props.collection.id,
        props.collection.version,
        props.entry.id,
        catalog.snapshot_at || catalog.indexed_at,
      ])}
      {...props}
    />
  );
}

function AnalysisContent({collection, entry}: AnalysisProps) {
  const {route, catalog} = usePortal();
  const scope = catalog.workspace || 'session';
  const stamp = catalog.snapshot_at || catalog.indexed_at;
  const key = JSON.stringify([collection.id, collection.version, entry.id, stamp]);
  const [expanded, setExpanded] = useState(false);
  const [menu, setMenu] = useState(false);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('');
  const [bookmarks, setBookmarks] = useState(() => entryHistory(scope, key, entry));
  const active = route.query.get('view') || entry.views[0].id;
  const view = entry.views.find((v) => v.id === active);
  const favorite = bookmarks.star.includes(active);
  useEffect(() => {
    if (view)
      setBookmarks((old) => ({
        ...old,
        recent: [view.id, ...old.recent.filter((i) => i !== view.id)].slice(0, 10),
      }));
  }, [view]);
  useEffect(() => remember(scope, 'analysis', key, bookmarks), [scope, key, bookmarks]);
  const tabs = entry.views.filter(
    (v) =>
      (!filter || category(v) === filter) &&
      includesAll(query, v.label, v.type, v.id, v.src, category(v)),
  );
  const categories = [...new Set(entry.views.map(category))];
  const group = (ids: string[]) => ids.flatMap((id) => tabs.filter((v) => v.id === id));
  function toggleFavorite() {
    setBookmarks((old) => ({
      ...old,
      star: favorite ? old.star.filter((i) => i !== active) : [active, ...old.star],
    }));
  }
  const nav = useRef<HTMLElement>(null);
  const position = tabs.findIndex((x) => x.id === active);
  const url = (id: string) => {
    const item = entry.views.find((v) => v.id === id);
    const query =
      id === active
        ? route.query.get('state')
        : item && recall(scope, 'native-query', tabRevision(collection, entry, item, stamp));
    return change(route, {
      tab: 'analysis',
      view: id,
      state: typeof query === 'string' ? query : undefined,
    });
  };
  const step = (offset: number) => {
    const item = tabs[position + offset];
    if (item) location.hash = url(item.id);
  };
  useLayoutEffect(() => {
    const list = nav.current;
    if (!list) return;
    function reveal() {
      const el = list?.querySelector<HTMLElement>('[aria-current=page]');
      if (
        el &&
        list &&
        (el.offsetLeft < list.scrollLeft ||
          el.offsetLeft + el.offsetWidth > list.scrollLeft + list.clientWidth)
      )
        list.scrollLeft = Math.max(0, el.offsetLeft - 12);
    }
    reveal();
    const observer = new ResizeObserver(reveal);
    observer.observe(list);
    return () => observer.disconnect();
  }, [active, query, expanded, filter]);
  function jumpList(title: string, items: StudyView[]) {
    if (!items.length) return null;
    return (
      <section>
        <h3>{title}</h3>
        {items.map((v) => (
          <a
            className="row"
            key={v.id}
            href={url(v.id)}
            aria-current={v.id === active ? 'page' : undefined}
            onClick={() => setMenu(false)}
          >
            <code>{entry.views.indexOf(v) + 1}</code>
            <span>{v.label}</span>
            <small>{category(v)}</small>
          </a>
        ))}
      </section>
    );
  }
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
          {categories.length > 1 && (
            <select
              className="type-filter"
              aria-label="분석 유형"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="">전체 유형</option>
              {categories.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          )}
          <label className="filter row">
            <Search />
            <input
              type="search"
              placeholder="이 실험의 탭·파일 검색"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (!e.nativeEvent.isComposing && e.key === 'Enter' && tabs[0])
                  location.hash = url(tabs[0].id);
              }}
            />
          </label>
          <small>
            {position < 0 ? '–' : position + 1} / {tabs.length}
          </small>
          <button
            aria-pressed={favorite}
            className="quiet"
            title="분석 즐겨찾기"
            aria-label="분석 즐겨찾기"
            disabled={!view}
            onClick={toggleFavorite}
          >
            <Star fill={favorite ? 'currentColor' : 'none'} />
          </button>
          <button
            title="전체 분석 목록"
            aria-label="전체 분석 목록"
            aria-haspopup="dialog"
            aria-expanded={menu}
            onClick={() => setMenu(true)}
          >
            <ListFilter />
          </button>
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
          onKeyDown={(e) => moveFocus(e, 'a')}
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
        {menu && (
          <Modal cls="analysis-picker" title="전체 분석 목록" close={() => setMenu(false)}>
            <header className="row">
              <h2>분석 보기</h2>
              <small>
                {tabs.length} / {entry.views.length}
              </small>
              <button className="quiet" onClick={() => setMenu(false)}>
                닫기
              </button>
            </header>
            <div className="filter row">
              <Search />
              <input
                type="search"
                aria-label="분석 목록 검색"
                autoFocus
                placeholder="보기 이름, 파일, 분석 유형"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            {filter && (
              <button className="quiet" onClick={() => setFilter('')}>
                유형 필터 해제 · {filter}
              </button>
            )}
            {jumpList('즐겨찾기', group(bookmarks.star))}
            {jumpList('최근 사용', group(bookmarks.recent).slice(0, 4))}
            {jumpList('등록 순서', tabs)}
            {!tabs.length && <p>선택한 유형이나 검색어와 일치하는 보기가 없습니다.</p>}
          </Modal>
        )}
        {position < 0 && view && (
          <div className="row filter-notice">
            현재 열린 보기는 필터 밖에 있습니다.
            <button
              onClick={() => {
                setQuery('');
                setFilter('');
              }}
            >
              필터 해제
            </button>
          </div>
        )}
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
