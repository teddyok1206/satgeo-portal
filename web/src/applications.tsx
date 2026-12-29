import {Measurement, Stamp, numeric, stamp, missing, useServiceInfo} from './observation.tsx';
import {registry} from './registry.generated.ts';
import {Fragment, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {MotionSettings, useMotion} from './motion/provider.tsx';
import {entrance} from './motion/presets.ts';
import {play} from './motion/transitions.ts';
import {Controls} from './control.tsx';
import {ArchivePanel} from './archive-panel.tsx';
import {LibraryPanel, useSystemLibrary} from './library.tsx';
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
  frameSandbox,
  matchesFilter,
  serviceFor,
  serviceLabels,
  observationLabels,
  stateFor,
  status,
  verifiedUrl,
  type Application,
  type Service,
  type State,
} from './services.ts';
import {Empty, Expandable, Facts, Head, Section, Select, Tabs, usePortal} from './ui.tsx';

function cycleSummary(cycle: State['cycle']) {
  if (!cycle) return;
  const result = {ok: '성공', failed: '실패', pending: '진행 중', unknown: '미확인'};
  const label = cycle.phase === 'busy' ? '시작' : '최근 완료';
  return [
    label + ' ' + stamp(cycle.at),
    result[cycle.outcome] || missing,
    '주기 ' + duration(cycle.interval_seconds),
    cycle.overdue ? '예정 시간 초과' : undefined,
  ]
    .filter(Boolean)
    .join(' · ');
}
function Badge({state}: {state: State}) {
  const value = status(state);
  const processing = value === 'running' && (state.jobs ?? 0) > 0;
  const motion = useMotion();
  const badge = useRef<HTMLSpanElement>(null);
  const previous = useRef(value);
  // A fresh observation of the same state must never replay the emphasis.
  useLayoutEffect(() => {
    const before = previous.current;
    previous.current = value;
    if (value === before || !badge.current) return;
    const outage = ['unreachable', 'failed', 'degraded'];
    const recovered = value === 'running' && outage.includes(before);
    if (!recovered && !outage.includes(value)) return;
    const effect = play(
      badge.current,
      {
        token: recovered ? 'medium' : 'extended',
        frames: [
          {backgroundColor: 'color-mix(in srgb, currentColor 18%, transparent)'},
          {backgroundColor: 'transparent'},
        ],
      },
      motion,
    );
    return () => effect?.cancel();
  }, [value, motion]);
  return (
    <span
      ref={badge}
      className="status"
      data-status={value}
      data-processing={processing || undefined}
    >
      <i aria-hidden="true" />
      {state.stale
        ? '확인 만료'
        : state.process_only && state.verified
          ? '프로세스 확인 · 기능 미확인'
          : serviceLabels[value]}
      {processing && <span className="service-work">작업 {state.jobs}</span>}
    </span>
  );
}
function Retry() {
  const {pending, retry, data} = useMonitor();
  return (
    <button data-action="retry" onClick={retry} disabled={pending}>
      <RefreshCw />
      {pending ? '조회 중' : data.observation ? '목록 새로고침' : '상태 다시 확인'}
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
      <a
        href="#/services?filter=attention"
        data-status-link="attention"
        data-active={ready && attention > 0 ? true : undefined}
      >
        주의 {ready ? attention : '—'}
      </a>
      <a href="#/services?filter=unknown" data-status-link="unknown">
        미확인 {data.services.length ? unknown : '—'}
      </a>
      <a href="#/services?filter=jobs" data-status-link="jobs">
        실행 작업 {jobs ?? <Measurement label="작업 수" value={missing} />}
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
                {app.archive ? (
                  <small>{data.observation?.notes[app.id]?.label || '저장 기록'}</small>
                ) : (
                  <Badge state={stateFor(data, app.service_id)} />
                )}
              </a>
            ))}
            {!items.length && <small>등록 정보 미확인</small>}
          </div>
        );
      })}
    </nav>
  );
}
function VerifyButton({service}: {service: Service}) {
  const {data, check, checking} = useMonitor();
  if (!service.observation) return <Retry />;
  const state = stateFor(data, service.id);
  const pending = checking.has(service.id);
  const blocked = service.observation === 'blocked';
  return (
    <span className="service-check">
      <button
        data-action="verify-service"
        aria-label={service.title + ' 개별 확인'}
        disabled={pending || blocked}
        onClick={() => check(service)}
      >
        <RefreshCw />
        {pending ? '확인 중' : blocked ? '조회 보류' : '개별 확인'}
      </button>
      <small>
        {service.operational || service.managed_display
          ? state.management?.actions?.length
            ? '인증 후 제어'
            : '제어 잠김'
          : '제어 불가'}
      </small>
      <small className="check-feedback" role="status">
        {pending
          ? ''
          : state.error ||
            (!blocked && state.checked_at
              ? service.observation === 'process' && state.verified
                ? '프로세스 확인 · 기능 미확인'
                : serviceLabels[status(state)]
              : '')}
      </small>
    </span>
  );
}
function ObservationSummary({app}: {app: Application}) {
  const {data} = useMonitor();
  const note = data.observation?.notes[app.id];
  return note ? (
    <aside className="observation-note">
      <strong>{note.label}</strong>
      <p>{note.detail}</p>
    </aside>
  ) : null;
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
            {data.observation && <th>확인 및 권한</th>}
            <th className="meter-value">CPU</th>
            <th className="meter-value">메모리</th>
            <th className="meter-value">응답 시간</th>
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
                  {service.observation && (
                    <small>{observationLabels[service.observation]}</small>
                  )}
                  {state.pid && <small>PID {state.pid}</small>}
                  {state.child_pid && <small>수집기 PID {state.child_pid}</small>}
                  {service.observation && service.capabilities.includes('jobs') && (
                    <small>작업 {state.jobs ?? missing}</small>
                  )}
                </td>
                {data.observation && (
                  <td>
                    <VerifyButton service={service} />
                  </td>
                )}
                <td className="meter-value">
                  <Measurement label="CPU" value={numeric(state.cpu_percent, '%')} />
                </td>
                <td className="meter-value">
                  <Measurement label="메모리" value={bytes(state.memory_bytes)} />
                </td>
                <td className="meter-value">
                  <Measurement label="응답 시간" value={numeric(state.latency_ms, ' ms')} />
                </td>
                <td>
                  <Stamp iso={state.checked_at} label="최종 확인" />
                  {state.updated_at && (
                    <small>
                      자료 <Stamp iso={state.updated_at} label="자료 갱신" />
                    </small>
                  )}
                </td>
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
          ['수집기 PID', watcher.child_pid],
          ['감독 확인 시각', watcher.checked_at ? stamp(watcher.checked_at) : undefined],
          ['API 확인 시각', api.checked_at ? stamp(api.checked_at) : undefined],
          ['마지막 수신', stamp(watcher.last_message_at || api.last_message_at)],
          ['데이터베이스', api.database || watcher.database || missing],
          ['마지막 LLM 분석 · 수동', stamp(api.last_analysis_at || watcher.last_analysis_at)],
        ]}
      />
      <small>
        API 응답과 수집 감독 프로세스의 실행 여부만으로 메시지 수신, 데이터베이스 또는 LLM
        분석의 성공을 판단하지 않습니다. 수동 분석의 경과 시간은 수집 상태와 독립적입니다.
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
  const {checking, check} = useMonitor();
  const displayId =
    service?.operational || service?.observation === 'display' ? service.id : undefined;
  // Keep only the visible, explicitly opened local display alive. No fleet probes.
  useEffect(() => {
    if (!open || !displayId || !service) return;
    const refreshDisplay = () => {
      if (!document.hidden) check(service);
    };
    const timer = window.setInterval(refreshDisplay, service.interval * 500);
    document.addEventListener('visibilitychange', refreshDisplay);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshDisplay);
    };
  }, [open, displayId, service?.interval, check]);
  const verifying = !!service?.observation && checking.has(service.id);
  const launcher = useRef<HTMLButtonElement>(null);
  const tools = useRef<HTMLDivElement>(null);
  const motion = useMotion();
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
  // Only the shell controls move. Closing or losing authorization removes the frame immediately.
  const presentation = allowed && open ? (expanded ? 'maximized' : 'inline') : 'closed';
  const lastPresentation = useRef(presentation);
  useEffect(() => {
    if (lastPresentation.current === presentation) return;
    lastPresentation.current = presentation;
    if (!allowed) return;
    const target = presentation === 'closed' ? launcher.current : tools.current;
    if (!target) return;
    if (presentation === 'closed') target.focus();
    else if (presentation === 'inline') {
      // Keep the global bar fixed when an inner frame opens or returns from a dialog.
      const workspace = target.closest('main');
      if (workspace) {
        workspace.scrollBy({
          top: target.getBoundingClientRect().top - workspace.getBoundingClientRect().top - 4,
          behavior: 'instant',
        });
      }
      target
        .querySelector<HTMLElement>('[data-action=maximize]')
        ?.focus({preventScroll: true});
    }
    const effect = play(target, entrance(motion, presentation === 'closed'), motion);
    return () => effect?.cancel();
  }, [presentation, allowed, motion]);
  useEffect(() => {
    if (allowed && canOpenRequested(request, state)) {
      consume();
      void show();
    }
  }, [request, allowed, state.management?.generation, state.status]);
  const recheck = service?.observation ? <VerifyButton service={service} /> : <Retry />;
  return (
    <>
      <LaunchWarning service={service} />
      <div className="row wrap app-launch" data-open={presentation !== 'closed'}>
        <Badge state={state} />
        <button
          className="primary"
          ref={launcher}
          data-action="open-app"
          aria-expanded={presentation !== 'closed'}
          disabled={!allowed || open || access.busy || verifying}
          onClick={() => show()}
        >
          <MonitorPlay />
          포털에서 열기
        </button>
        <NewTab service={service} state={state} url={url} />
        {presentation === 'closed' && recheck}
        <a className="button" href={link('services', app.service_id)}>
          서비스 상세
        </a>
      </div>
      {access.message}
      {verifying ? (
        <p className="hint" role="status">
          서버를 확인하는 중입니다.
        </p>
      ) : !url ? (
        <p className="hint">
          {state.status === 'stopped'
            ? service?.operational
              ? '서비스 제어에서 서버를 시작하세요.'
              : service?.observation
                ? '표시 서버가 중지되어 있습니다. 별도 실행 도구의 상태를 확인하세요.'
                : '기존 앱이 실행 중이지 않습니다. 실행 안내를 확인한 뒤 상태를 다시 조회하세요.'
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
          <div ref={tools} className="row wrap frame-tools">
            <strong>{app.title}</strong>
            <Badge state={state} />
            {recheck}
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
            tabIndex={0}
            src={url}
            sandbox={frameSandbox(service)}
            referrerPolicy="no-referrer"
          />
          <small>
            {service?.observation && !service.operational
              ? '격리된 표시 전용 화면입니다. 운영 서비스와 장비를 제어하지 않습니다.'
              : '기존 앱의 화면입니다. 내부 동작은 실제 시스템에 적용될 수 있습니다. 표시되지 않으면 새 탭으로 여세요.'}
          </small>
        </Expandable>
      )}
    </>
  );
}
function ApplicationDetail({app}: {app: Application}) {
  const [request, setRequest] = useState<OpenRequest>();
  const {data, check} = useMonitor();
  const {catalog} = usePortal();
  const note = data.observation?.notes[app.id];
  const service = data.observation
    ? data.services.find((s) => s.id === app.service_id && s.application_id === app.id)
    : serviceFor(data, app);
  const selected = service?.id;
  const mode = service?.observation;
  useEffect(() => {
    // Only this application's primary service may be checked automatically on selection.
    if (service && !app.archive && mode && mode !== 'blocked') check(service);
  }, [selected, mode, app.archive, check]);
  const state = stateFor(data, app.service_id);
  const items = data.services.filter((s) => s.application_id === app.id);
  useServiceInfo(service, state, app.archive ? app.title : undefined);
  return (
    <section data-application={app.id}>
      <Head>{app.title}</Head>
      {app.description !== note?.detail && <p>{app.description}</p>}
      <ObservationSummary app={app} />
      {data.observation &&
      !service?.operational &&
      (app.archive || mode !== 'display' || !service?.url) ? (
        <>
          {service && !app.archive && (
            <div className="row wrap">
              <Badge state={state} />
              <VerifyButton service={service} />
              <a className="button" href={link('services', service.id)}>
                서비스 상세
              </a>
            </div>
          )}
          {note && <ArchivePanel app={app} note={note} />}
        </>
      ) : (
        <EmbeddedApp
          request={request}
          consume={() => setRequest(undefined)}
          key={[
            app.id,
            state.pid,
            state.management?.generation,
            state.started_at,
            state.port,
            service?.port,
            service?.capabilities.includes('embed'),
            service?.capabilities.includes('open'),
            state.verified,
            state.embed,
            state.responding,
            service?.url,
            frameSandbox(service),
            service?.operational && state.responding ? 'live' : state.status,
          ].join('|')}
          {...{app, service, state}}
        />
      )}
      {service && (!data.observation || service.managed_display || service.operational) && (
        <Controls
          key={service.id}
          service={service}
          state={state}
          requestOpen={(generation) => setRequest({generation, expires: Date.now() + 30000})}
        />
      )}
      {service?.operational && (
        <>
          <div className="row wrap">
            <small>
              PID {state.pid ?? missing}　 CPU {numeric(state.cpu_percent, '%')}　 메모리{' '}
              {bytes(state.memory_bytes)}　 최근 데이터 {stamp(state.updated_at)}
            </small>
          </div>
          {state.cycle && (
            <div className="row wrap">
              <small data-cycle="">백그라운드 작업 · {cycleSummary(state.cycle)}</small>
            </div>
          )}
          {state.children?.map((child) => (
            <small key={child.pid}>
              {child.role} · PID {child.pid}　
            </small>
          ))}
          {note?.artifact && <ArchivePanel app={app} note={note} />}
        </>
      )}
      <AppSignals app={app} />
      {(!app.archive || items.length > 0) && (
        <>
          <Section href="#/services">관련 서비스</Section>
          <ServiceList items={items} />
        </>
      )}
      <Section>앱 정보</Section>
      <Facts
        rows={[
          [app.archive ? '자료 위치' : '실행 위치', <code>{app.path}</code>],
          [app.archive ? '기록 안내' : '실행 안내', <code>{app.documentation}</code>],
          ['연결 상태', app.archive ? '현재 장비 연결 미확인' : <Badge state={state} />],
          ['마지막 확인', stamp(state.checked_at)],
          ['실행 환경', service?.environment || missing],
          ['실행 작업', state.jobs ?? missing],
          [
            '프로젝트',
            app.project_id &&
              (!data.observation || catalog.projects.some((p) => p.id === app.project_id) ? (
                <a href={link('projects', app.project_id)}>{app.project_id}</a>
              ) : (
                app.project_id
              )),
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
function ApplicationPage({app}: {app: Application}) {
  const {route} = usePortal();
  const library = useSystemLibrary(app.id, app.kind === 'system');
  const selected = library && route.query.get('tab') === 'library' ? 'library' : 'overview';
  // Keep one tree shape so that an opened app view survives the approval check.
  const tabs = library && (
    <Tabs
      label="시스템 섹션"
      selected={selected}
      items={[
        ['overview', '운영'],
        ['library', '자료실'],
      ]}
    />
  );
  if (selected === 'overview')
    return (
      <>
        {tabs}
        <ApplicationDetail app={app} />
      </>
    );
  return (
    <>
      {tabs}
      <Head>{app.title}</Head>
      <LibraryPanel owner={`systems/${app.id}`} />
    </>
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
  if (selected) return <ApplicationPage key={selected.id} app={selected} />;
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
            {data.observation?.notes[app.id] && (
              <small className="observation-label">
                {data.observation.notes[app.id].label}
              </small>
            )}
            {!app.archive && <Badge state={stateFor(data, app.service_id)} />}
            <ChevronRight />
          </div>
          <p>{app.description}</p>
          {data.observation?.notes[app.id] &&
            data.observation.notes[app.id].detail !== app.description && (
              <p>{data.observation.notes[app.id].detail}</p>
            )}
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
  const {catalog} = usePortal();
  const state = stateFor(data, service.id);
  const app = data.applications.find((a) => a.id === service.application_id);
  const {check} = useMonitor();
  useEffect(() => {
    if (service.observation && service.observation !== 'blocked') check(service);
  }, [service.id, check]);
  useServiceInfo(service, state);
  const errors = [...new Set([state.error, ...state.errors].filter(Boolean))];
  const url = verifiedUrl(service, state);
  return (
    <section data-service-detail={service.id}>
      <LaunchWarning service={service} />
      <Head
        actions={
          <>
            <NewTab service={service} state={state} url={url} />
            <VerifyButton service={service} />
          </>
        }
      >
        {service.title}
      </Head>
      <div className="row wrap">
        <Badge state={state} />
        <code>{service.id}</code>
        <small>
          상태 확인 <Stamp iso={state.checked_at} label="상태 확인" />
        </small>
      </div>
      <p>{service.description}</p>
      {service.observation && !service.managed_display && !service.operational ? (
        <p className="observation-note">
          {observationLabels[service.observation]} · 제어 및 로그 조회 불가
        </p>
      ) : (
        <Controls key={service.id} service={service} state={state} />
      )}
      {app && (
        <a className="button" href={applicationPath(app)}>
          {app.title} 열람
          <ChevronRight />
        </a>
      )}
      {service.project_id &&
        (!data.observation || catalog.projects.some((p) => p.id === service.project_id)) && (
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
          ['마지막 정상 응답', stamp(state.last_healthy)],
          ['수집기 PID', state.child_pid],

          ['백그라운드 작업', cycleSummary(state.cycle)],
          [
            '계산 엔진',
            state.engine &&
              {ready: '준비 완료', starting: '초기화 중', unavailable: '사용 불가'}[
                state.engine
              ],
          ],
          ['하위 프로세스', state.children?.map((c) => c.role + ' · ' + c.pid).join(' / ')],
          [
            '시작 시각',
            state.started_at
              ? new Date(state.started_at * 1000).toLocaleString('sv-SE')
              : missing,
          ],
          ['포트', state.port ?? service.port ?? '해당 없음'],
          ['CPU', <Measurement label="CPU" value={numeric(state.cpu_percent, '%')} />],
          ['메모리', <Measurement label="메모리" value={bytes(state.memory_bytes)} />],
          ['가동 시간', duration(state.uptime_seconds)],
          [
            '응답',
            state.responding == null ? missing : state.responding ? '응답 있음' : '응답 없음',
          ],
          [
            '응답 시간',
            <Measurement label="응답 시간" value={numeric(state.latency_ms, ' ms')} />,
          ],
          ['실행 작업', state.jobs ?? missing],
        ]}
      />
      <Section>자료 상태</Section>
      <Facts
        rows={[
          ['최근 갱신', <Stamp iso={state.updated_at} label="자료 갱신" />],
          [
            '메시지 수신',
            state.last_message_at && (
              <Stamp iso={state.last_message_at} label="메시지 수신" />
            ),
          ],
          [
            '수동 분석',
            state.last_analysis_at && (
              <Stamp iso={state.last_analysis_at} label="수동 분석" />
            ),
          ],
          ['데이터베이스', state.database],
        ]}
      />
      {!state.updated_at && !state.last_message_at && (
        <small>
          자료 시각 미확인 · 서비스 응답만으로 자료의 최신 여부를 판정하지 않습니다.
        </small>
      )}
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
          ['프로젝트', service.project_id || '해당 없음'],
          ['실행 위치', <code>{service.cwd}</code>],
          ['환경', service.environment],
          ['실행 파일', service.identity.executable],
          [
            '등록 주소',
            !service.observation || service.operational || service.observation === 'display'
              ? service.url || (service.host && service.host + ':' + service.port)
              : service.port
                ? '루프백 포트 ' + service.port
                : '해당 없음',
          ],
          ['상태 경로', service.health?.path],
          [
            '확인 간격',
            service.observation && !service.operational
              ? service.observation === 'blocked'
                ? '조회 보류'
                : '개별 요청'
              : service.interval + '초',
          ],
          ['제한 시간', service.timeout + '초'],
          [
            '권한',
            service.observation && !service.managed_display && !service.operational
              ? '제어 불가'
              : state.management && !state.management.blocked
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
      {!service.observation && (
        <>
          <Section>허용 로그</Section>
          <Log service={service} />
        </>
      )}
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
        <ServiceDetail key={service.id} service={service} />
      </>
    );
  return (
    <>
      <Head actions={<Retry />}>서비스</Head>
      {data.services.some((s) => s.operational) ? (
        <aside className="observation-note">
          앱을 선택해 실행·종료·자동 시작을 관리합니다. 포털을 닫아도 각 앱은 유지됩니다. 작업
          상태가 확인되지 않으면 종료할 수 없습니다.
        </aside>
      ) : (
        data.observation && (
          <aside className="observation-note">
            <strong>
              {data.services.some((s) => s.managed_display)
                ? '운영 서비스는 관측 전용 · 전용 표시 서버만 개별 인증 후 제어'
                : '관측 전용 · 제어 불가'}
            </strong>
            <p>목록은 저장된 상태만 읽습니다. 작업 수 미확인은 0건을 뜻하지 않습니다.</p>
          </aside>
        )
      )}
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
            <small>상태는 마지막 확인 기준 · — 계측값 미확인</small>
          </div>
          <ServiceList
            items={data.services.filter((service) =>
              matchesFilter(stateFor(data, service.id), filter),
            )}
          />
        </>
      )}
      {!!data.observation?.roles.length && (
        <>
          <Section>연결 범위와 역할</Section>
          <dl className="observation-roles">
            {data.observation.roles.map((r) => (
              <Fragment key={r.title}>
                <dt>{r.title}</dt>
                <dd>{r.detail}</dd>
              </Fragment>
            ))}
          </dl>
        </>
      )}
    </>
  );
}
export function Settings() {
  const {poll, setPoll, data} = useMonitor();
  const {catalog, resetPanels, showKeys} = usePortal();
  const [reset, setReset] = useState(false);
  return (
    <>
      <Head>설정</Head>
      <div className="preferences">
        <Section>화면과 작업 공간</Section>
        <div className="row wrap">
          <span>차콜 · 시안</span>
          <small>기본 테마</small>
          <button onClick={showKeys}>단축키 보기</button>
          <button
            onClick={() => {
              resetPanels?.();
              setReset(true);
            }}
          >
            패널 너비와 열림 상태 초기화
          </button>
        </div>
        <small role="status">
          {reset ? '화면별 패널 설정을 기본값으로 복원했습니다. ' : ' '}패널, 열 설정, 화면
          동작은 이 브라우저에 저장됩니다.
        </small>
        <MotionSettings />
        <details className="registry-list">
          <summary>시각화 모듈 · {registry.size}개</summary>
          <dl>
            {[...registry.values()].map(({manifest: m}) => (
              <div key={m.id}>
                <dt>{m.name}</dt>
                <dd>
                  <code>
                    {m.id} · {m.version}
                  </code>
                  <br />
                  {m.description}
                </dd>
              </div>
            ))}
          </dl>
        </details>
        <Section>서비스 조회</Section>
        {data.observation && (
          <p className="observation-note">
            연구 색인 고정 · {data.observation.build} ·{' '}
            {data.services.some((s) => s.operational)
              ? '자동 시작은 각 앱의 서비스 제어에서 설정합니다.'
              : '아래 주기는 저장 목록에만 적용됩니다.'}
          </p>
        )}
        <label className="row wrap">
          브라우저 조회 간격
          <select
            data-poll-interval=""
            value={poll}
            onChange={(e) => setPoll(+e.target.value)}
          >
            {intervals.map((value) => (
              <option value={value} key={value}>
                {value ? value + '초' : '수동 조회'}
              </option>
            ))}
          </select>
        </label>
        {!data.observation && (
          <p>
            이 브라우저에만 저장됩니다. 숨겨진 탭에서는 자동 조회를 멈춥니다. 각 서비스의 실제
            확인 간격은 등록 정보에서 정합니다. 수동 조회는 최초 목록을 읽은 후 사용자가
            요청할 때만 서버에 연결합니다. 기존 앱 열기와 새로고침에는 항상 신원 확인이
            필요합니다.
          </p>
        )}
        <small>
          현재 브라우저의 목록 조회에만 적용됩니다. 운영 서비스의 실행 주기는 변경되지
          않습니다.
        </small>
        <Section>등록 서비스</Section>
        {data.services.map((service) => (
          <a
            className="row settings-link"
            key={service.id}
            href={link('services', service.id)}
          >
            <Activity />
            {service.title}
            <small>
              {service.observation
                ? observationLabels[service.observation]
                : service.interval + '초'}
            </small>
            <ChevronRight />
          </a>
        ))}
        <Section>저장공간</Section>
        <a className="row settings-link" href="#/storage">
          등록한 저장장치와 조사 기준 확인
          <ChevronRight />
        </a>
        <Section>설치 정보와 로컬 범위</Section>
        <Facts
          rows={[
            ['실행 빌드', data.observation?.build || data.build || missing],
            ['최근 색인', stamp(catalog.indexed_at)],
          ]}
        />
        {catalog.issues.length > 0 && (
          <details className="issues">
            <summary>색인 진단 · {catalog.issues.length}건</summary>
            {catalog.issues.map((text, i) => (
              <p key={i}>{text}</p>
            ))}
          </details>
        )}
        {data.services.some((s) => s.operational) ? (
          <p>
            실제 앱은 Mac 승인 또는 단기 코드로 제어합니다. 장비·원격 명령은 제공하지
            않습니다.
          </p>
        ) : data.observation ? (
          <p>서비스 시작·중지·재시작, 작업 제출과 로그 조회는 허용되지 않습니다.</p>
        ) : (
          <p>
            명시적으로 신뢰한 서비스만 로컬 인증 후 시작하거나 종료할 수 있습니다. 실험 실행,
            저장장치 연결, 운영 설정 변경은 각 앱에서 처리합니다.
          </p>
        )}
      </div>
    </>
  );
}
