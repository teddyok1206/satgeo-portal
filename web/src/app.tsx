import {experimentQuery} from './columns.ts';
import {defaultSize, minimum, maximum, selectedChoices, type Side} from './panes.ts';
import {usePanes} from './use-layout.ts';
import {ShortcutHelp, useCommands} from './keys.tsx';
import {Instruments, useReadout} from './readout.tsx';
import {readPreference, savePreference} from './preferences.ts';
import {SearchBox} from './palette.tsx';
import {collectionFor} from './collection.tsx';
import {type CSSProperties, useEffect, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {
  Star,
  Maximize2,
  Minimize2,
  Router,
  Waypoints,
  Activity,
  Settings2,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Clock3,
  Folder,
  FolderOpen,
  FlaskConical,
  GitCompareArrows,
  HardDrive,
  LayoutDashboard,
  Keyboard,
  Network,
  PanelLeft,
  PanelRight,
  RefreshCw,
  Search,
  ShieldCheck,
  type LucideIcon,
} from 'lucide-react';
import {
  browserFiles,
  bytes,
  date,
  display,
  kinds,
  link,
  neighbors,
  result,
  treeState,
  provenance,
  route,
  selectRun,
  type Catalog,
  type Choice,
  type Experiment,
  type Project,
  type Route,
} from './model.ts';
import {
  Context,
  DeviceList,
  Empty,
  Facts,
  GraphLink,
  Relations,
  Section,
  Status,
  usePortal,
} from './ui.tsx';
import {Detail, Experiments, Outputs, Overview, ProjectPage} from './research.tsx';
import {Compare} from './compare.tsx';
import {Graph} from './graph.tsx';
import {StoragePage} from './storage.tsx';
import {MonitorProvider, useMonitor} from './monitor.tsx';
import {Applications, Services, Settings, StatusLinks} from './applications.tsx';
import {
  IndexNotice,
  TabsBar,
  useLinks,
  useSection,
  WorkspaceSource,
  type Changes,
} from './workspace.tsx';
import {MotionProvider} from './motion/provider.tsx';
import {useIndicator, useWorkspaceScroll, useArrivals} from './motion/hooks.ts';
import './styles.css';
import './motion.css';
import './graph-motion.css';
import './viewer-motion.css';
import './status-motion.css';
import './collection.css';
import './science/science.css';

const pages: [string, string, LucideIcon][] = [
  ['overview', '연구 개요', LayoutDashboard],
  ['experiments', '실험', FlaskConical],
  ['systems', '시스템', Router],
  ['simulations', '시뮬레이션', Waypoints],
  ['projects', '프로젝트', Folder],
  ['compare', '실험 비교', GitCompareArrows],
  ['graph', '연구 그래프', Network],
  ['outputs', '연구 성과', BookOpen],
  ['storage', '저장공간', HardDrive],
  ['services', '서비스', Activity],
  ['settings', '설정', Settings2],
];
const label = (id: string) =>
  id === 'publications'
    ? '연구 성과'
    : pages.find(([page]) => id === page)?.[1] || '연구 개요';
const overview = {page: 'overview', id: '', query: new URLSearchParams()};
interface Active {
  exp?: Experiment;
  project?: Project;
}
function current(view: Route, catalog: Catalog): Active {
  const exp =
    view.page === 'experiments'
      ? catalog.experiments.find((e) => e.key === view.id)
      : undefined;
  const id = exp?.project_id || (view.page === 'projects' ? view.id : undefined);
  return {exp, project: catalog.projects.find((p) => p.id === id)};
}
function Explorer({
  project,
  exp,
  openSearch,
  recent,
  favorites,
}: {favorites: string[]; openSearch: () => void; recent: string[]} & Active) {
  const {catalog, route: view, checked} = usePortal();
  const indicator = useIndicator(view.page);
  const [expanded, setExpanded] = useState('');
  return (
    <>
      <a className="brand row" href="#/overview">
        <img src="/assets/mark.svg" alt="" />
        <span>
          SATGEO<small>Research Portal</small>
        </span>
      </a>
      <button className="find" onClick={openSearch}>
        <Search />
        통합 검색<kbd>⌘ K</kbd>
      </button>
      <nav className="nav" ref={indicator} aria-label="주 메뉴">
        {pages.map(([id, name, Icon]) => (
          <a
            href={link(id)}
            onClick={(event) => {
              if (
                id !== 'experiments' ||
                event.metaKey ||
                event.ctrlKey ||
                event.altKey ||
                event.shiftKey ||
                (view.page === 'experiments' && !view.id && !view.query.has('collection'))
              )
                return;
              const saved = experimentQuery(
                readPreference(catalog.workspace || 'session', 'catalog-query'),
              );
              if (saved) {
                event.preventDefault();
                location.hash = link(id) + '?' + saved;
              }
            }}
            key={id}
            data-group={
              ['experiments', 'projects', 'storage', 'settings'].includes(id) ? '' : undefined
            }
            aria-current={
              (view.page === 'publications' ? 'outputs' : view.page) === id
                ? 'page'
                : undefined
            }
          >
            <Icon />
            {name}
            {id === 'compare' && checked.length > 0 && <small>{checked.length}</small>}
          </a>
        ))}
      </nav>
      {recent.length > 0 && (
        <>
          <h3 className="eyebrow">최근 열람</h3>
          <nav aria-label="최근 열람" className="recent">
            {recent.map((hash) => {
              const v = route(hash);
              const {exp, project} = current(v, catalog);
              return (
                <a className="row" key={hash} href={hash}>
                  <Clock3 />
                  <span className="clip">
                    {exp?.experiment_id || project?.id || label(v.page)} {v.query.get('run')}
                  </span>
                </a>
              );
            })}
          </nav>
        </>
      )}
      {favorites.length > 0 && (
        <>
          <h3 className="eyebrow">즐겨찾기</h3>
          <nav className="recent" aria-label="즐겨찾기">
            {favorites.map((h) => (
              <a href={h} key={h} className="row">
                <Star />
                <span className="clip">{route(h).id}</span>
              </a>
            ))}
          </nav>
        </>
      )}
      <h3 className="eyebrow">Explorer</h3>
      <nav aria-label="연구 탐색기" className="explorer">
        {catalog.projects.map((p) => {
          const open = expanded === p.id;
          const experiments = catalog.experiments.filter((e) => e.project_id === p.id);
          return (
            <div key={p.id}>
              <div className={'row ' + (p === project ? 'selected' : '')}>
                <button
                  className="quiet"
                  disabled={!experiments.length}
                  aria-expanded={open}
                  aria-label={p.id + ' 실험 펼치기'}
                  onClick={() => setExpanded(open ? '' : p.id)}
                >
                  {open ? <ChevronDown /> : <ChevronRight />}
                </button>
                <a href={link('projects', p.id)} title={p.title}>
                  {open ? <FolderOpen /> : <Folder />}
                  <span className="clip">{p.id}</span>
                </a>
              </div>
              {open && (
                <div className="children">
                  {experiments.slice(0, 80).map((e) => (
                    <a
                      aria-current={exp === e ? 'page' : undefined}
                      key={e.key}
                      href={link('experiments', e.key)}
                      title={e.title}
                    >
                      <FlaskConical />
                      <code>{e.experiment_id}</code>
                    </a>
                  ))}
                  {experiments.length > 80 && (
                    <a href={link('experiments', '', {project: p.id})}>
                      전체 {experiments.length}개 보기
                    </a>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </nav>
    </>
  );
}
/** A run filters the browser but does not own experiment-wide files. */
function inspectorResult(exp: Experiment, query: URLSearchParams) {
  const requestedRun = query.get('run');
  const run = selectRun(exp, requestedRun);
  if (requestedRun && !run) return;
  const data = result(exp, run);
  const file = query.get('artifact');
  if (!file && query.get('tab') !== 'results') return {data, run};

  const {selected} = browserFiles(exp, run, query);
  if (!selected?.scope) return {data: exp, selected: selected?.file};
  return {data, run, selected: selected.file};
}

function Details({project, exp}: {project?: Project; exp?: Experiment}) {
  const {catalog, route: view} = usePortal();
  const node = catalog.graph.nodes.find((n) => n.id === view.query.get('node'));
  const id = exp ? 'experiment:' + exp.key : project ? 'project:' + project.id : node?.id;
  const {data, run, selected} = (exp && inspectorResult(exp, view.query)) || {};
  return (
    <>
      <h2 className="inspector-title">속성</h2>
      {exp && data ? (
        <>
          <Facts
            rows={[
              ['프로젝트', <a href={link('projects', exp.project_id)}>{exp.project_id}</a>],
              ['시리즈', exp.series_id],
              ['실험 ID', <code>{exp.experiment_id}</code>],
              ['상태', <Status value={exp.status} />],
              ['실행 ID', run?.run_id || (selected ? '실험 공통' : '미기록')],
              ['실행 상태', run && <Status value={run.status} />],
              ['코드 버전', provenance(data, run, 'code_version')],
              ['커밋', data.git_commit || '미기록'],
              ['환경', provenance(data, run, 'environment')],
              [
                '데이터',
                [...new Set([...exp.datasets, ...(run?.datasets || [])])].join(', '),
              ],
              ['작업 트리', <span data-git-state="">{treeState(data)}</span>],
              ['생성', data.created_at && date(data.created_at, true)],
              ['수정', data.updated_at && date(data.updated_at, true)],
            ]}
          />
          {selected && (
            <>
              <Section>결과물</Section>
              <Facts
                rows={[
                  ['이름', selected.title],
                  ['유형', display(kinds, selected.kind)],
                  ['크기', bytes(selected.size)],
                  ['수정', date(selected.modified, true)],
                ]}
              />
            </>
          )}
          <Section>위치</Section>
          <code className="filepath">{selected?.path || exp.path}</code>
        </>
      ) : project ? (
        <>
          <Facts
            rows={[
              ['ID', project.id],
              ['이름', project.title],
              ['경로', <code>{project.path}</code>],
            ]}
          />
        </>
      ) : node ? (
        <Facts
          rows={[
            ['유형', display(kinds, node.kind)],
            ['이름', node.label],
            ['위치', node.path],
            ['연결', neighbors(node.id, catalog).length],
          ]}
        />
      ) : (
        <Facts
          rows={[
            ['색인 시각', date(catalog.indexed_at, true)],
            ['자료', '로컬 원장'],
            ['연구 자료', '읽기 전용'],
          ]}
        />
      )}
      {id && (
        <>
          <div className="row wrap prop-actions">
            <GraphLink id={id} />
            <a
              className="button"
              href={link('storage', '', {project: project?.id || node?.project_id})}
            >
              <HardDrive />
              저장 위치
            </a>
          </div>
          <Section>연결과 백링크</Section>
          <Relations id={id} />
        </>
      )}
      {!id && view.page !== 'storage' && (
        <>
          <Section href="#/storage" label="열기">
            저장공간
          </Section>
          <DeviceList />
        </>
      )}
      {view.page === 'storage' && (
        <>
          <Section>저장장치</Section>
          <DeviceList all />
        </>
      )}
      {!id && view.page !== 'storage' && (
        <>
          <Section href="#/graph" label="열기">
            연구 그래프
          </Section>
          <div className="quick-links">
            {catalog.projects.slice(0, 5).map((p) => (
              <a
                className="row"
                key={p.id}
                href={link('graph', '', {node: 'project:' + p.id, local: '1'})}
              >
                <Network />
                <span className="clip">{p.title}</span>
                <ChevronRight />
              </a>
            ))}
          </div>
        </>
      )}
      <Section>색인 상태</Section>
      {catalog.issues.length ? (
        <details className="issues">
          <summary>확인할 항목 {catalog.issues.length}건</summary>
          {catalog.issues.map((issue, i) => (
            <p key={i}>{issue}</p>
          ))}
        </details>
      ) : (
        <div className="row subtle">
          <ShieldCheck />
          기록된 오류 없음
        </div>
      )}
    </>
  );
}

function Workspace({project, exp}: Active) {
  const {route: view} = usePortal();
  switch (view.page) {
    case 'overview':
      return <Overview />;
    case 'projects':
      return <ProjectPage project={project} />;
    case 'experiments':
      return view.id ? <Detail experiment={exp} /> : <Experiments />;
    case 'compare':
      return <Compare />;
    case 'graph':
      return <Graph />;
    case 'storage':
      return <StoragePage />;
    case 'systems':
    case 'simulations':
      return <Applications />;
    case 'services':
      return <Services />;
    case 'settings':
      return <Settings />;
    case 'publications':
    case 'outputs':
      return <Outputs />;
    default:
      return (
        <Empty>
          알 수 없는 경로입니다. <a href="#/overview">연구 개요 열기</a>
        </Empty>
      );
  }
}
function ReadoutStatus({fallback}: {fallback: string}) {
  const info = useReadout();
  const value = [fallback, ...(info?.status ?? []), info?.cursor].filter(Boolean).join(' · ');
  return (
    <output className="clip" data-active={info ? true : undefined} title={value}>
      {value}
    </output>
  );
}
function Resize({
  side,
  set,
  value,
}: {
  side: Side;
  set: (side: Side, n?: number) => void;
  value: number;
}) {
  const left = side === 'left';
  return (
    <div
      className={'resize ' + side}
      role="separator"
      aria-orientation="vertical"
      tabIndex={0}
      aria-label={left ? '탐색기 너비' : '속성 패널 너비'}
      aria-valuemin={minimum}
      aria-valuemax={maximum}
      aria-valuenow={value}
      title="드래그 또는 방향키로 너비 조절 · 두 번 클릭하면 기본값"
      onDoubleClick={() => set(side)}
      onKeyDown={(e) => {
        if (e.key === 'Home') set(side, minimum);
        else if (e.key === 'End') set(side, maximum);
        else if (e.key === 'Enter') set(side, defaultSize[side]);
        else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight')
          set(side, value + (left === (e.key === 'ArrowRight') ? 8 : -8));
        else return;
        e.preventDefault();
      }}
      onPointerDown={(e) => {
        if (e.button) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        e.currentTarget.closest('aside')?.setAttribute('data-resizing', '');
      }}
      onLostPointerCapture={(e) =>
        e.currentTarget.closest('aside')?.removeAttribute('data-resizing')
      }
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          set(side, left ? e.clientX : innerWidth - e.clientX);
      }}
    />
  );
}
function Tool({
  title,
  action,
  icon: Icon,
}: {
  title: string;
  action: () => void;
  icon: LucideIcon;
}) {
  return (
    <button
      title={title + (Icon === PanelLeft ? ' · ⌘ B' : Icon === Search ? ' · ⌘ K' : '')}
      className="quiet"
      data-essential={Icon === Minimize2 || Icon === Search || undefined}
      aria-label={title}
      onClick={action}
    >
      <Icon />
    </button>
  );
}
function Shell({catalog: source, change}: {catalog: Catalog; change: Changes}) {
  const monitor = useMonitor();
  const build = monitor.data.observation?.build;
  const allowRefresh = !build && !monitor.pending && !monitor.failed;
  const [hash, setHash] = useState(location.hash);
  const [search, setSearch] = useState(false);
  const scope = source.workspace || 'session';
  const [recent, setRecent] = useLinks(scope, 'recent');
  const [favorites, setFavorites] = useLinks(scope, 'favorites');
  const [focus, setFocus] = useState(false);
  const [savedChoices, setChecked] = useState<Choice[]>(() =>
    selectedChoices(readPreference(scope, 'compare'), source),
  );
  const checked = useMemo(
    () => selectedChoices(savedChoices, source),
    [savedChoices, source],
  );
  useEffect(() => {
    savePreference(scope, 'compare', checked);
  }, [checked, scope]);
  const [keys, setKeys] = useState(false);
  const ref = useRef<HTMLElement>(null);
  const view = hash ? route(hash) : overview;
  const {catalog, loading, error} = useSection(source, view, checked);
  const {exp, project} = current(view, catalog);
  const nativeDefault = !!(
    exp &&
    collectionFor(catalog, exp.key) &&
    !(selectRun(exp, view.query.get('run'))?.view ?? exp.view)?.default_tab
  );
  const panes = usePanes(view, scope, nativeDefault);
  const {left, right, leftSize, rightSize} = panes;
  const toggleFocus = () => {
    panes.closeOverlay();
    setFocus((v) => !v);
  };
  function toggleLeft() {
    setFocus(false);
    panes.toggle('left');
  }
  function toggleRight() {
    setFocus(false);
    panes.toggle('right');
  }
  const arrivals = useArrivals(catalog.experiments);
  const lastExperiment = recent.map(route).find((r) => r.page === 'experiments')?.id;
  function updateQuery(next: string) {
    history.replaceState(history.state, '', next);
    setHash(next);
  }
  const section = [
    view.page,
    view.id,
    view.query.get('run'),
    view.query.get('tab'),
    view.query.get('view'),
    view.query.get('entry'),
    view.query.get('device'),
    view.query.get('artifact'),
  ];
  if (view.page === 'experiments' && !view.id)
    section.push(
      view.query.get('q'),
      view.query.get('project'),
      view.query.get('series'),
      view.query.get('status'),
      view.query.get('p'),
    );
  useWorkspaceScroll(ref, JSON.stringify(section), Boolean(loading), scope, focus);
  // Pin the resolved run in local history without changing the public incoming link.
  const savedHash =
    exp && !view.query.has('run') && selectRun(exp)
      ? hash +
        (hash.includes('?') ? '&' : '?') +
        'run=' +
        encodeURIComponent(selectRun(exp)!.run_id)
      : hash;
  const starred = favorites.some((h) => route(h).id === exp?.key);
  function favorite() {
    if (!exp) return;
    setFavorites((old) =>
      starred ? old.filter((h) => route(h).id !== exp.key) : [savedHash, ...old].slice(0, 40),
    );
  }
  const heading = exp?.experiment_id || project?.title || label(view.page);
  useCommands({
    search: () => setSearch(true),
    help: () => setKeys(true),
    focus: toggleFocus,
    escape: () => {
      if (panes.overlay) panes.closeOverlay();
      else setFocus(false);
    },
    left: toggleLeft,
  });
  useEffect(() => {
    function move() {
      setHash(location.hash);
      setSearch(false);
      setKeys(false);
    }
    window.addEventListener('hashchange', move);
    return () => window.removeEventListener('hashchange', move);
  }, []);
  useEffect(() => {
    document.title = heading + ' · SATGEO Research Portal';
    if (exp || project)
      setRecent((old) => {
        const item = route(savedHash);
        const others = old.filter((h) => {
          const prior = route(h);
          return (
            prior.id !== item.id ||
            prior.page !== item.page ||
            prior.query.get('run') !== item.query.get('run')
          );
        });
        return [savedHash, ...others].slice(0, 6);
      });
  }, [savedHash, exp, project, heading]);
  return (
    <Context.Provider
      value={{
        catalog,
        route: view,
        checked,
        setChecked,
        arrivals,
        lastExperiment,
        recent,
        toggleFocus,
        showKeys: () => setKeys(true),
        resetPanels: panes.reset,
        updateQuery,
      }}
    >
      <Instruments>
        <div className="shell" data-focused={focus} data-context={panes.context}>
          <div className="body">
            {left && !focus && <div className="shade nav-shade" onClick={toggleLeft} />}
            <aside
              aria-label="연구 탐색"
              className="left-pane"
              inert={!left || focus}
              aria-hidden={!left || focus}
              style={{'--pane-size': leftSize + 'px'} as CSSProperties}
              onClick={(e) => {
                if (innerWidth <= 800 && (e.target as Element).closest('a'))
                  panes.closeOverlay();
              }}
            >
              <div className="pane-content">
                <Explorer
                  project={project}
                  exp={exp}
                  openSearch={() => setSearch(true)}
                  recent={recent}
                  favorites={favorites}
                />
              </div>
              <Resize side="left" value={leftSize} set={panes.resize} />
            </aside>
            <div className="center">
              <header className="toolbar">
                <Tool icon={PanelLeft} title="탐색기 열기/닫기" action={toggleLeft} />
                <Tool icon={ArrowLeft} title="이전 페이지" action={() => history.back()} />
                <Tool
                  icon={ArrowRight}
                  title="다음 페이지"
                  action={() => history.forward()}
                />
                <nav className="crumbs row" aria-label="현재 위치">
                  <a href={link(view.page)}>{label(view.page)}</a>
                  {project && (
                    <>
                      <ChevronRight />
                      <a href={link('projects', project.id)}>{project.id}</a>
                    </>
                  )}
                  {exp && focus && (
                    <>
                      <ChevronRight />
                      <code>{exp.experiment_id}</code>
                    </>
                  )}
                  {exp && focus && (
                    <code>{selectRun(exp, view.query.get('run'))?.run_id}</code>
                  )}
                </nav>
                <Tool icon={Keyboard} title="단축키 · ?" action={() => setKeys(true)} />
                <Tool icon={Search} title="통합 검색 열기" action={() => setSearch(true)} />
                {allowRefresh && (
                  <Tool icon={RefreshCw} title="색인 다시 읽기" action={change.refresh} />
                )}
                <Tool
                  icon={focus ? Minimize2 : Maximize2}
                  title="집중 모드 · ⌘ Enter"
                  action={toggleFocus}
                />
                <Tool icon={PanelRight} title="속성 열기/닫기" action={toggleRight} />
              </header>
              <TabsBar
                scope={scope}
                hash={savedHash}
                current={exp}
                toggle={favorite}
                starred={starred}
                catalog={catalog}
              />
              <main ref={ref}>
                <div
                  className="workspace"
                  key={view.page + '/' + view.id}
                  data-page={view.page}
                >
                  {loading ? (
                    <Empty>상세 정보를 여는 중…</Empty>
                  ) : error ? (
                    <Empty>
                      색인이 변경되었거나 서버에 연결할 수 없습니다.{' '}
                      <button onClick={change.apply}>새로 읽기</button>
                    </Empty>
                  ) : (
                    <Workspace exp={exp} project={project} />
                  )}
                </div>
              </main>
            </div>
            {right && !focus && <div className="shade props-shade" onClick={toggleRight} />}
            <aside
              aria-label="선택 속성"
              className="right-pane"
              inert={!right || focus}
              aria-hidden={!right || focus}
              style={{'--pane-size': rightSize + 'px'} as CSSProperties}
            >
              <Resize side="right" value={rightSize} set={panes.resize} />
              <div className="pane-content">
                <Details exp={exp} project={project} />
              </div>
            </aside>
          </div>
          <footer className="statusbar row">
            <a
              href="#/settings"
              className="row build-info"
              title={
                (build || monitor.data.build || '연구 자료 읽기 전용') +
                ' · 색인 ' +
                date(catalog.indexed_at, true)
              }
            >
              <ShieldCheck />
              {change.disconnected ? '연결 끊김' : '로컬'}
              <span>{build || monitor.data.build || '연구 자료 읽기 전용'}</span>
            </a>
            <IndexNotice change={change} />
            <StatusLinks storage={catalog.storage} />
            <ReadoutStatus fallback={exp?.experiment_id || project?.id || label(view.page)} />
          </footer>
          {search && <SearchBox pages={pages} close={() => setSearch(false)} />}
          {keys && <ShortcutHelp close={() => setKeys(false)} />}
        </div>
      </Instruments>
    </Context.Provider>
  );
}
function App() {
  return (
    <WorkspaceSource>
      {(catalog, change) => (
        <MonitorProvider key={catalog.workspace}>
          <Shell catalog={catalog} change={change} />
        </MonitorProvider>
      )}
    </WorkspaceSource>
  );
}
createRoot(document.getElementById('root')!).render(
  <MotionProvider>
    <App />
  </MotionProvider>,
);
