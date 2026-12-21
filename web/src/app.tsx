import {destination} from './collection.tsx';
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
  Database,
  Folder,
  FolderOpen,
  FlaskConical,
  GitCompareArrows,
  HardDrive,
  LayoutDashboard,
  Network,
  PanelLeft,
  PanelRight,
  RefreshCw,
  Search,
  ShieldCheck,
  X,
  type LucideIcon,
} from 'lucide-react';
import {
  browserFiles,
  bytes,
  date,
  display,
  fileLink,
  files,
  includesAll,
  kinds,
  link,
  neighbors,
  result,
  treeState,
  provenance,
  route,
  selectRun,
  target,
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
  Glyph,
  GraphLink,
  Modal,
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
import {applicationPath} from './services.ts';
import {Applications, Services, Settings, StatusLinks} from './applications.tsx';
import {
  IndexNotice,
  TabsBar,
  useLinks,
  useSection,
  WorkspaceSource,
  type Changes,
} from './workspace.tsx';
import {useFilePage} from './file-page.ts';
import {MotionProvider} from './motion/provider.tsx';
import {
  useIndicator,
  useWorkspaceScroll,
  useArrivals,
  useListEntrance,
} from './motion/hooks.ts';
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

interface Hit {
  title: string;
  info: string;
  kind: string;
  url: string;
}
function SearchBox({close}: {close: () => void}) {
  const {catalog} = usePortal();
  const {data} = useMonitor();
  const [text, setText] = useState('');
  const [index, setIndex] = useState(0);
  const remote = useFilePage(catalog, text, '', '', 0, 40, true);
  const all = useMemo<Hit[]>(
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
      ...data.applications.map((app) => ({
        title: app.title,
        info: app.id,
        kind: app.kind,
        url: applicationPath(app),
      })),
      ...data.services.map((service) => ({
        title: service.title,
        info: service.id,
        kind: 'service',
        url: link('services', service.id),
      })),
      ...pages.map(([page, title]) => ({title, info: page, kind: 'page', url: link(page)})),
      ...catalog.experiments.flatMap((e) =>
        e.runs.map((run) => ({
          title: e.experiment_id + ' · ' + run.run_id,
          info: e.project_id + ' / ' + e.title,
          kind: 'run',
          url: link('experiments', e.key, {run: run.run_id}),
        })),
      ),
      ...(catalog.compact ? remote?.refs || [] : catalog.experiments.flatMap(files)).map(
        (r) => ({
          title: r.file.title,
          info: r.exp.experiment_id + ' / ' + r.file.path,
          kind: r.file.kind,
          url: fileLink(r),
        }),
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
    [catalog, data, remote],
  );
  const q = text.trim().toLowerCase();
  const hits = all.filter((h) => includesAll(q, h.title, h.info, h.kind));
  const score = (hit: Hit) =>
    !q
      ? 0
      : hit.info.toLowerCase().split(' / ').includes(q) || hit.title.toLowerCase() === q
        ? 2
        : hit.title.toLowerCase().startsWith(q)
          ? 1
          : 0;
  hits.sort((a, b) => score(b) - score(a));
  const visible = hits.slice(0, 60);
  const list = useListEntrance(q);
  useEffect(() => {
    document.getElementById('result-' + index)?.scrollIntoView({block: 'nearest'});
  }, [index]);
  return (
    <Modal title="통합 검색" close={close} cls="search-box">
      <div className="row">
        <Search />
        <input
          type="search"
          aria-label="통합 검색"
          autoFocus
          placeholder="프로젝트, 실험 ID, 결과물 검색"
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setIndex(0);
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return;
            if (e.key === 'Enter' && visible[index]) {
              e.preventDefault();
              location.hash = visible[index].url;
              close();
            }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault();
              setIndex(
                Math.max(
                  0,
                  Math.min(visible.length - 1, index + (e.key === 'ArrowDown' ? 1 : -1)),
                ),
              );
            }
          }}
        />
        <button className="quiet" aria-label="검색 닫기" onClick={close}>
          <X />
        </button>
      </div>
      <div className="hits" ref={list}>
        {visible.length ? (
          visible.map((h, i) => (
            <a
              className="row"
              key={i}
              id={'result-' + i}
              href={h.url}
              onClick={close}
              aria-current={index === i ? 'true' : undefined}
            >
              <Glyph kind={h.kind} />
              <span className="clip">
                {h.title}
                <small className="clip">{h.info}</small>
              </span>
            </a>
          ))
        ) : (
          <Empty>일치하는 항목이 없습니다.</Empty>
        )}
      </div>
      <footer className="row">
        <span>↑ ↓ 이동　↵ 열기　esc 닫기</span>
        {hits.length > visible.length && <span>상위 {visible.length}건 표시</span>}
      </footer>
    </Modal>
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
function Resize({side, set}: {side: string; set: (x: number) => void}) {
  const left = side === 'left';
  return (
    <div
      className={'resize ' + side}
      role="separator"
      aria-orientation="vertical"
      title="드래그하여 너비 조절"
      onPointerDown={(e) => {
        e.currentTarget.setPointerCapture(e.pointerId);
        e.currentTarget.closest('aside')?.setAttribute('data-resizing', '');
      }}
      onLostPointerCapture={(e) =>
        e.currentTarget.closest('aside')?.removeAttribute('data-resizing')
      }
      onPointerMove={(e) => {
        if (e.currentTarget.hasPointerCapture(e.pointerId))
          set(Math.min(470, Math.max(200, left ? e.clientX : innerWidth - e.clientX)));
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
    <button title={title} className="quiet" aria-label={title} onClick={action}>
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
  const [checked, setChecked] = useState<Choice[]>([]);
  const [left, setLeft] = useState(innerWidth > 800);
  const [right, setRight] = useState(innerWidth > 1130);
  const [leftSize, setLeftSize] = useState(226);
  const [rightSize, setRightSize] = useState(278);
  const ref = useRef<HTMLElement>(null);
  const view = hash ? route(hash) : overview;
  const {catalog, loading, error} = useSection(source, view, checked);
  const {exp, project} = current(view, catalog);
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
  useWorkspaceScroll(ref, JSON.stringify(section), Boolean(loading));
  const starred = favorites.some((h) => route(h).id === exp?.key);
  function favorite() {
    if (!exp) return;
    setFavorites((old) =>
      starred ? old.filter((h) => route(h).id !== exp.key) : [hash, ...old].slice(0, 40),
    );
  }
  const heading = exp?.experiment_id || project?.title || label(view.page);
  useEffect(() => {
    function resize() {
      if (innerWidth <= 1130) setRight(false);
      if (innerWidth <= 800) setLeft(false);
    }
    function key(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSearch(true);
      }
      if (e.key === 'Escape' && !document.querySelector('dialog:modal')) {
        setFocus(false);
        resize();
      }
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key === 'Enter' &&
        !document.querySelector('dialog:modal')
      ) {
        e.preventDefault();
        setFocus((v) => !v);
      }
    }
    function move() {
      setHash(location.hash);
      setSearch(false);
      resize();
    }
    window.addEventListener('keydown', key);
    window.addEventListener('hashchange', move);
    window.addEventListener('resize', resize);
    return () => {
      window.removeEventListener('keydown', key);
      window.removeEventListener('hashchange', move);
      window.removeEventListener('resize', resize);
    };
  }, []);
  useEffect(() => {
    document.title = heading + ' · SATGEO Research Portal';
    if (exp || project)
      setRecent((old) => {
        const item = route(hash);
        const others = old.filter((h) => {
          const prior = route(h);
          return (
            prior.id !== item.id ||
            prior.page !== item.page ||
            prior.query.get('run') !== item.query.get('run')
          );
        });
        return [hash, ...others].slice(0, 6);
      });
  }, [hash, exp, project, heading]);
  function toggleLeft() {
    if (innerWidth <= 800) setRight(false);
    setLeft(!left);
  }
  function toggleRight() {
    if (innerWidth <= 800) setLeft(false);
    setRight(!right);
  }
  return (
    <Context.Provider
      value={{
        catalog,
        route: view,
        checked,
        setChecked,
        arrivals,
        lastExperiment,
        updateQuery,
      }}
    >
      <div className="shell" data-focused={focus}>
        <div className="body">
          {left && !focus && <div className="shade nav-shade" onClick={toggleLeft} />}
          <aside
            className="left-pane"
            inert={!left || focus}
            aria-hidden={!left || focus}
            style={{'--pane-size': leftSize + 'px'} as CSSProperties}
            onClick={(e) => {
              if (innerWidth <= 800 && (e.target as Element).closest('a')) setLeft(false);
            }}
          >
            <Explorer
              project={project}
              exp={exp}
              openSearch={() => setSearch(true)}
              recent={recent}
              favorites={favorites}
            />
            <Resize side="left" set={setLeftSize} />
          </aside>
          <div className="center">
            <header className="toolbar">
              <Tool icon={PanelLeft} title="탐색기 열기/닫기" action={toggleLeft} />
              <Tool icon={ArrowLeft} title="이전 페이지" action={() => history.back()} />
              <Tool icon={ArrowRight} title="다음 페이지" action={() => history.forward()} />
              <nav className="crumbs row" aria-label="현재 위치">
                <a href={link(view.page)}>{label(view.page)}</a>
                {project && (
                  <>
                    <ChevronRight />
                    <a href={link('projects', project.id)}>{project.id}</a>
                  </>
                )}
                {exp && (
                  <>
                    <ChevronRight />
                    <code>{exp.experiment_id}</code>
                  </>
                )}
              </nav>
              <Tool icon={Search} title="통합 검색 열기" action={() => setSearch(true)} />
              {allowRefresh && (
                <Tool icon={RefreshCw} title="색인 다시 읽기" action={change.refresh} />
              )}
              <Tool
                icon={focus ? Minimize2 : Maximize2}
                title="집중 모드 · ⌘ Enter"
                action={() => setFocus(!focus)}
              />
              <Tool icon={PanelRight} title="속성 열기/닫기" action={toggleRight} />
            </header>
            <TabsBar
              scope={scope}
              hash={hash}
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
            className="right-pane"
            inert={!right || focus}
            aria-hidden={!right || focus}
            style={{'--pane-size': rightSize + 'px'} as CSSProperties}
          >
            <Resize side="right" set={setRightSize} />
            <Details exp={exp} project={project} />
          </aside>
        </div>
        <footer className="statusbar row">
          <ShieldCheck />
          <IndexNotice change={change} />
          {build ? (
            <code>
              {build} ·{' '}
              {monitor.data.services.some((s) => s.operational)
                ? '연구 색인 고정'
                : '연구 읽기 전용'}
            </code>
          ) : change.indexed?.enabled === false ? (
            '수동 색인'
          ) : (
            '연구 자료 읽기 전용'
          )}
          {!build && <code>{monitor.data.build}</code>}
          <span className="clip">{exp?.path || project?.path || 'SATGEO / ' + heading}</span>
          <StatusLinks storage={catalog.storage} />
          <Database />
          색인 {date(catalog.indexed_at, true)}
        </footer>
        {search && <SearchBox close={() => setSearch(false)} />}
      </div>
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
