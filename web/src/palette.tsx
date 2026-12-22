import {useEffect, useMemo, useState, Fragment} from 'react';
import {Search, type LucideIcon} from 'lucide-react';
import {destination} from './collection.tsx';
import {display, fileLink, files, includesAll, kinds, link, route, target} from './model.ts';
import {applicationPath} from './services.ts';
import {useMonitor} from './monitor.tsx';
import {useFilePage} from './file-page.ts';
import {useListEntrance} from './motion/hooks.ts';
import {Empty, Glyph, Modal, usePortal} from './ui.tsx';

type Hit = {
  title: string;
  info: string;
  kind: string;
  group?: string;
  url: string;
  action?: () => void;
  shortcut?: string;
  alias?: string;
};
const aliases: Record<string, string> = {
  overview: 'Overview',
  projects: 'Projects',
  experiments: 'Experiments',
  systems: 'Systems',
  simulations: 'Simulations',
  compare: 'Compare experiments',
  graph: 'Research Graph',
  outputs: 'Publications',
  storage: 'Storage',
  services: 'Services',
  settings: 'Settings',
};

function Highlight({text, query}: {text: string; query: string}) {
  if (!query) return text;
  const i = text.toLowerCase().indexOf(query);
  if (i < 0) return text;
  return (
    <>
      {text.slice(0, i)}
      <mark>{text.slice(i, i + query.length)}</mark>
      {text.slice(i + query.length)}
    </>
  );
}

function match(items: Hit[], query: string) {
  const rank = (hit: Hit) =>
    !query
      ? 0
      : [
            ...hit.info.toLowerCase().split(' / '),
            hit.title.toLowerCase(),
            hit.alias?.toLowerCase(),
          ].includes(query)
        ? 2
        : hit.title.toLowerCase().startsWith(query)
          ? 1
          : 0;
  const found = query
    ? items
        .filter((h) => includesAll(query, h.title, h.info, h.alias, h.kind, h.group))
        .sort((a, b) => rank(b) - rank(a))
    : items;
  // Keep exact matches first. Group the bounded result slice, not the full catalog.
  const groups = new Map<string, Hit[]>();
  for (const hit of found.slice(0, 60)) {
    const name = hit.group || display(kinds, hit.kind);
    if (!groups.has(name)) groups.set(name, []);
    groups.get(name)!.push(hit);
  }
  return {total: found.length, visible: [...groups.values()].flat()};
}

function Picker({
  close,
  items,
  text,
  setText,
  pending,
  error,
  title,
}: {
  close: () => void;
  items: Hit[];
  text: string;
  setText: (v: string) => void;
  pending?: boolean;
  error?: boolean;
  title: string;
}) {
  const q = text.trim().normalize('NFC').toLowerCase();
  const [index, setIndex] = useState(0);
  const {visible, total} = useMemo(() => match(items, q), [q, items]);
  const list = useListEntrance(q);
  const selected = Math.max(0, Math.min(index, visible.length - 1));
  useEffect(() => {
    document.getElementById('result-' + selected)?.scrollIntoView({block: 'nearest'});
  }, [selected, q]);
  function select(hit: Hit) {
    close();
    if (hit.action) hit.action();
    else location.hash = hit.url;
  }
  return (
    <Modal title={title} close={close} cls="search-box">
      <div className="row">
        <Search />
        <input
          type="search"
          aria-label={title}
          autoFocus
          role="combobox"
          aria-expanded="true"
          aria-autocomplete="list"
          aria-controls="matches"
          aria-activedescendant={visible.length ? 'result-' + selected : undefined}
          placeholder={
            title === '통합 검색'
              ? '프로젝트, 실험 ID, 결과물 또는 명령 검색'
              : '열린 탭에서 실험 찾기'
          }
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setIndex(0);
          }}
          onKeyDown={(e) => {
            if (
              e.nativeEvent.isComposing ||
              e.keyCode === 229 ||
              e.metaKey ||
              e.ctrlKey ||
              e.altKey
            )
              return;
            if (e.key === 'Enter' && visible[selected]) {
              e.preventDefault();
              select(visible[selected]);
            }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault();
              setIndex(
                Math.max(
                  0,
                  Math.min(visible.length - 1, selected + (e.key === 'ArrowDown' ? 1 : -1)),
                ),
              );
            }
          }}
        />
        <button
          className="quiet"
          aria-label="검색 닫기"
          title="검색 닫기 (Esc)"
          onClick={close}
        >
          <kbd>Esc</kbd>
        </button>
      </div>
      {error && (
        <p role="alert" className="hint">
          결과물 검색에 실패했습니다. 연결을 확인하고 다시 검색하세요.
        </p>
      )}
      <div
        className="hits"
        ref={list}
        id="matches"
        role="listbox"
        aria-label={title + ' 결과'}
      >
        {visible.map((h, i) => {
          const group = h.group || display(kinds, h.kind);
          const previous = visible[i - 1];
          return (
            <Fragment key={h.kind + ':' + h.url + ':' + i}>
              {(!previous || group !== (previous.group || display(kinds, previous.kind))) && (
                <div className="hit-group" role="presentation">
                  {group}
                </div>
              )}
              <a
                className="row"
                role="option"
                aria-selected={selected === i}
                tabIndex={-1}
                id={'result-' + i}
                href={h.action ? undefined : h.url}
                onClick={(e) => {
                  if (e.metaKey || e.ctrlKey) return;
                  e.preventDefault();
                  select(h);
                }}
                aria-current={selected === i ? 'true' : undefined}
              >
                <Glyph kind={h.kind} />
                <span className="clip">
                  <Highlight text={h.title} query={q} />
                  <small className="clip">
                    <Highlight text={h.info} query={q} />
                  </small>
                </span>
                {h.shortcut && <kbd>{h.shortcut}</kbd>}
              </a>
            </Fragment>
          );
        })}
      </div>
      {!visible.length && !error && (
        <Empty>
          {pending ? '결과물 확인 중…' : '일치하는 항목이 없습니다. 검색어를 줄여 보세요.'}
        </Empty>
      )}
      <footer className="row">
        <span>↑ ↓ 이동　↵ 열기　Esc 닫기</span>
        {total > visible.length && <span>상위 {visible.length}건 표시</span>}
      </footer>
    </Modal>
  );
}

function useRecent(links: string[], group: string) {
  const {catalog} = usePortal();
  return useMemo(
    () =>
      links.flatMap<Hit>((url) => {
        const {id, page, query} = route(url);
        if (page === 'projects') {
          const p = catalog.projects.find((p) => p.id === id);
          return p ? [{group, title: p.title, info: p.id, kind: 'project', url}] : [];
        }
        const e = catalog.experiments.find((e) => e.key === id);
        return e
          ? [
              {
                group,
                title: e.title,
                info: [e.project_id, e.experiment_id, query.get('run')]
                  .filter(Boolean)
                  .join(' / '),
                kind: 'experiment',
                url,
              },
            ]
          : [];
      }),
    [catalog, links, group],
  );
}
export function OpenPicker({links, close}: {links: string[]; close: () => void}) {
  const [text, setText] = useState('');
  const items = useRecent(links, '열린 실험');
  return <Picker title="열린 실험 검색" {...{items, text, setText, close}} />;
}

export function SearchBox({
  close,
  pages,
}: {
  close: () => void;
  pages: [string, string, LucideIcon][];
}) {
  const {catalog, recent, toggleFocus, showKeys} = usePortal();
  const {data} = useMonitor();
  const [text, setText] = useState('');
  const remote = useFilePage(catalog, text, '', '', 0, 40, true);
  const latest = useRecent(recent ?? [], '최근 열람');
  const commands: Hit[] = [
    {
      title: '집중 모드 전환',
      info: 'Focus Mode',
      kind: 'command',
      group: '명령',
      action: toggleFocus,
      shortcut: 'F',
      url: '',
    },
    {
      title: '단축키',
      info: 'Keyboard shortcuts',
      kind: 'command',
      group: '명령',
      action: showKeys,
      shortcut: '?',
      url: '',
    },
    ...pages.map(([page, title]) => ({
      title,
      info: aliases[page] ?? page,
      alias: page,
      kind: 'page',
      group: '화면',
      url: link(page),
    })),
  ];
  const index = useMemo<Hit[]>(
    () => [
      ...catalog.experiments.map((e) => ({
        title: e.title,
        info: e.project_id + ' / ' + e.experiment_id,
        kind: 'experiment',
        url: link('experiments', e.key),
      })),
      ...catalog.projects.map((p) => ({
        title: p.title,
        info: p.id,
        kind: 'project',
        url: link('projects', p.id),
      })),
      ...(catalog.collections || []).flatMap((c) =>
        c.entries.flatMap((e) =>
          e.views.map((v) => ({
            title: v.label,
            info: (e.key?.split('/').pop() || c.title) + ' / ' + e.title + ' / ' + v.type,
            kind: '분석',
            url: destination(c, e, v.id),
          })),
        ),
      ),
      ...catalog.experiments.flatMap((e) =>
        e.runs.map((r) => ({
          title: e.experiment_id + ' · ' + r.run_id,
          info: e.project_id + ' / ' + e.title,
          kind: 'run',
          url: link('experiments', e.key, {run: r.run_id}),
        })),
      ),
      ...catalog.graph.nodes
        .filter((n) => !['project', 'experiment', 'run'].includes(n.kind) && !n.artifact_id)
        .map((n) => ({
          title: n.label,
          info: display(kinds, n.kind),
          kind: n.kind,
          url: target(n, catalog),
        })),
    ],
    [catalog],
  );
  const docs = useMemo<Hit[]>(
    () =>
      (catalog.compact ? remote?.refs || [] : catalog.experiments.flatMap(files)).map(
        (r) => ({
          title: r.file.title,
          info: r.exp.experiment_id + ' / ' + r.file.path,
          kind: r.file.kind,
          group: '결과물',
          url: fileLink(r),
        }),
      ),
    [catalog, remote],
  );
  const items = text.trim()
    ? [
        ...commands,
        ...data.applications.map((a) => ({
          title: a.title,
          info: a.id,
          kind: a.kind,
          group: a.kind === 'system' ? '시스템' : '시뮬레이션',
          url: applicationPath(a),
        })),
        ...index,
        ...docs,
        ...data.services.map((s) => ({
          title: s.title,
          info: s.id,
          kind: 'service',
          group: '서비스',
          url: link('services', s.id),
        })),
      ]
    : [...latest, ...commands, ...index.slice(0, 6)];
  return (
    <Picker
      title="통합 검색"
      {...{items, text, setText, close}}
      error={remote?.error}
      pending={!!text.trim() && catalog.compact && !remote}
    />
  );
}
