import {Analysis, CollectionLinks, SharedEntry, collectionFor} from './collection.tsx';
import {useFilePage} from './file-page.ts';
import {AreaOverview} from './applications.tsx';
import {useState} from 'react';
import {ChevronRight, Clock3, Folder, Search, HardDrive} from 'lucide-react';
import {
  bytes,
  canonical,
  change,
  comparison,
  date,
  display,
  fileLink,
  files,
  includesAll,
  kinds,
  link,
  projectNodes,
  provenance,
  treeState,
  result,
  selectRun,
  statuses,
  title,
  type Experiment,
  type FileRef,
  type Metric,
  type Project,
} from './model.ts';
import {
  Basket,
  ComparePick,
  Empty,
  Facts,
  Glyph,
  GraphLink,
  Head,
  Pagination,
  Relations,
  RunSelect,
  Section,
  Select,
  Status,
  Tabs,
  Viewer,
  usePortal,
} from './ui.tsx';
import {Publications} from './publications.tsx';
import {Browser, Figure} from './artifacts.tsx';
import {Inspector, VisualTab, viewID} from './visualization.tsx';

function ResearchList({list}: {list: Experiment[]}) {
  const {route, arrivals, lastExperiment} = usePortal();
  const [localPage, setLocalPage] = useState(0);
  const fullList = route.page === 'experiments' && !route.id;
  const page = fullList
    ? Math.max(0, Number.parseInt(route.query.get('p') || '0', 10) || 0)
    : localPage;
  function setPage(value: number) {
    if (fullList) location.hash = change(route, {p: value ? String(value) : undefined});
    else setLocalPage(value);
  }
  const limit = 50;
  const current = Math.min(page, Math.max(0, Math.ceil(list.length / limit) - 1));
  if (!list.length) return <Empty>일치하는 실험이 없습니다.</Empty>;
  return (
    <>
      <div className="scroll">
        <table className="research">
          <thead>
            <tr>
              <th aria-label="비교" />
              <th>실험 ID</th>
              <th>연구 주제</th>
              <th>상태</th>
              <th className="extra">실행</th>
              <th className="extra">결과물</th>
            </tr>
          </thead>
          <tbody>
            {list.slice(current * limit, (current + 1) * limit).map((e) => {
              const href = link('experiments', e.key);
              const total = e.artifact_count ?? files(e).length;
              return (
                <tr
                  key={e.key}
                  data-experiment={e.key}
                  data-arrival={arrivals?.has(e.key) || undefined}
                  data-recent={e.key === lastExperiment || undefined}
                >
                  <td>
                    <ComparePick item={{key: e.key, run: selectRun(e)?.run_id}} compact />
                  </td>
                  <td>
                    <a href={href}>
                      <code>{e.experiment_id}</code>
                    </a>
                  </td>
                  <td>
                    <a className="topic" href={href} title={e.objective || e.title}>
                      {title(e)}
                    </a>
                    {route.page === 'experiments' && (
                      <small>
                        {e.project_id} · {e.series_id}
                      </small>
                    )}
                  </td>
                  <td title={e.status_note}>
                    <Status value={e.status} />
                  </td>
                  <td className="extra">{e.runs.length || '—'}</td>
                  <td className="extra">
                    {total ? (
                      <a
                        className="files-count"
                        href={link('experiments', e.key, {tab: 'results'})}
                      >
                        {total}
                        <ChevronRight />
                      </a>
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Pagination total={list.length} page={current} limit={limit} setPage={setPage} />
    </>
  );
}
function ProjectsList() {
  const {catalog} = usePortal();
  return (
    <div className="projects">
      {catalog.projects.map((p) => (
        <a key={p.id} href={link('projects', p.id)}>
          <Folder />
          <div>
            <strong>{p.title}</strong>
            <code>{p.path}</code>
          </div>
          <span>
            {catalog.experiments.filter((e) => e.project_id === p.id).length || '—'}
          </span>
          <ChevronRight />
        </a>
      ))}
    </div>
  );
}
function Gallery({list}: {list: FileRef[]}) {
  return (
    <div className="gallery">
      {list.map((ref) => (
        <a
          href={fileLink(ref)}
          key={ref.exp.key + ref.run + ref.file.id}
          title={ref.file.title}
        >
          <div>
            <Figure file={ref.file} zoom={false} />
          </div>
          <strong className="clip">{ref.file.title}</strong>
          <div className="row">
            <code>{ref.exp.experiment_id}</code>
            <small>{date(ref.file.modified)}</small>
          </div>
        </a>
      ))}
    </div>
  );
}
export function Overview() {
  const {catalog} = usePortal();
  const latest = catalog.experiments
    .flatMap(files)
    .filter((r) => r.file.preview === 'image')
    .sort((a, b) => b.file.modified.localeCompare(a.file.modified));
  const unique = new Map<string, FileRef>();
  for (const ref of latest) if (!unique.has(ref.exp.key)) unique.set(ref.exp.key, ref);
  return (
    <>
      <Head
        actions={
          <small className="row" title="마지막 색인 시각">
            <Clock3 />
            색인 {date(catalog.indexed_at, true)}
          </small>
        }
      >
        연구 개요
      </Head>
      <AreaOverview />
      {latest.length > 0 && (
        <>
          <Section href={link('outputs', '', {kind: 'figure'})} label="그림 보기">
            최근 그림
          </Section>
          <Gallery list={[...unique.values()].slice(0, 4)} />
        </>
      )}
      <Section href="#/experiments">최근 실험</Section>
      <ResearchList list={catalog.experiments.slice(0, 8)} />
      <Section href="#/projects">연구 프로젝트</Section>
      <ProjectsList />
    </>
  );
}
export function ProjectPage({project}: {project?: Project}) {
  const {catalog, route} = usePortal();
  if (!project)
    return route.id ? (
      <Empty>등록되지 않은 프로젝트입니다.</Empty>
    ) : (
      <>
        <Head>프로젝트</Head>
        <ProjectsList />
      </>
    );
  const list = catalog.experiments.filter((e) => e.project_id === project.id);
  const related = projectNodes(catalog.graph, project.id).filter((n) =>
    ['code', 'dataset', 'funded_project', 'manuscript', 'publication', 'system'].includes(
      n.kind,
    ),
  );
  return (
    <>
      <Head actions={<Viewer url={project.viewer} />}>{project.title}</Head>
      <code className="filepath">{project.path}</code>
      <p>{project.description}</p>
      <div className="row wrap">
        <GraphLink id={'project:' + project.id} />
        <a className="button" href={link('storage', '', {project: project.id})}>
          <HardDrive />
          저장 위치
        </a>
        <a className="button" href={link('outputs', '', {project: project.id})}>
          연구 성과
        </a>
      </div>
      {related.length > 0 && (
        <>
          <Section>데이터와 연구 자원</Section>
          <details open={related.length <= 6} className="resources">
            <summary>코드, 데이터셋 및 관련 성과</summary>
            <div className="row wrap">
              {related.map((n) => (
                <a
                  className="button"
                  key={n.id}
                  href={link('graph', '', {node: n.id, local: '1'})}
                >
                  <Glyph kind={n.kind} />
                  {n.label}
                </a>
              ))}
            </div>
          </details>
        </>
      )}
      {!!project.series?.length && (
        <>
          <Section>연구 주제</Section>
          <div className="row wrap">
            {project.series.map((series) => (
              <a
                className="button"
                key={series.id}
                href={link('experiments', '', {project: project.id, series: series.id})}
              >
                {series.title} · {series.id}
              </a>
            ))}
          </div>
        </>
      )}
      <Section href={link('experiments', '', {project: project.id})} label="필터 보기">
        관련 실험
      </Section>
      <Basket />
      <ResearchList list={list} />
    </>
  );
}
export function Experiments() {
  const {catalog, route, updateQuery} = usePortal();
  if (route.query.has('collection')) return <SharedEntry route={route} catalog={catalog} />;
  const q = route.query.get('q') || '';
  const project = route.query.get('project') || '',
    series = route.query.get('series') || '',
    status = route.query.get('status') || '';
  const available = catalog.experiments.filter((e) => !project || e.project_id === project);
  const exact = available.filter(
    (e) =>
      e.experiment_id.toLowerCase() === q.trim().toLowerCase() ||
      e.key.toLowerCase() === q.trim().toLowerCase(),
  );
  const list = (exact.length ? exact : available).filter(
    (e) =>
      (!status || e.status === status) &&
      (!series || series === e.series_id) &&
      (exact.length > 0 ||
        includesAll(
          q,
          e.title,
          e.experiment_id,
          e.project_id,
          e.series_id,
          e.objective,
          e.method,
          e.interpretation,
          e.status_note,
          ...e.datasets,
          ...e.runs.map((r) => r.run_id),
        )),
  );
  return (
    <>
      <Head>실험</Head>
      <CollectionLinks />
      <div className="filters row wrap">
        <label className="filter row">
          <Search />
          <input
            type="search"
            placeholder="실험 ID, 제목, 데이터셋 검색"
            value={q}
            onChange={(ev) =>
              updateQuery?.(change(route, {q: ev.target.value, p: undefined}))
            }
          />
        </label>
        <Select
          title="프로젝트"
          empty="모든 프로젝트"
          options={catalog.projects.map((p) => [p.id, p.title])}
          value={project}
          select={(id) =>
            (location.hash = change(route, {project: id, series: undefined, p: undefined}))
          }
        />
        <Select
          title="시리즈"
          empty="모든 시리즈"
          options={[...new Set(available.map((e) => e.series_id))].map((s) => [s, s])}
          value={series}
          select={(id) => (location.hash = change(route, {series: id, p: undefined}))}
        />
        <Select
          title="상태"
          empty="모든 상태"
          options={[...new Set(catalog.experiments.map((e) => e.status))].map((s) => [
            s,
            display(statuses, s),
          ])}
          value={status}
          select={(id) => (location.hash = change(route, {status: id, p: undefined}))}
        />
      </div>
      <Basket />
      <Section>
        실험 목록 <small>{list.length}</small>
      </Section>
      <ResearchList list={list} key={route.query.toString()} />
    </>
  );
}
export function MetricValue({metric}: {metric?: Metric}) {
  return metric ? (
    <>
      <b>{metric.value}</b> {metric.unit}
      {metric.condition && <small>{metric.condition}</small>}
    </>
  ) : (
    '—'
  );
}
function DataTable({
  record,
  metric = false,
}: {
  record: Record<string, unknown>;
  metric?: boolean;
}) {
  if (!Object.keys(record).length) return <Empty>기록된 값이 없습니다.</Empty>;
  return (
    <div className="scroll">
      <table className="values">
        <tbody>
          {Object.entries(record).map(([k, v]) => (
            <tr key={k}>
              <th>
                <code>{k}</code>
              </th>
              <td>
                {metric ? <MetricValue metric={v as Metric} /> : <code>{canonical(v)}</code>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function RevisionNotice({revision}: {revision: string}) {
  const [reviewed, setReviewed] = useState(revision);
  return revision === reviewed ? null : (
    <p className="hint" data-revision-changed="" role="status">
      선택한 결과가 변경되었습니다. 그림과 지표의 출처를 다시 확인하세요.{' '}
      <button onClick={() => setReviewed(revision)}>확인</button>
    </p>
  );
}

export function Detail({experiment: e}: {experiment?: Experiment}) {
  const {route, catalog, checked} = usePortal();
  if (!e) return <Empty>등록되지 않은 실험입니다.</Empty>;
  const run = selectRun(e, route.query.get('run'));
  if (!run && route.query.get('run'))
    return (
      <Empty>
        등록되지 않은 실행입니다. <a href={link('experiments', e.key)}>실험으로 돌아가기</a>
      </Empty>
    );
  const data = result(e, run);
  const analysis = collectionFor(catalog, e.key);
  const requestedView = run?.view || e.view;
  const view = requestedView?.schema_version === 1 ? requestedView : undefined;
  const tab =
    route.query.get('tab') ||
    (view?.default_tab ? 'view:' + view.default_tab : analysis ? 'analysis' : 'summary');
  const custom = view?.tabs.find((item) => viewID(item) === tab);
  const extensions =
    view?.tabs.map((item): [string, string] => [viewID(item), item.title]) || [];
  const refs = files(e).filter((r) => !r.run || r.run === run?.run_id);
  const figures = refs.filter((r) => r.file.preview === 'image');
  const reports = refs.filter((r) => r.file.kind === 'report');
  const related = 'experiment:' + e.key;
  const revision = JSON.stringify([data.artifacts.map((f) => f.id), data.metrics]);
  return (
    <>
      <header className="detail-header">
        <div className="row wrap detail-actions">
          <h1 title={e.title}>
            {title(e) !== e.experiment_id && (
              <span className="sr-only">{e.experiment_id} · </span>
            )}
            {title(e)}
          </h1>
          <span title="실험 상태">
            <Status value={e.status} />
          </span>
          {run && (
            <label className="row run-switch">
              <small>실행 상태</small>
              <RunSelect
                experiment={e}
                run={run}
                onChange={(id) =>
                  (location.hash = change(route, {
                    run: id,
                    artifact: undefined,
                    kind: undefined,
                  }))
                }
              />
            </label>
          )}
          <ComparePick item={{key: e.key, run: run?.run_id}} />
          {checked.length === 2 && (
            <a className="button primary" href={comparison(...checked)}>
              선택 비교
            </a>
          )}
          <Viewer url={e.viewer} />
        </div>
        {e.status_note && e.status_note !== e.interpretation && <p>{e.status_note}</p>}
      </header>
      <Tabs
        selected={tab}
        items={[
          ...(analysis ? [['analysis', '분석'] as [string, string]] : []),
          ['summary', '개요'],
          ['results', '결과물 ' + refs.length],
          ['metrics', '지표'],
          ['config', '설정'],
          ['related', '관련 연구'],
          ...extensions,
        ]}
      />
      {e.reservation_status === 'unverified' && (
        <p role="alert" className="observation-note">
          예약 이력 미확인 · 읽기 전용 · 발번과 확정 인용이 차단됩니다.
        </p>
      )}
      {e.snapshot_note && (
        <aside className="observation-note">
          {e.snapshot_note}{' '}
          {e.source_application && (
            <a href={link('simulations', e.source_application)}>시뮬레이션에서 보기</a>
          )}
        </aside>
      )}
      <RevisionNotice key={run?.run_id || ''} revision={revision} />
      {tab === 'analysis' && analysis && <Analysis {...analysis} />}
      {view && custom && (
        <VisualTab
          key={JSON.stringify([
            e.key,
            run?.run_id,
            tab,
            custom.panels.map((p) => [p.module, p.inputs, p.version]),
          ])}
          exp={e}
          run={run}
          tab={custom}
          view={view}
        />
      )}
      {!custom &&
        !(analysis && tab === 'analysis') &&
        !['summary', 'results', 'metrics', 'config', 'related'].includes(tab) && (
          <Empty>
            현재 실행에서 찾을 수 없는 탭입니다.{' '}
            <a href={change(route, {tab: 'summary'})}>기본 화면 열기</a>
          </Empty>
        )}
      {view && <Inspector view={view} />}
      {requestedView && !view && (
        <p className="hint">이 보기 설정 버전을 지원하지 않아 기본 화면만 제공합니다.</p>
      )}
      {tab === 'summary' && (
        <>
          {e.objective && (
            <>
              <Section>연구 질문</Section>
              <p>{e.objective}</p>
            </>
          )}
          {e.hypothesis && (
            <>
              <Section>가설</Section>
              <p>{e.hypothesis}</p>
            </>
          )}
          {e.method && (
            <>
              <Section>연구 방법</Section>
              <p>{e.method}</p>
            </>
          )}
          {e.interpretation && (
            <>
              <Section>실험 결과 해석</Section>
              <p>{e.interpretation}</p>
            </>
          )}
          {run?.interpretation && (
            <>
              <Section>실행 해석 · {run.run_id}</Section>
              <p>{run.interpretation}</p>
            </>
          )}
          {figures.length > 0 && (
            <>
              <Section href={fileLink(figures[0])} label="그림 열기">
                그림
              </Section>
              <Gallery list={figures.slice(0, 4)} />
            </>
          )}
          {reports.length > 0 && (
            <>
              <Section>보고서</Section>
              <FileList list={reports} />
            </>
          )}
          {[run, e].map(
            (item) =>
              item &&
              Object.keys(item.metrics).length > 0 && (
                <div key={item === e ? 'experiment' : 'run'}>
                  <Section href={change(route, {tab: 'metrics'})}>
                    {item === e ? '실험 공통 지표' : '실행 지표 · ' + run!.run_id}
                  </Section>
                  <DataTable
                    metric
                    record={Object.fromEntries(Object.entries(item.metrics).slice(0, 6))}
                  />
                </div>
              ),
          )}
          {e.limitations && (
            <>
              <Section>한계</Section>
              <p>{e.limitations}</p>
            </>
          )}
          {e.next_steps && (
            <>
              <Section>다음 단계</Section>
              <p>{e.next_steps}</p>
            </>
          )}
          {!e.objective &&
            !e.method &&
            !e.hypothesis &&
            !e.limitations &&
            !e.interpretation &&
            !run?.interpretation &&
            !reports.length &&
            !figures.length &&
            !Object.keys(e.metrics).length &&
            !Object.keys(data.metrics).length && (
              <Empty>
                {refs.length ? (
                  <a href={change(route, {tab: 'results'})}>전체 결과물 보기</a>
                ) : (
                  '실험 개요가 아직 등록되지 않았습니다.'
                )}
              </Empty>
            )}
        </>
      )}
      {tab === 'results' && <Browser exp={e} run={run} />}
      {tab === 'metrics' && (
        <>
          {run && (
            <>
              <Section>실행 지표 · {run.run_id}</Section>
              <DataTable metric record={run.metrics} />
            </>
          )}
          <Section>실험 공통 지표</Section>
          <DataTable metric record={e.metrics} />
        </>
      )}
      {tab === 'config' && (
        <>
          <Section>실행 정보</Section>
          <Facts
            rows={[
              ['실행 ID', run?.run_id || '기록 없음'],
              ['코드', provenance(data, run, 'code_version') || '미기록'],
              ['커밋', data.git_commit || '미기록'],
              ['작업 트리', treeState(data)],
              [
                '입력 데이터',
                [...new Set([...e.datasets, ...(run?.datasets || [])])].join(', '),
              ],
              ['환경', provenance(data, run, 'environment') || '미기록'],
              ['생성', date(data.created_at, true)],
              ['수정', date(data.updated_at, true)],
            ]}
          />
          {[...(run ? [run] : []), e].map((item) => (
            <div key={'run_id' in item ? item.run_id : ''}>
              <Section>{item === run ? '실행' : '공통'} 파라미터</Section>
              <DataTable record={item.parameters} />
              <Section>{item === run ? '실행' : '공통'} 설정</Section>
              <DataTable record={item.configuration} />
            </div>
          ))}
        </>
      )}
      {tab === 'related' && (
        <>
          <Publications experiment={e.key} />
          <Section>관련 연구</Section>
          <GraphLink id={related} />
          <Relations id={related} limit={30} />
          {run && (
            <>
              <Section>실행 연결 · {run.run_id}</Section>
              <GraphLink id={'run:' + e.key + '/' + run.run_id} />
              <Relations id={'run:' + e.key + '/' + run.run_id} limit={30} />
            </>
          )}
          <Section>출처</Section>
          <Facts
            rows={[
              [
                '데이터셋',
                [...new Set([...e.datasets, ...(run?.datasets || [])])].join(', ') || '—',
              ],
              ['선행 실험', e.parent_experiments.join(', ') || '—'],
              ['위치', e.path],
            ]}
          />
        </>
      )}
    </>
  );
}
function FileList({list}: {list: FileRef[]}) {
  return (
    <div className="file-list">
      {list.map((r) => (
        <a className="row" href={fileLink(r)} key={r.exp.key + r.run + r.file.id}>
          <Glyph kind={r.file.kind} />
          <span className="clip" title={r.file.title}>
            {r.file.title}
          </span>
          <code>{r.exp.experiment_id}</code>
          <small className="extra">
            {r.run || '공통'} · {bytes(r.file.size)}
          </small>
          <ChevronRight />
        </a>
      ))}
    </div>
  );
}
export function Outputs() {
  const {catalog, route} = usePortal();
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const project = route.query.get('project') || '',
    kind = route.query.get('kind') || '';
  const types = new Set([
    'technical_report',
    'conference',
    'manuscript',
    'figure',
    'table',
    'poster',
    'presentation',
    'report',
    'submission',
    'funded_project',
    'output',
  ]);
  const list = catalog.experiments
    .flatMap(files)
    .filter((r) => {
      types.add(r.file.kind);
      return (
        (!project || project === r.exp.project_id) &&
        (!kind || r.file.kind === kind) &&
        includesAll(query, r.file.title, r.file.path, r.exp.experiment_id, r.run)
      );
    })
    .sort((a, b) => b.file.modified.localeCompare(a.file.modified));
  const nodes = projectNodes(catalog.graph, project).filter(
    (n) =>
      !n.artifact_id &&
      types.has(n.kind) &&
      (!kind || n.kind === kind) &&
      includesAll(query, n.label),
  );
  const limit = 40;
  const remote = useFilePage(catalog, query, project, kind, page, limit);
  const total = catalog.compact ? remote?.total || 0 : list.length;
  function filter(values: Record<string, string>) {
    setPage(0);
    location.hash = change(route, values);
  }
  const current = Math.min(page, Math.max(0, Math.ceil(total / limit) - 1));
  return (
    <>
      <Head>연구 성과</Head>
      <div className="filters row wrap">
        <label className="filter row">
          <Search />
          <input
            type="search"
            placeholder="결과 파일, 실험 ID 검색"
            value={query}
            onChange={(ev) => {
              setPage(0);
              setQuery(ev.target.value);
            }}
          />
        </label>
        <Select
          title="성과 프로젝트"
          empty="모든 프로젝트"
          options={catalog.projects.map((p) => [p.id, p.title])}
          value={project}
          select={(project) => filter({project})}
        />
        <Select
          title="성과 유형"
          empty="모든 유형"
          options={[...types].map((k) => [k, display(kinds, k)])}
          value={kind}
          select={(kind) => filter({kind})}
        />
      </div>
      <Publications project={project} kind={kind} query={query} />
      {!route.query.has('grant') && (
        <>
          {nodes.length > 0 && (
            <>
              <Section>연구 관계</Section>
              {nodes.map((n) => (
                <a
                  className="button"
                  key={n.id}
                  href={link('graph', '', {node: n.id, local: '1'})}
                >
                  <Glyph kind={n.kind} />
                  {n.label}
                </a>
              ))}
            </>
          )}
          <Section>
            결과 파일 <small>{total}</small>
          </Section>
          {catalog.compact && !remote ? (
            <Empty>결과 파일 검색 중…</Empty>
          ) : remote?.error ? (
            <Empty>목록을 다시 불러오세요.</Empty>
          ) : !total ? (
            <Empty>조건에 맞는 결과 파일이 없습니다.</Empty>
          ) : (
            <>
              <FileList
                list={
                  catalog.compact
                    ? remote?.refs || []
                    : list.slice(current * limit, (current + 1) * limit)
                }
              />
              <Pagination total={total} limit={limit} page={current} setPage={setPage} />
            </>
          )}
        </>
      )}
    </>
  );
}
