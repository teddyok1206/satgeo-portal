import {useEffect, useRef, useState} from 'react';
import {AlertTriangle, BookOpen, Cpu, Database, FileText, RefreshCw, X} from 'lucide-react';
import {
  date,
  display,
  link,
  statuses,
  type PlanningCriterion,
  type Project,
} from './model.ts';
import {Empty, GraphLink, Section, Status} from './ui.tsx';
import {Paper} from './frame.tsx';
import {OpenButtons} from './library.tsx';

type SourceEntry =
  | string
  | {
      label?: string | null;
      title?: string | null;
      url?: string | null;
      ref?: string | null;
      note?: string | null;
    };

type PlanningItem = {
  id: string;
  type: 'product' | 'dataset' | 'method' | 'literature' | 'software' | 'other';
  title: string;
  status: string;
  dataset_id?: string | null;
  reason?: string | null;
  checked_at?: string | null;
  fields?: Record<string, string | number | boolean | null>;
  sources?: SourceEntry[];
  notes?: string | null;
  files?: PlanningDocument[];
};

type PlanningDocument = {
  id: string;
  title: string;
  path: string;
  previewable: boolean;
  exists: boolean;
  openable?: boolean;
  size?: number;
  note?: string;
};

type PlanningDecision = {
  id: string;
  title: string;
  status: string;
  decided_at?: string | null;
  reason?: string | null;
  items: string[];
  supersedes: string[];
  documents: PlanningDocument[];
};

type LinkedExperiment = {
  key: string;
  experiment_id: string;
  title: string;
  status: string;
  plan_changed: boolean;
};

type PlanningPlan = {
  id: string;
  title: string;
  status: string;
  decisions: string[];
  series_id?: string | null;
  system_id?: string | null;
  objective?: string | null;
  hypothesis?: string | null;
  criteria: PlanningCriterion[];
  plan_sha256: string;
  fingerprint_version: number;
  experiments: LinkedExperiment[];
  progress: Record<string, number>;
};

type PlanningPayload = {
  schema_version: number;
  project_id: string;
  revision: string;
  modified: string;
  items: PlanningItem[];
  decisions: PlanningDecision[];
  plans: PlanningPlan[];
  issues: string[];
};

type DocumentContent = PlanningDocument & {text: string | null};

const itemTypes: Record<string, string> = {
  product: '제품',
  dataset: '데이터셋',
  method: '방법',
  literature: '문헌',
  software: '소프트웨어',
  other: '기타',
};

const endpoint = (id: string) => '/api/project-planning/' + encodeURIComponent(id);

function formatValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '미확인';
  if (typeof value === 'boolean') return value ? '예' : '아니오';
  return String(value);
}

function SourcesBlock({sources}: {sources?: SourceEntry[]}) {
  if (!sources || sources.length === 0) {
    return (
      <div className="planning-sources">
        <span>출처: 미확인</span>
      </div>
    );
  }
  return (
    <div className="planning-sources">
      <span>출처:</span>
      {sources.map((src, idx) => {
        if (typeof src === 'string') {
          return (
            <div key={idx}>
              <code>{src}</code>
            </div>
          );
        }
        const label = src.label || src.title || src.ref || '';
        return (
          <div key={idx}>
            {label && <span>{label} </span>}
            {src.url && <code>{src.url}</code>}
            {!label && !src.url && <span>미확인</span>}
            {src.note && <span> · {src.note}</span>}
          </div>
        );
      })}
    </div>
  );
}

/** Files that an item declares, such as a datasheet. They open in the default Mac app. */
function ItemFiles({project, files}: {project: string; files?: PlanningDocument[]}) {
  if (!files || files.length === 0) return null;
  return (
    <div className="planning-doc-list">
      {files.map((file) => (
        <span key={file.id} className="planning-doc-static" data-item-file={file.path}>
          <FileText />
          <strong>{file.title}</strong>
          {file.openable ? (
            <OpenButtons owner={`projects/${project}`} id={file.id} name={file.title} />
          ) : (
            <span>· {file.exists ? '열 수 없는 형식' : '파일 없음'}</span>
          )}
        </span>
      ))}
    </div>
  );
}

export function CriteriaTable({criteria}: {criteria: PlanningCriterion[]}) {
  if (criteria.length === 0) return null;
  return (
    <table className="planning-table">
      <thead>
        <tr>
          <th>지표</th>
          <th>단위</th>
          <th>조건</th>
          <th>방향</th>
          <th>목표</th>
        </tr>
      </thead>
      <tbody>
        {criteria.map((c, idx) => (
          <tr key={c.metric + idx}>
            <td>
              <code>{c.metric}</code>
            </td>
            <td>{formatValue(c.unit)}</td>
            <td>{formatValue(c.condition)}</td>
            <td>
              {c.direction === 'min' ? '최소화' : c.direction === 'max' ? '최대화' : '미확인'}
            </td>
            <td>{formatValue(c.target)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ProjectPlanning({project}: {project: Project}) {
  const [data, setData] = useState<PlanningPayload | null>(null);
  const [error, setError] = useState('');
  const [doc, setDoc] = useState<DocumentContent | null>(null);
  const [docError, setDocError] = useState('');
  const [loadingDoc, setLoadingDoc] = useState('');
  const etag = useRef('');

  async function refresh(force = false) {
    try {
      const headers: Record<string, string> = {'X-Portal-Planning': 'read'};
      if (!force && etag.current) headers['If-None-Match'] = etag.current;
      const res = await fetch(endpoint(project.id), {headers, cache: 'no-store'});
      if (res.status === 304) {
        setError('');
        return;
      }
      if (!res.ok) {
        setError('기획 파일을 읽을 수 없습니다.');
        return;
      }
      etag.current = res.headers.get('etag') || '';
      const payload = (await res.json()) as PlanningPayload;
      setData(payload);
      setError('');
    } catch {
      setError('기획 데이터를 불러오지 못했습니다.');
    }
  }

  useEffect(() => {
    etag.current = '';
    setData(null);
    setDoc(null);
    setDocError('');
    void refresh(true);
    const timer = window.setInterval(() => void refresh(false), 5000);
    return () => window.clearInterval(timer);
  }, [project.id]);

  async function openDocument(d: PlanningDocument) {
    if (!d.previewable) return;
    setLoadingDoc(d.id);
    setDocError('');
    try {
      const res = await fetch(
        endpoint(project.id) + '/documents/' + encodeURIComponent(d.id),
        {headers: {'X-Portal-Planning': 'read'}, cache: 'no-store'},
      );
      if (!res.ok) {
        let message = '문서를 열 수 없습니다.';
        try {
          const payload = (await res.json()) as {detail?: unknown};
          if (typeof payload.detail === 'string' && payload.detail.trim()) {
            message = payload.detail;
          }
        } catch {
          // Keep default error message when body is not JSON.
        }
        setDoc(null);
        setDocError(message);
        return;
      }
      setDoc((await res.json()) as DocumentContent);
    } catch {
      setDocError('문서를 불러오지 못했습니다.');
    } finally {
      setLoadingDoc('');
    }
  }

  if (error)
    return (
      <div className="planning-error" data-planning-error="">
        <Empty>{error}</Empty>
        <button className="button" onClick={() => void refresh(true)}>
          <RefreshCw />
          다시 시도
        </button>
      </div>
    );
  if (!data) return <p className="subtle">기획 자료를 불러오는 중…</p>;

  const products = data.items.filter((i) => i.type === 'product');
  const datasets = data.items.filter((i) => i.type === 'dataset');
  const commonItems = data.items.filter((i) => i.type !== 'product' && i.type !== 'dataset');
  const decById = new Map(data.decisions.map((d) => [d.id, d]));

  return (
    <div data-project-planning="">
      <div className="planning-banner row wrap">
        <span>
          계획·결정은 실험이나 완료의 증거가 아닌 참고 맥락입니다 · 원본{' '}
          <code>planning.yaml</code> · 갱신 {date(data.modified, true)}
        </span>
        <button className="quiet" onClick={() => void refresh(true)}>
          <RefreshCw />
          새로고침
        </button>
      </div>

      {data.issues.length > 0 && (
        <div className="planning-issues" role="status">
          <strong className="row">
            <AlertTriangle />
            선언 확인 필요 ({data.issues.length}건)
          </strong>
          <ul>
            {data.issues.map((msg, idx) => (
              <li key={idx}>{msg}</li>
            ))}
          </ul>
        </div>
      )}

      <Section>실험 계획 ({data.plans.length})</Section>
      {data.plans.length === 0 ? (
        <p className="subtle">등록된 계획이 없습니다.</p>
      ) : (
        <div className="planning-grid">
          {data.plans.map((p) => {
            const progressText = Object.entries(p.progress)
              .map(([st, n]) => `${display(statuses, st)} ${n}`)
              .join(' · ');
            return (
              <article className="planning-card" key={p.id} data-plan-id={p.id}>
                <div className="planning-card-head">
                  <code>{p.id}</code>
                  <strong>{p.title}</strong>
                  <Status value={p.status} />
                  {p.series_id && (
                    <span className="planning-badge">시리즈 {p.series_id}</span>
                  )}
                  {p.system_id && (
                    <span className="planning-badge">시스템 {p.system_id}</span>
                  )}
                  <GraphLink id={`plan:${project.id}/${p.id}`} />
                </div>
                {p.objective && <p>목적: {p.objective}</p>}
                {p.hypothesis && <p className="subtle">가설: {p.hypothesis}</p>}
                <CriteriaTable criteria={p.criteria} />
                {p.decisions.length > 0 && (
                  <div className="planning-meta">
                    <span>
                      근거 결정:{' '}
                      {p.decisions
                        .map((did) => {
                          const d = decById.get(did);
                          return d ? `${did} (${d.title})` : did;
                        })
                        .join(', ')}
                    </span>
                  </div>
                )}
                <div className="planning-meta">
                  <span>
                    연결된 실험: {p.experiments.length}건
                    {progressText ? ` (${progressText})` : ''}
                  </span>
                  <span>
                    지문 v{p.fingerprint_version} · <code>{p.plan_sha256.slice(0, 12)}</code>
                  </span>
                </div>
                {p.experiments.length > 0 && (
                  <div className="row wrap">
                    {p.experiments.map((exp) => (
                      <a className="button" key={exp.key} href={link('experiments', exp.key)}>
                        <code>{exp.experiment_id}</code>
                        <span>{exp.title}</span>
                        <Status value={exp.status} />
                        {exp.plan_changed && (
                          <span className="planning-badge" data-tone="warn">
                            계획이 변경됨
                          </span>
                        )}
                      </a>
                    ))}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      <Section>결정 기록 ({data.decisions.length})</Section>
      {data.decisions.length === 0 ? (
        <p className="subtle">등록된 결정이 없습니다.</p>
      ) : (
        <div className="planning-grid">
          {data.decisions.map((d) => (
            <article className="planning-card" key={d.id} data-decision-id={d.id}>
              <div className="planning-card-head">
                <code>{d.id}</code>
                <strong>{d.title}</strong>
                <Status value={d.status} />
                <GraphLink id={`decision:${project.id}/${d.id}`} />
              </div>
              <div className="planning-meta">
                <span>결정일: {d.decided_at ? date(d.decided_at) : '미확인'}</span>
                {d.supersedes.length > 0 && (
                  <span>이전 결정 대체: {d.supersedes.join(', ')}</span>
                )}
                {d.items.length > 0 && <span>참고 항목: {d.items.join(', ')}</span>}
              </div>
              {d.reason && <p>{d.reason}</p>}
              {d.documents.length > 0 && (
                <div className="planning-doc-list">
                  {d.documents.map((item) =>
                    item.previewable ? (
                      <span key={item.id} className="row wrap">
                        <button
                          className="button"
                          disabled={loadingDoc === item.id}
                          onClick={() => void openDocument(item)}
                        >
                          <FileText />
                          <span>{item.title}</span>
                          <code>{item.path}</code>
                        </button>
                        {item.openable && (
                          <OpenButtons
                            owner={`projects/${project.id}`}
                            id={item.id}
                            name={item.title}
                          />
                        )}
                      </span>
                    ) : (
                      <span
                        key={item.id}
                        className="planning-doc-static"
                        data-doc-static={item.path}
                      >
                        <FileText />
                        <strong>{item.title}</strong>
                        <code>{item.path}</code>
                        {item.openable ? (
                          <OpenButtons
                            owner={`projects/${project.id}`}
                            id={item.id}
                            name={item.title}
                          />
                        ) : (
                          <span>· {item.note || '미리보기 없음'}</span>
                        )}
                      </span>
                    ),
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
      )}

      {docError && <p className="hint">{docError}</p>}
      {doc && (
        <section className="planning-doc-viewer" data-planning-doc="">
          <div className="row wrap">
            <strong>{doc.title}</strong>
            <code>{doc.path}</code>
            <button className="quiet" onClick={() => setDoc(null)}>
              <X />
              닫기
            </button>
          </div>
          {doc.text !== null ? (
            doc.path.toLowerCase().endsWith('.md') ? (
              <Paper text={doc.text} />
            ) : (
              <pre>{doc.text}</pre>
            )
          ) : (
            <p className="subtle">{doc.note || '미리보기 없음'}</p>
          )}
        </section>
      )}

      {products.length > 0 && (
        <>
          <Section>제품 조사 ({products.length})</Section>
          <div className="planning-grid">
            {products.map((it) => (
              <article className="planning-card" key={it.id} data-item-id={it.id}>
                <div className="planning-card-head">
                  <Cpu />
                  <code>{it.id}</code>
                  <strong>{it.title}</strong>
                  <Status value={it.status} />
                </div>
                <div className="planning-meta">
                  <span>확인일: {it.checked_at ? date(it.checked_at) : '미확인'}</span>
                </div>
                {it.reason && <p>{it.reason}</p>}
                {it.fields && Object.keys(it.fields).length > 0 && (
                  <table className="planning-table">
                    <thead>
                      <tr>
                        <th>항목</th>
                        <th>값</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(it.fields).map(([k, v]) => (
                        <tr key={k}>
                          <td>
                            <code>{k}</code>
                          </td>
                          <td>{formatValue(v)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                <SourcesBlock sources={it.sources} />
                <ItemFiles project={project.id} files={it.files} />
              </article>
            ))}
          </div>
        </>
      )}

      {datasets.length > 0 && (
        <>
          <Section>데이터셋 조사 ({datasets.length})</Section>
          <div className="planning-grid">
            {datasets.map((it) => (
              <article className="planning-card" key={it.id} data-item-id={it.id}>
                <div className="planning-card-head">
                  <Database />
                  <code>{it.id}</code>
                  <strong>{it.title}</strong>
                  <Status value={it.status} />
                  {it.dataset_id && (
                    <span className="planning-badge">dataset_id: {it.dataset_id}</span>
                  )}
                </div>
                <div className="planning-meta">
                  <span>확인일: {it.checked_at ? date(it.checked_at) : '미확인'}</span>
                </div>
                {it.reason && <p>{it.reason}</p>}
                <SourcesBlock sources={it.sources} />
                <ItemFiles project={project.id} files={it.files} />
              </article>
            ))}
          </div>
        </>
      )}

      {commonItems.length > 0 && (
        <>
          <Section>기타 조사 항목 ({commonItems.length})</Section>
          <div className="planning-grid">
            {commonItems.map((it) => (
              <article className="planning-card" key={it.id} data-item-id={it.id}>
                <div className="planning-card-head">
                  <BookOpen />
                  <code>{it.id}</code>
                  <span className="planning-badge">{display(itemTypes, it.type)}</span>
                  <strong>{it.title}</strong>
                  <Status value={it.status} />
                </div>
                <div className="planning-meta">
                  <span>확인일: {it.checked_at ? date(it.checked_at) : '미확인'}</span>
                </div>
                {it.reason && <p>{it.reason}</p>}
                {it.fields && Object.keys(it.fields).length > 0 && (
                  <div className="planning-meta">
                    {Object.entries(it.fields).map(([k, v]) => (
                      <span key={k}>
                        {k}: {formatValue(v)}
                      </span>
                    ))}
                  </div>
                )}
                <SourcesBlock sources={it.sources} />
                <ItemFiles project={project.id} files={it.files} />
              </article>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
