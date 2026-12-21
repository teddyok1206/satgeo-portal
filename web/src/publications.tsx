import {change, display, includesAll, kinds, link} from './model.ts';
import {GraphLink, Section, usePortal} from './ui.tsx';

type Evidence = {
  experiment_id: string;
  experiment_key?: string;
  run_id?: string;
  file_id?: string;
  artifact_id?: string;
  figure?: string;
  table?: string;
  source_node?: string;
  verification?: 'unverified' | 'verified' | 'mismatch';
  basis?: string;
  view_version?: string;
  module_versions?: Record<string, string>;
  missing?: boolean;
};
export type Publication = {
  node_id: string;
  id: string;
  kind: string;
  title: string;
  project_id: string;
  conference?: string;
  funded_projects?: string[];
  sources: Evidence[];
};

/** Each declaration refers to an exact scope. No search for a similarly named file. */
export function Publications({
  query = '',
  project = '',
  kind = '',
  experiment,
}: {
  query?: string;
  project?: string;
  kind?: string;
  experiment?: string;
}) {
  const {catalog, route} = usePortal();
  const grant = route.query.get('grant');
  const rows = (catalog.publications || []).filter(
    (p) =>
      (!project || p.project_id === project) &&
      (!kind || p.kind === kind) &&
      (!grant || p.funded_projects?.includes(grant)) &&
      (!experiment || p.sources.some((s) => s.experiment_key === experiment)) &&
      includesAll(
        query,
        p.id,
        p.title,
        p.conference,
        ...(p.funded_projects || []),
        ...p.sources.flatMap((s) => [s.experiment_id, s.figure, s.table, s.artifact_id]),
      ),
  );
  if (!rows.length && !grant) return null;
  return (
    <section className="publications" data-publications="">
      <Section>연구 계보 {grant && <a href="#/outputs">{grant} · 필터 해제</a>}</Section>
      {!rows.length && <p>이 과제에 해당하는 성과 기록이 없습니다.</p>}
      {rows.map((p) => (
        <details
          key={p.node_id}
          open={
            !!experiment ||
            (!!route.query.get('publication') && route.query.get('publication') === p.node_id)
          }
        >
          <summary
            onClick={(e) => {
              if (experiment || !['outputs', 'publications'].includes(route.page)) return;
              e.preventDefault();
              location.hash = change(route, {
                publication:
                  route.query.get('publication') === p.node_id ? undefined : p.node_id,
              });
            }}
          >
            <small>{display(kinds, p.kind)}</small> {p.title}{' '}
            <small>출처 {p.sources.length}</small>
          </summary>
          <div className="row wrap">
            <GraphLink id={p.node_id} />
            {p.conference && <span>{p.conference}</span>}
            {p.funded_projects?.map((g) => (
              <a key={g} className="button" href={link('outputs', '', {grant: g})}>
                과제 · {g}
              </a>
            ))}
          </div>
          {p.sources.map((s, i) => (
            <div className="evidence" key={s.source_node || i}>
              <div className="row wrap">
                {(s.figure || s.table) && <strong>{s.figure || s.table}</strong>}
                {s.source_node &&
                  ((s.figure || s.table) &&
                  s.file_id &&
                  !s.missing &&
                  s.verification !== 'mismatch' ? (
                    <a
                      className="button"
                      data-action="trace-source"
                      href={link('graph', '', {node: s.source_node})}
                    >
                      출처 추적
                    </a>
                  ) : (
                    <GraphLink id={s.source_node} />
                  ))}
                {s.artifact_id && (
                  <small
                    className={
                      s.missing || s.verification === 'mismatch'
                        ? 'evidence-warning'
                        : undefined
                    }
                  >
                    {s.missing
                      ? '원본 누락 · 연결 보류'
                      : s.verification === 'verified'
                        ? '내용 지문 확인'
                        : s.verification === 'mismatch'
                          ? '지문 불일치 · 연결 보류'
                          : '내용 미검증'}
                  </small>
                )}
                {s.experiment_key ? (
                  <>
                    <a href={link('experiments', s.experiment_key, {run: s.run_id})}>
                      {s.experiment_key} {s.run_id}
                    </a>
                    {s.file_id && !s.missing && s.verification !== 'mismatch' && (
                      <a
                        href={link('experiments', s.experiment_key, {
                          run: s.run_id,
                          tab: 'results',
                          artifact: s.file_id,
                          scope: s.run_id ? 'run' : 'common',
                        })}
                      >
                        원본 · {s.artifact_id}
                      </a>
                    )}
                  </>
                ) : (
                  <span>미확인 출처 · {s.experiment_id}</span>
                )}
              </div>
              {s.basis && <p>{s.basis}</p>}
              <small>
                {s.view_version}{' '}
                {Object.entries(s.module_versions || {})
                  .map(([name, v]) => name + '@' + v)
                  .join(' · ')}
              </small>
            </div>
          ))}
        </details>
      ))}
    </section>
  );
}
