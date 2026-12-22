import {useState} from 'react';
import {ArrowUpRight, Folder, Network, Search} from 'lucide-react';
import {
  bytes,
  capacitySource,
  usage,
  change,
  date,
  display,
  includesAll,
  link,
  statuses,
  tree,
  type Tree,
} from './model.ts';
import {useInstrument} from './readout.tsx';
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
  const device = route.query.has('device')
    ? catalog.storage.find((d) => d.id === route.query.get('device'))
    : catalog.storage[0];
  const indicator = useIndicator(device?.id || '');
  const data = device && usage(device);
  const connections = (key: 'project_id' | 'dataset_id') => [
    ...new Set(device?.entries.map((e) => e[key]).filter(Boolean)),
  ];
  useInstrument(
    device
      ? {
          title: device.title,
          status: [device.title, display(statuses, device.status)],
          values: [
            ['용량 기준', capacitySource(device)],
            ['사용량', data ? bytes(data.used) + ' · ' + data.percent : '미확인'],
            ['프로젝트', connections('project_id').join(', ') || '등록 없음'],
            ['데이터셋', connections('dataset_id').join(', ') || '등록 없음'],
            [
              '의존성',
              device.missing.length
                ? device.missing.length + '건 확인 필요'
                : '기록된 누락 없음',
            ],
          ],
        }
      : undefined,
  );
  if (!catalog.storage.length)
    return <Empty>등록된 저장소가 없습니다. 저장소 등록 정보를 확인하세요.</Empty>;
  if (!device)
    return (
      <Empty>
        등록된 저장소를 찾을 수 없습니다. <a href="#/storage">장치 목록</a>
      </Empty>
    );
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
      <div
        className="row wrap device-head"
        data-connection={device.status}
        key={'head:' + device.id}
      >
        <h2>{device.title}</h2>
        {device.medium && <small>{device.medium}</small>}
        <Status value={device.status} />
      </div>
      <p className="subtle" data-evidence={device.evidence}>
        {capacitySource(device)} · {device.source}
      </p>
      <Capacity key={'capacity:' + device.id} device={device} />
      <Facts
        rows={[
          [
            '정보 기준',
            device.indexed_at ? (
              <time title={device.indexed_at}>{date(device.indexed_at, true)}</time>
            ) : undefined,
          ],
          [
            '연결 확인',
            device.status === 'future' ? undefined : device.checked_at ? (
              <time title={device.checked_at}>{date(device.checked_at, true)}</time>
            ) : (
              '실시간 조회 안 함'
            ),
          ],
        ]}
      />
      <Section>디렉터리</Section>
      <div className="filters row wrap">
        <label className="filter row">
          <Search />
          <input
            type="search"
            aria-label="등록 경로 검색"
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
        <div className="tree" key={'tree:' + JSON.stringify([device.id, project, search])}>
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
