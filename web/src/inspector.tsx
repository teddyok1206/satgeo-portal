import {useEffect, useState} from 'react';
import {ChevronRight, Copy, HardDrive, Network, ShieldCheck} from 'lucide-react';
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
  selectRun,
  isResolvedNode,
  type Artifact,
  type Experiment,
  type Project,
} from './model.ts';
import {DeviceList, Facts, GraphLink, Relations, Section, Status, usePortal} from './ui.tsx';
import {useReadout} from './readout.tsx';

/** Show revision information only for the owner of the exact selected artifact. */
function inspectorResult(exp: Experiment, query: URLSearchParams) {
  const requestedRun = query.get('run');
  const run = selectRun(exp, requestedRun);
  if (requestedRun && !run) return;
  const data = result(exp, run);
  const file = query.get('artifact');
  if (!file && query.get('tab') !== 'results') return {data, run};
  const {selected} = browserFiles(exp, run, query);
  if (file && !selected) return;
  if (!selected?.scope) return {data: exp, selected: selected?.file};
  return {data, run, selected: selected.file};
}

/** Keep paths selectable and copy exactly the supplied relative label. */
function Location({path}: {path?: string}) {
  const [feedback, set] = useState('');
  if (!path) return null;
  async function copy() {
    if (!path) return;
    try {
      await navigator.clipboard.writeText(path);
      set('복사됨');
    } catch {
      set('경로를 펼쳐 직접 선택하세요.');
    }
  }
  return (
    <div className="inspect-path">
      <details>
        <summary title={path}>
          <code>{path.length > 36 ? path.slice(0, 9) + '…' + path.slice(-24) : path}</code>
        </summary>
        <code>{path}</code>
      </details>
      <button title="전체 경로 복사" aria-label="전체 경로 복사" onClick={copy}>
        <Copy />
      </button>
      <small role="status">{feedback}</small>
    </div>
  );
}
function Geometry({file}: {file: Artifact}) {
  const [size, set] = useState('');
  useEffect(() => {
    if (file.preview !== 'image' || !/\.(?:png|jpe?g)$/i.test(file.path)) return;
    const request = new AbortController();
    fetch('/api/artifacts/' + encodeURIComponent(file.id) + '/dimensions', {
      signal: request.signal,
    })
      .then((response) => (response.ok ? response.json() : undefined))
      .then((d) => {
        if (!request.signal.aborted && d?.width > 0 && d?.height > 0)
          set(d.width + ' × ' + d.height + ' px');
      })
      .catch(() => {
        /* The file may be missing. The viewer reports the lookup error. */
      });
    return () => request.abort();
  }, [file.id, file.path, file.preview]);
  return size ? <Facts rows={[['원본 크기', size]]} /> : null;
}

function ReadoutFacts() {
  const info = useReadout();
  if (!info) return null;
  return (
    <section className="readout" aria-label="현재 선택">
      <h3>{info.title}</h3>
      <Facts rows={info.values} />
      {info.cursor && <code>{info.cursor}</code>}
    </section>
  );
}

function ExperimentFacts({exp, visible}: {exp: Experiment; visible: boolean}) {
  const {route} = usePortal();
  const {data, run, selected} = inspectorResult(exp, route.query) || {};
  if (!data) return <p className="hint">선택한 기록을 현재 색인에서 확인할 수 없습니다.</p>;
  return (
    <>
      {selected && (
        <>
          <h3>{selected.title}</h3>
          <Facts
            rows={[
              ['유형', display(kinds, selected.kind)],
              ['크기', bytes(selected.size)],
              [
                '수정',
                <time title={selected.modified}>{date(selected.modified, true)}</time>,
              ],
            ]}
          />
          {visible && <Geometry file={selected} key={selected.id} />}
          <Section>출처</Section>
        </>
      )}
      <Facts
        rows={[
          ['프로젝트', <a href={link('projects', exp.project_id)}>{exp.project_id}</a>],
          ['시리즈', exp.series_id],
          ['실험 ID', <code>{exp.experiment_id}</code>],
          ['상태', <Status value={exp.status} />],
          ['실행 ID', run?.run_id || (selected ? '실험 공통' : '미기록')],
          ['실행 상태', run && <Status value={run.status} />],
          ['목적', exp.objective],
          [
            '데이터',
            [...new Set([...exp.datasets, ...(run?.datasets || [])])].join(', ') || '미기록',
          ],
          ['환경', provenance(data, run, 'environment') || '미기록'],
        ]}
      />
      <details className="technical">
        <summary>버전과 원본 위치</summary>
        <Facts
          rows={[
            ['코드 버전', provenance(data, run, 'code_version')],
            ['커밋', <code>{data.git_commit || '미기록'}</code>],
            ['작업 트리', <span data-git-state="">{treeState(data)}</span>],
            ['생성', data.created_at],
            ['수정', data.updated_at],
            ['파일 ID', selected && <code>{selected.id}</code>],
          ]}
        />
        <Location path={selected?.path || exp.path} key={selected?.id || exp.key} />
      </details>
    </>
  );
}

function OverviewFacts() {
  const {catalog} = usePortal();
  return (
    <>
      <Facts
        rows={[
          ['색인 시각', date(catalog.indexed_at, true)],
          ['자료', '로컬 원장'],
          ['연구 자료', '읽기 전용'],
        ]}
      />
      <Section href="#/storage" label="열기">
        저장공간
      </Section>
      <DeviceList />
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

const hints: Record<string, string> = {
  projects: '프로젝트를 선택하면 해당 연구의 자료와 연결을 볼 수 있습니다.',
  graph: '노드를 선택하면 연결된 자료와 위치가 표시됩니다.',
  experiments: '실험을 열면 실행 기록과 입력 데이터가 표시됩니다.',
  services: '서비스를 선택하면 현재 상태와 확인 시각이 표시됩니다.',
  systems: '시스템을 선택하면 연결 정보가 표시됩니다.',
  simulations: '시뮬레이터를 선택하면 연결 정보가 표시됩니다.',
  settings: '화면 설정은 이 브라우저에 저장됩니다.',
  outputs: '성과물의 제목을 열면 인용과 원본 연결이 표시됩니다.',
};

export function Details({
  exp,
  project,
  visible,
}: {
  exp?: Experiment;
  project?: Project;
  visible: boolean;
}) {
  const {catalog, route: view} = usePortal();
  const node =
    view.page === 'graph'
      ? catalog.graph.nodes.find(
          (n) => n.id === view.query.get('node') && isResolvedNode(n, catalog),
        )
      : undefined;
  const pub = ['outputs', 'publications'].includes(view.page)
    ? catalog.publications?.find((p) => p.node_id === view.query.get('publication'))
    : undefined;
  const id = exp
    ? 'experiment:' + exp.key
    : project
      ? 'project:' + project.id
      : (node?.id ?? pub?.node_id);
  return (
    <>
      <h2 className="inspector-title">
        {node
          ? '선택 노드'
          : pub
            ? '연구 성과'
            : view.page === 'overview'
              ? '연구 환경'
              : '속성'}
      </h2>
      {visible && <ReadoutFacts />}
      {exp ? (
        <ExperimentFacts exp={exp} visible={visible} />
      ) : project ? (
        <>
          <Facts
            rows={[
              ['ID', project.id],
              ['이름', project.title],
              ['설명', project.description],
            ]}
          />
          <Location path={project.path} key={project.path} />
        </>
      ) : node ? (
        <>
          <Facts
            rows={[
              ['유형', display(kinds, node.kind)],
              ['이름', node.label],
              ['실행', node.run_id],
              ['연결', neighbors(node.id, catalog).length],
              [
                '지문',
                node.verification === 'verified'
                  ? '확인됨'
                  : node.verification === 'unverified'
                    ? '미검증'
                    : undefined,
              ],
            ]}
          />
          <Location path={node.path} key={node.path} />
        </>
      ) : pub ? (
        <>
          <h3>{pub.title}</h3>
          <Facts
            rows={[
              ['유형', display(kinds, pub.kind)],
              ['프로젝트', pub.project_id],
              ['학회', pub.conference],
              ['과제', pub.funded_projects?.join(', ')],
              ['출처', pub.sources.length],
            ]}
          />
          {pub.sources.map((s, i) => (
            <div key={s.source_node || i} className="citation">
              <b>{s.figure || s.table || s.artifact_id || s.experiment_id}</b>
              <div>
                {s.experiment_id} · {s.run_id || '실험 공통'}
              </div>
              <small>
                {s.missing
                  ? '출처 누락'
                  : s.verification === 'verified'
                    ? '내용 지문 확인'
                    : s.verification === 'mismatch'
                      ? '지문 불일치'
                      : '내용 미검증'}
              </small>
            </div>
          ))}
        </>
      ) : view.page === 'overview' ? (
        <OverviewFacts />
      ) : view.page === 'storage' ? (
        <DeviceList all />
      ) : (
        <p className="inspect-hint subtle">{hints[view.page]}</p>
      )}
      {id && (
        <>
          <div className="row wrap prop-actions">
            {view.page !== 'graph' && <GraphLink id={id} />}
            <a
              className="button"
              href={link('storage', '', {
                project: project?.id || node?.project_id || pub?.project_id,
              })}
            >
              <HardDrive />
              저장 위치
            </a>
          </div>
          <Section>연결과 백링크</Section>
          <Relations key={id} id={id} />
        </>
      )}
    </>
  );
}
