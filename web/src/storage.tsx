import {useState} from 'react';
import {ArrowUpRight, Folder, Network, Search} from 'lucide-react';
import {
  bytes,
  change,
  date,
  display,
  includesAll,
  link,
  statuses,
  tree,
  type Tree,
} from './model.ts';
import {useIndicator} from './motion/hooks.ts';
import {
  Capacity,
  Empty,
  Facts,
  GraphLink,
  Head,
  Section,
  Select,
  Status,
  usePortal,
} from './ui.tsx';

function Branch({node, open, root = false}: {node: Tree; open: boolean; root?: boolean}) {
  const row = (
    <span className="row wrap">
      <Folder />
      <span>{node.name}</span>
      {node.entries.map(
        ({project_id: project, dataset_id: dataset, availability, size}, index) => (
          <span className="row wrap" data-availability={availability} key={index}>
            {project && (
              <a href={link('projects', project)}>
                {project}
                <ArrowUpRight />
              </a>
            )}
            {project && dataset && (
              <a
                href={link('graph', '', {
                  node: 'dataset:' + project + '/' + dataset,
                  local: '1',
                })}
              >
                {dataset} · {availability === 'offline' ? '오프라인' : '실물 미확인'}
              </a>
            )}
            {size != null && <code>{bytes(size)}</code>}
          </span>
        ),
      )}
    </span>
  );
  if (!node.children.size) return <div className="leaf">{row}</div>;
  return (
    <details open={open || root}>
      <summary>{row}</summary>
      <div className="branches">
        {[...node.children.values()].map((child) => (
          <Branch key={child.path} node={child} open={open} />
        ))}
      </div>
    </details>
  );
}
export function StoragePage() {
  const {catalog, route} = usePortal();
  const [search, setSearch] = useState('');
  const [limit, setLimit] = useState(300);
  const project = route.query.get('project') || '';
  const device =
    catalog.storage.find((d) => d.id === route.query.get('device')) || catalog.storage[0];
  const indicator = useIndicator(device?.id || '');
  if (!device) return <Empty>등록된 저장소가 없습니다.</Empty>;
  const rows = device.entries.filter(
    (item) =>
      (!project || item.project_id === project) &&
      includesAll(search, item.path, item.project_id, item.dataset_id),
  );
  const roots = tree(rows.slice(0, limit));
  return (
    <>
      <Head
        actions={
          project ? (
            <GraphLink id={'project:' + project} />
          ) : (
            <a className="button" href="#/graph">
              <Network />
              연구 그래프
            </a>
          )
        }
      >
        저장공간
      </Head>
      <nav ref={indicator} className="tabs storage-tabs" aria-label="저장장치">
        {catalog.storage.map((d) => {
          // Highlight recorded associations only, irrespective of current mount state.
          const related =
            !!project && d.entries.some((entry) => entry.project_id === project);
          const summary =
            display(statuses, d.status) +
            (related ? ' · 선택 프로젝트의 등록 경로 있음' : '');
          return (
            <a
              href={link('storage', '', {device: d.id, project})}
              aria-current={d === device ? 'page' : undefined}
              key={d.id}
              data-device={d.id}
              data-connection={d.status}
              data-related={related || undefined}
              title={summary}
              aria-label={d.title + ' · ' + summary}
              onClick={() => setSearch('')}
            >
              {d.title}
              {related && <Network aria-hidden="true" />}
            </a>
          );
        })}
      </nav>
      <div className="row wrap device-head" data-connection={device.status} key={device.id}>
        <h2>{device.title}</h2>
        <Status value={device.status} />
      </div>
      <p className="subtle">{device.source}</p>
      <Capacity key={device.id + '-usage'} device={device} />
      <Facts
        rows={[
          ['전체 용량', bytes(device.total)],
          ['여유 공간', bytes(device.available)],
          [
            '연결 확인',
            device.checked_at ? date(device.checked_at, true) : '실시간 조회 안 함',
          ],
          [
            device.evidence === 'historical' ? '과거 조사 기준' : '정보 기준',
            device.indexed_at ? date(device.indexed_at, true) : '미확인',
          ],
        ]}
      />
      <Section>디렉터리</Section>
      <div className="filters row wrap">
        <label className="filter row">
          <Search />
          <input
            type="search"
            placeholder="등록 경로 검색"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <Select
          title="저장공간 프로젝트"
          empty="모든 프로젝트"
          value={project}
          options={catalog.projects.map((p) => [p.id, p.title])}
          select={(project) => (location.hash = change(route, {project}))}
        />
      </div>
      {roots.length ? (
        <div className="tree" key={device.id + project + search}>
          {roots.map((node) => (
            <Branch key={node.path} node={node} open={!!(project || search)} root />
          ))}
        </div>
      ) : (
        <Empty>
          {project || search
            ? '조건에 맞는 등록 경로가 없습니다.'
            : '등록된 경로가 없습니다.'}
        </Empty>
      )}
      {rows.length > limit && (
        <button onClick={() => setLimit(limit + 300)}>
          경로 더 보기 · {limit} / {rows.length}
        </button>
      )}
      <Section>누락 및 미확인 의존성</Section>
      {device.missing.length ? (
        <ul className="storage-missing">
          {device.missing.map((text, i) => (
            <li key={i}>{text}</li>
          ))}
        </ul>
      ) : (
        <Empty>기록된 누락 항목이 없습니다.</Empty>
      )}
    </>
  );
}
