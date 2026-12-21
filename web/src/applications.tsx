import {useEffect, useState} from 'react';
import {Controls} from './control.tsx';
import {NewTab, LaunchWarning, useWebAccess} from './web-access.tsx';
import {
  Activity,
  ChevronRight,
  FlaskConical,
  Maximize2,
  Minimize2,
  MonitorPlay,
  RefreshCw,
  Router,
  Waypoints,
  X,
} from 'lucide-react';
import {bytes, link, type Storage} from './model.ts';
import {intervals, useMonitor} from './monitor.tsx';
import {
  applicationPath,
  counts,
  canOpenRequested,
  type OpenRequest,
  duration,
  matchesFilter,
  serviceFor,
  serviceLabels,
  stateFor,
  status,
  verifiedUrl,
  type Application,
  type Service,
  type State,
} from './services.ts';
import {Empty, Expandable, Facts, Head, Section, Select, usePortal} from './ui.tsx';

const missing = '미확인';
function stamp(value?: string) {
  if (!value) return missing;
  const time = new Date(value);
  return Number.isFinite(time.valueOf()) ? time.toLocaleString('sv-SE') : value;
}
function numeric(value: number | undefined, unit: string) {
  return value == null || !Number.isFinite(value)
    ? missing
    : value.toLocaleString('en', {maximumFractionDigits: 2}) + unit;
}
function Badge({state}: {state: State}) {
  const value = status(state);
  return (
    <span className="status" data-status={value}>
      <i />
      {serviceLabels[value]}
    </span>
  );
}
function Retry() {
  const {pending, retry} = useMonitor();
  return (
    <button data-action="retry" onClick={retry} disabled={pending}>
      <RefreshCw />
      {pending ? '조회 중' : '상태 다시 확인'}
    </button>
  );
}
function Unavailable() {
  const {data, failed, pending} = useMonitor();
  return (
    <p className="hint">
      {pending
        ? '서버 상태를 확인하는 중입니다.'
        : failed
          ? '서비스 상태를 읽지 못했습니다. 실험과 저장된 결과는 계속 탐색할 수 있습니다.'
          : data.error || '등록된 항목이 없습니다.'}
    </p>
  );
}
export function StatusLinks({storage}: {storage: Storage[]}) {
  const {data, failed} = useMonitor();
  const {running, attention, unknown, jobs} = counts(data);
  const external = storage.filter((s) => s.external);
  const connected = external.filter((s) => s.status === 'connected').length;
  const known = external.filter(
    (s) => s.status === 'connected' || s.status === 'disconnected',
  ).length;
  const ready = !failed && data.services.length;
  return (
    <nav className="row status-links" aria-label="시스템 요약">
      <a href="#/services?filter=running" data-status-link="running">
        정상 {ready ? running : '—'}
      </a>
      <a href="#/services?filter=attention" data-status-link="attention">
        주의 {ready ? attention : '—'}
      </a>
      <a href="#/services?filter=unknown" data-status-link="unknown">
        미확인 {data.services.length ? unknown : '—'}
      </a>
      <a href="#/services?filter=jobs" data-status-link="jobs">
        실행 작업 {jobs ?? missing}
      </a>
      <a href={link('storage', '', {device: external[0]?.id})} data-status-link="external">
        외장{' '}
        {known
          ? connected + '개 연결' + (known < external.length ? ' · 일부 미확인' : '')
          : missing}
      </a>
    </nav>
  );
}
export function AreaOverview() {
  const {catalog} = usePortal();
  const {data} = useMonitor();
  const areas = [
    ['systems', '시스템', 'system', Router],
    ['simulations', '시뮬레이션', 'simulation', Waypoints],
  ] as const;
  return (
    <nav aria-label="작업 영역" className="area-overview">
      <div data-overview-area="experiments">
        <a className="row" href="#/experiments">
          <FlaskConical />
          실험
          <ChevronRight />
        </a>
        {catalog.experiments.slice(0, 2).map((e) => (
          <a key={e.key} className="clip" href={link('experiments', e.key)}>
            {e.title}
          </a>
        ))}
        {!catalog.experiments.length && <small>등록된 실험 없음</small>}
      </div>
      {areas.map(([page, title, kind, Icon]) => {
        const items = data.applications.filter((app) => app.kind === kind);
        return (
          <div data-overview-area={page} key={page}>
            <a className="row" href={link(page)}>
              <Icon />
              {title}
              <ChevronRight />
            </a>
            {items.map((app) => (
              <a className="row" key={app.id} href={applicationPath(app)}>
                {app.title}
                <Badge state={stateFor(data, app.service_id)} />
              </a>
            ))}
            {!items.length && <small>등록 정보 미확인</small>}
          </div>
        );
      })}
    </nav>
  );
}
function ServiceList({items}: {items: Service[]}) {
  const {data} = useMonitor();
  if (!items.length) return <Empty>조건에 맞는 서비스가 없습니다.</Empty>;
  return (
    <div className="scroll">
      <table className="services-table">
        <thead>
          <tr>
            <th>서비스</th>
            <th>상태</th>
            <th>CPU</th>
            <th>메모리</th>
            <th>응답 시간</th>
            <th>최종 확인</th>
          </tr>
        </thead>
        <tbody>
          {items.map((service) => {
            const state = stateFor(data, service.id);
            return (
              <tr key={service.id} data-service={service.id}>
                <th>
                  <a href={link('services', service.id)}>
                    {service.title}
                    <small>
                      {service.id} {service.port ? '· ' + service.port : ''}
                    </small>
                  </a>
                </th>
                <td>
                  <Badge state={state} />
                </td>
                <td>{numeric(state.cpu_percent, '%')}</td>
                <td>{bytes(state.memory_bytes)}</td>
                <td>{numeric(state.latency_ms, ' ms')}</td>
                <td>{stamp(state.checked_at)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
function AppSignals({app}: {app: Application}) {
  const {data} = useMonitor();
  if (!app.signals) return null;
  const watcher = stateFor(data, app.signals.collector),
    api = stateFor(data, app.signals.api);
  return (
    <section data-app-signals="">
      <Section>{app.title} 운영 상태</Section>
      <Facts
        rows={[
          ['수집 감독', <Badge state={watcher} />],
          ['마지막 수신', stamp(watcher.last_message_at || api.last_message_at)],
          ['데이터베이스', api.database || watcher.database || missing],
          ['마지막 LLM 분석', stamp(api.last_analysis_at || watcher.last_analysis_at)],
        ]}
      />
      <small>
        API 응답과 수집 감독 프로세스의 실행 여부만으로 메시지 수신, 데이터베이스 또는 LLM
        분석의 성공을 판단하지 않습니다.
      </small>
    </section>
  );
}
function EmbeddedApp({
  request,
  consume,
  app,
  service,
  state,
}: {
  request?: OpenRequest;
  consume: () => void;
  app: Application;
  service?: Service;
  state: State;
}) {
  const [open, setOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [revision, setRevision] = useState(0);
  const access = useWebAccess(service, state);
  async function show(refresh = false) {
    if (await access.verify(true)) {
      if (refresh) setRevision((v) => v + 1);
      else setOpen(true);
    } else {
      setExpanded(false);
      setOpen(false);
    }
  }
  const url = verifiedUrl(service, state);
  const allowed = url && service?.capabilities.includes('embed') && state.embed === 'allowed';
  useEffect(() => {
    if (allowed && canOpenRequested(request, state)) {
      consume();
      void show();
    }
  }, [request, allowed, state.management?.generation]);
  return (
    <>
      <LaunchWarning service={service} />
      <div className="row wrap app-launch">
        <Badge state={state} />
        <button
          className="accent"
          data-action="open-app"
          disabled={!allowed || open || access.busy}
          onClick={() => show()}
        >
          <MonitorPlay />
          포털에서 열기
        </button>
        <NewTab service={service} state={state} url={url} />
        <Retry />
        <a className="button" href={link('services', app.service_id)}>
          서비스 상세
        </a>
      </div>
      {access.message}
      {!url ? (
        <p className="hint">
          {state.status === 'stopped'
            ? '기존 앱이 실행 중이지 않습니다. 실행 안내를 확인한 뒤 상태를 다시 조회하세요.'
            : '대상 서버의 신원과 응답을 확인할 수 없어 연결을 차단했습니다.'}{' '}
          {state.error}
        </p>
      ) : !allowed ? (
        <p className="hint">
          {state.embed === 'blocked'
            ? '독립 앱의 보안 설정이 내부 표시를 차단합니다.'
            : '내부 표시 허용 여부가 확인되지 않았습니다.'}{' '}
          새 탭으로 확인하세요.
        </p>
      ) : null}
      {allowed && open && (
        <Expandable
          expanded={expanded}
          close={() => setExpanded(false)}
          title={app.title}
          cls="app-window"
        >
          {expanded && <LaunchWarning service={service} />}
          <div className="row wrap frame-tools">
            <strong>{app.title}</strong>
            <Badge state={state} />
            <button
              data-action="app-refresh"
              disabled={access.busy}
              onClick={() => show(true)}
            >
              <RefreshCw />
              새로고침
            </button>
            <button
              data-action={expanded ? 'restore' : 'maximize'}
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? (
                <>
                  <Minimize2 />
                  복귀
                </>
              ) : (
                <>
                  <Maximize2 />
                  최대화
                </>
              )}
            </button>
            <NewTab service={service} state={state} url={url} />
            <button
              data-action="close-app"
              onClick={() => {
                access.cancel();
                setExpanded(false);
                setOpen(false);
              }}
            >
              <X />
              화면 닫기
            </button>
          </div>
          <iframe
            key={revision}
            data-app-frame={app.id}
            title={app.title}
            src={url}
            sandbox="allow-scripts allow-same-origin"
            referrerPolicy="no-referrer"
          />
          <small>
            기존 앱의 화면입니다. 내부 동작은 실제 시스템에 적용될 수 있습니다. 표시되지
            않으면 새 탭으로 여세요.
          </small>
        </Expandable>
      )}
    </>
  );
}
function ApplicationDetail({app}: {app: Application}) {
  const [request, setRequest] = useState<OpenRequest>();
  const {data} = useMonitor();
  const {catalog} = usePortal();
  const service = serviceFor(data, app);
  const state = stateFor(data, app.service_id);
  const items = data.services.filter((s) => s.application_id === app.id);
  return (
    <section data-application={app.id}>
      <Head>{app.title}</Head>
      <p>{app.description}</p>
      <EmbeddedApp
        request={request}
        consume={() => setRequest(undefined)}
        key={[
          app.id,
          state.pid,
          state.started_at,
          state.port,
          service?.port,
          service?.capabilities.includes('embed'),
          service?.capabilities.includes('open'),
          state.verified,
          state.embed,
          state.responding,
          service?.url,
          state.status,
        ].join('|')}
        {...{app, service, state}}
      />
      {service && (
        <Controls
          key={service.id}
          service={service}
          state={state}
          requestOpen={(generation) => setRequest({generation, expires: Date.now() + 30000})}
        />
      )}
      <AppSignals app={app} />
      <Section href="#/services">관련 서비스</Section>
      <ServiceList items={items} />
      <Section>앱 정보</Section>
      <Facts
        rows={[
          ['실행 위치', <code>{app.path}</code>],
          ['실행 안내', <code>{app.documentation}</code>],
          ['연결 상태', <Badge state={state} />],
          ['마지막 확인', stamp(state.checked_at)],
          ['실행 환경', service?.environment || missing],
          ['실행 작업', state.jobs ?? missing],
          [
            '프로젝트',
            app.project_id && <a href={link('projects', app.project_id)}>{app.project_id}</a>,
          ],
        ]}
      />
      {!!app.experiment_keys?.length && (
        <>
          <Section>관련 실험</Section>
          <div className="file-list">
            {app.experiment_keys.map((key) => {
              const exp = catalog.experiments.find((e) => e.key === key);
              return exp ? (
                <a key={key} className="row" href={link('experiments', key)}>
                  <code>{exp.experiment_id}</code>
                  <span className="clip">{exp.title}</span>
                  <ChevronRight />
                </a>
              ) : (
                <p key={key}>{key} · 색인 미등록</p>
              );
            })}
          </div>
        </>
      )}
    </section>
  );
}
export function Applications() {
  const {route} = usePortal();
  const {data, failed} = useMonitor();
  const system = route.page === 'systems';
  const items = data.applications.filter(
    (a) => a.kind === (system ? 'system' : 'simulation'),
  );
  const selected = items.find((a) => a.id === route.id);
  if (selected) return <ApplicationDetail key={selected.id} app={selected} />;
  return (
    <>
      <Head actions={<Retry />}>{system ? '시스템' : '시뮬레이션'}</Head>
      {route.id && items.length > 0 && <p className="hint">등록되지 않은 앱입니다.</p>}
      {(!items.length || failed) && <Unavailable />}
      {items.map((app) => (
        <a
          className="app-entry"
          key={app.id}
          data-application={app.id}
          href={applicationPath(app)}
        >
          <div className="row">
            {system ? <Router /> : <Waypoints />}
            <strong>{app.title}</strong>
            <Badge state={stateFor(data, app.service_id)} />
            <ChevronRight />
          </div>
          <p>{app.description}</p>
          <code>{app.path}</code>
        </a>
      ))}
    </>
  );
}
function Trend({
  state,
  field,
  title,
}: {
  state: State;
  field: 'cpu_percent' | 'memory_bytes' | 'latency_ms';
  title: string;
}) {
  const rows = state.history.slice(-60);
  const values = rows.flatMap((r) => (r[field] == null ? [] : [r[field]!]));
  const max = Math.max(1, ...values);
  function format(value: number) {
    return field === 'memory_bytes'
      ? bytes(value)
      : numeric(value, field === 'cpu_percent' ? '%' : ' ms');
  }
  return (
    <div className="trend">
      <strong>{title}</strong>
      {values.length < 2 ? (
        <p>관측값 {values.length}개 · 추이 미확인</p>
      ) : (
        <>
          <svg viewBox="0 0 240 65" role="img" aria-label={title + ' 추이'}>
            {rows.map((row, i) => {
              const value = row[field],
                before = rows[i - 1]?.[field];
              if (value == null) return null;
              const x = (i: number) => 4 + (i * 232) / (rows.length - 1);
              const y = (n: number) => 60 - (55 * n) / max;
              return (
                <g key={i}>
                  {before != null && (
                    <line x1={x(i - 1)} x2={x(i)} y1={y(before)} y2={y(value)} />
                  )}
                  <circle cx={x(i)} cy={y(value)} r="2">
                    <title>{stamp(row.at) + ' · ' + format(value)}</title>
                  </circle>
                </g>
              );
            })}
          </svg>
          <small>
            최저 {format(Math.min(...values))} · 최고 {format(Math.max(...values))}
          </small>
        </>
      )}
    </div>
  );
}
function Log({service}: {service: Service}) {
  const [lines, setLines] = useState<string[]>();
  const [failed, setFailed] = useState(false);
  if (!service.capabilities.includes('logs'))
    return <p>{service.log || '승인된 로그가 없습니다.'}</p>;
  async function load() {
    setFailed(false);
    try {
      const response = await fetch(
        '/api/services/' + encodeURIComponent(service.id) + '/log',
        {cache: 'no-store'},
      );
      if (!response.ok) throw Error();
      const payload = await response.json();
      if (
        !Array.isArray(payload.lines) ||
        !payload.lines.every((x: unknown) => typeof x === 'string')
      )
        throw Error();
      setLines(payload.lines);
    } catch {
      setFailed(true);
    }
  }
  return (
    <>
      <button onClick={load}>허용 상태 코드 보기</button>
      {failed ? (
        <p>읽을 수 없습니다.</p>
      ) : (
        lines && <pre>{lines.join('\n') || '기록이 없습니다.'}</pre>
      )}
    </>
  );
}
function ServiceDetail({service}: {service: Service}) {
  const {data} = useMonitor();
  const state = stateFor(data, service.id);
  const app = data.applications.find((a) => a.id === service.application_id);
  const errors = [...new Set([state.error, ...state.errors].filter(Boolean))];
  const url = verifiedUrl(service, state);
  return (
    <section data-service-detail={service.id}>
      <LaunchWarning service={service} />
      <Head
        actions={
          <>
            <NewTab service={service} state={state} url={url} />
            <Retry />
          </>
        }
      >
        {service.title}
      </Head>
      <div className="row wrap">
        <Badge state={state} />
        <code>{service.id}</code>
        <small>확인 {stamp(state.checked_at)}</small>
      </div>
      <p>{service.description}</p>
      <Controls key={service.id} service={service} state={state} />
      {app && (
        <a className="button" href={applicationPath(app)}>
          {app.title} 열람
          <ChevronRight />
        </a>
      )}
      {service.project_id && (
        <a className="button" href={link('projects', service.project_id)}>
          연구 프로젝트
          <ChevronRight />
        </a>
      )}
      <Section>실행 상태</Section>
      <Facts
        rows={[
          ['신원 확인', state.verified ? '확인됨' : '확인 안 됨'],
          ['프로세스 ID', state.pid ?? missing],
          ['포트', state.port ?? service.port ?? '해당 없음'],
          ['CPU', numeric(state.cpu_percent, '%')],
          ['메모리', bytes(state.memory_bytes)],
          ['가동 시간', duration(state.uptime_seconds)],
          [
            '응답',
            state.responding === undefined
              ? missing
              : state.responding
                ? '응답 있음'
                : '응답 없음',
          ],
          ['응답 시간', numeric(state.latency_ms, ' ms')],
          ['실행 작업', state.jobs ?? missing],
        ]}
      />
      <Section>최근 추이</Section>
      <div className="trends">
        <Trend title="CPU" field="cpu_percent" state={state} />
        <Trend title="메모리" field="memory_bytes" state={state} />
        <Trend title="응답 시간" field="latency_ms" state={state} />
      </div>
      {state.history.length > 0 && (
        <small>
          {stamp(state.history[0].at)} ~ {stamp(state.history.at(-1)?.at)} · 관측 순서
        </small>
      )}
      {app && <AppSignals app={app} />}
      <Section>등록 정보</Section>
      <Facts
        rows={[
          ['유형', service.type],
          ['실행 위치', <code>{service.cwd}</code>],
          ['환경', service.environment],
          ['실행 파일', service.identity.executable],
          ['등록 주소', service.url || (service.host && service.host + ':' + service.port)],
          ['상태 경로', service.health?.path],
          ['확인 간격', service.interval + '초'],
          ['제한 시간', service.timeout + '초'],
          [
            '권한',
            state.management && !state.management.blocked
              ? '조회 및 승인된 제어'
              : '상태 조회',
          ],
          ['안내 문서', <code>{service.documentation}</code>],
          [
            '의존 서비스',
            service.dependencies.length
              ? service.dependencies.map((id) => (
                  <a key={id} className="button" href={link('services', id)}>
                    {id}
                  </a>
                ))
              : '등록 없음',
          ],
        ]}
      />
      <Section>최근 오류</Section>
      {errors.length ? (
        errors.map((msg, i) => (
          <p key={i} className="hint">
            {msg}
          </p>
        ))
      ) : (
        <p>수신한 오류 기록이 없습니다.</p>
      )}
      <Section>허용 로그</Section>
      <Log service={service} />
    </section>
  );
}
export function Services() {
  const {route} = usePortal();
  const {data, failed} = useMonitor();
  const service = data.services.find((s) => s.id === route.id);
  const filter = route.query.get('filter') || '';
  if (service)
    return (
      <>
        {failed && <Unavailable />}
        <ServiceDetail service={service} />
      </>
    );
  return (
    <>
      <Head actions={<Retry />}>서비스</Head>
      {!data.services.length || failed ? <Unavailable /> : null}
      {route.id && data.services.length > 0 && (
        <p className="hint">등록되지 않은 서비스입니다.</p>
      )}
      {data.services.length > 0 && (
        <>
          <div className="filters row wrap">
            <Select
              title="서비스 상태"
              empty="전체 상태"
              value={filter}
              options={[
                ['running', '정상'],
                ['attention', '주의 · 응답 없음'],
                ['unknown', '미확인'],
                ['stopped', '중지'],
                ['starting', '시작 중'],
                ['stopping', '종료 중'],
                ['failed', '실패'],
                ['jobs', '실행 작업 있음'],
              ]}
              select={(filter) => (location.hash = link('services', '', {filter}))}
            />
            <small>
              서비스 상태는 마지막 조회 결과입니다. 실행 작업은 확인된 수만 표시합니다.
            </small>
          </div>
          <ServiceList
            items={data.services.filter((service) =>
              matchesFilter(stateFor(data, service.id), filter),
            )}
          />
        </>
      )}
    </>
  );
}
export function Settings() {
  const {poll, setPoll, data} = useMonitor();
  return (
    <>
      <Head>설정</Head>
      <Section>서비스 조회</Section>
      <label className="row wrap">
        브라우저 조회 간격
        <select data-poll-interval="" value={poll} onChange={(e) => setPoll(+e.target.value)}>
          {intervals.map((value) => (
            <option value={value} key={value}>
              {value ? value + '초' : '수동 조회'}
            </option>
          ))}
        </select>
      </label>
      <p>
        이 브라우저에만 저장됩니다. 숨겨진 탭에서는 자동 조회를 멈춥니다. 각 서비스의 실제
        확인 간격은 등록 정보에서 정합니다. 수동 조회는 최초 목록을 읽은 후 사용자가 요청할
        때만 서버에 연결합니다. 기존 앱 열기와 새로고침에는 항상 신원 확인이 필요합니다.
      </p>
      <Section>등록 서비스</Section>
      {data.services.map((service) => (
        <a className="row settings-link" key={service.id} href={link('services', service.id)}>
          <Activity />
          {service.title}
          <small>{service.interval}초</small>
          <ChevronRight />
        </a>
      ))}
      <Section>로컬 범위</Section>
      <p>
        명시적으로 신뢰한 서비스만 로컬 인증 후 시작하거나 종료할 수 있습니다. 실험 실행,
        저장장치 연결, 운영 설정 변경은 각 앱에서 처리합니다.
      </p>
    </>
  );
}
