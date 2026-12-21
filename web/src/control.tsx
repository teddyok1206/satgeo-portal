import {useEffect, useRef, useState} from 'react';
import {History, Lock, Play, RotateCcw, Square} from 'lucide-react';
import {type Action, type Service, type State} from './services.ts';
import {useMonitor} from './monitor.tsx';

const policyLabels: Record<string, string> = {
  manual: '수동',
  on_demand: '요청 시',
  run_once: '단일 실행',
  on_login: '로그인 시',
  always_on: '상시 실행',
};
const eventLabels: Record<string, string> = {
  ENABLE: '포털 기동 시 자동 시작 켜짐',
  DISABLE: '자동 시작 꺼짐',
  ACCEPTED: '실행기 요청 수락',
  STARTING: '시작 요청',
  STOPPING: '정상 종료 요청',
  STOPPED: '종료 확인',
  RESTART: '재시작 요청',
  STOP_TIMEOUT: '종료 유예 시간 초과',
  STOP_BLOCKED: '종료 권한 또는 신원 재검사 실패',
  PORT_BUSY: '포트 충돌',
  EXITED: '프로세스 종료 감지',
  FAILED: '기동 실패',
  FINISHED: '단일 실행 완료',
};
type Command = Action | 'enable' | 'disable';
type Event = {at: string; event: string};

/** Hold a short-lived local capability in this tab only, never in a URL or storage. */
export function Controls({
  service,
  state,
  requestOpen,
}: {
  service: Service;
  state: State;
  requestOpen?: (generation: string) => void;
}) {
  const {retry, failed, check} = useMonitor();
  const management = state.management;
  const openOnDemand =
    requestOpen &&
    management?.policy === 'on_demand' &&
    service.capabilities.includes('embed');
  const [message, setMessage] = useState('');
  const [pending, setPending] = useState<Command>();
  const [events, setEvents] = useState<Event[]>();
  const [lines, setLines] = useState<string[]>();
  const [unlocked, setUnlocked] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const session = useRef('');
  const endpoint = '/api/control/' + encodeURIComponent(service.id);
  const refresh = useRef(retry);
  refresh.current =
    service.managed_display || service.operational ? () => check(service) : retry;
  function clear() {
    session.current = '';
    if (input.current) input.current.value = '';
    setUnlocked(false);
  }
  useEffect(() => {
    if (!unlocked) return;
    const timer = window.setTimeout(clear, 300000);
    return () => window.clearTimeout(timer);
  }, [unlocked]);
  useEffect(() => {
    if (!management?.owned || !['starting', 'stopping'].includes(state.status)) return;
    const timer = window.setTimeout(() => refresh.current(), 1400);
    return () => window.clearTimeout(timer);
  }, [state, management]);
  async function healthLog() {
    try {
      const response = await fetch(endpoint + '/log', {cache: 'no-store', redirect: 'error'});
      if (!response.ok) throw Error();
      const data: {lines: string[]} = await response.json();
      setLines(data.lines.slice(-30).reverse());
    } catch {
      setMessage('상태 로그를 읽을 수 없습니다.');
    }
  }
  async function history() {
    try {
      const response = await fetch(endpoint, {cache: 'no-store', redirect: 'error'});
      if (!response.ok) throw Error();
      const data: {events: Event[]} = await response.json();
      setEvents(data.events.slice(-20).reverse());
    } catch {
      setMessage('제어 이력을 확인할 수 없습니다.');
    }
  }
  async function run(action: Command) {
    if (!management || pending || failed) return;
    const policy = action === 'enable' || action === 'disable';
    if (policy ? !service.operational : !management.actions?.includes(action)) return;
    let value = session.current || input.current?.value.trim();
    if (!value && !service.operational) {
      setMessage('터미널에서 ./portal control-key 를 실행하고 인증 코드를 입력하세요.');
      input.current?.focus();
      return;
    }
    const label = {
      start: '시작',
      stop: '정상 종료',
      restart: '재시작',
      enable: '포털 기동 시 자동 시작 켜기',
      disable: '자동 시작 끄기',
    }[action];
    if (
      (service.managed_display || service.operational) &&
      !window.confirm(
        service.title +
          ' · ' +
          label +
          '을 승인하시겠습니까?' +
          (service.operational
            ? '\n' + (service.warning || '실제 프로그램에 적용됩니다.')
            : ' 이 표시 화면만 영향을 받습니다.'),
      )
    )
      return;
    setPending(action);
    setMessage('');
    try {
      if (!value) {
        setMessage('Mac 확인 창에서 승인해 주세요.');
        const approval = await fetch('/api/control/authorize', {
          method: 'POST',
          headers: {'X-Portal-Consent': 'local'},
          redirect: 'error',
          cache: 'no-store',
        });
        if (!approval.ok) {
          setMessage(
            'Mac 승인을 받지 못했습니다. 터미널의 ./portal control-key 코드도 사용할 수 있습니다.',
          );
          return;
        }
        value = (await approval.json()).capability as string;
        setMessage('');
      }
      const response = await fetch(endpoint + '/' + action, {
        method: 'POST',
        cache: 'no-store',
        redirect: 'error',
        headers: {
          'X-Portal-Control': value,
          'X-Portal-Generation': management.generation || '',
        },
      });
      if (response.status === 403) {
        clear();
        setMessage('인증이 만료되었거나 거부됐습니다. 새 제어 코드를 발급하세요.');
      } else if (!response.ok) {
        const error = await response.json();
        setMessage(typeof error.detail === 'string' ? error.detail : '작업이 거부됐습니다.');
      } else {
        if (input.current) input.current.value = '';
        session.current = value;
        setUnlocked(true);
        const result: State = await response.json();
        if (
          openOnDemand &&
          action === 'start' &&
          result.management?.generation &&
          result.management.owned
        ) {
          requestOpen(result.management.generation);
        }
        setMessage(
          policy
            ? action === 'enable'
              ? '다음 포털 기동부터 자동으로 시작합니다.'
              : '자동 시작을 껐습니다.'
            : result.status === 'stopped'
              ? '종료를 확인했습니다.'
              : result.status === 'starting'
                ? '준비 상태를 확인하고 있습니다.'
                : result.error || '요청이 처리됐습니다.',
        );
        if (events) await history();
        if (lines) await healthLog();
      }
    } catch {
      setMessage('연결을 확인할 수 없습니다. 다시 요청하기 전에 상태를 확인하세요.');
    } finally {
      setPending(undefined);
      refresh.current();
    }
  }
  if (!management) return null;
  if (management.blocked)
    return (
      <p className="hint">
        {management.reason ||
          '관리 설정 또는 승인 기록을 확인하세요. 직접 제어가 차단됐습니다.'}
      </p>
    );
  return (
    <section data-management={service.id}>
      <div className="row wrap">
        <strong>서비스 제어</strong>
        <small>
          {policyLabels[management.policy || '']} · {management.backend} ·{' '}
          {management.restart === 'always' ? '자동 복구 정책' : '자동 재시작 없음'}
        </small>
      </div>
      <div className="row wrap">
        {unlocked ? (
          <button onClick={clear}>
            <Lock />
            제어 잠금
          </button>
        ) : (
          (!!management.actions?.length || service.operational) && (
            <input
              ref={input}
              data-control-key=""
              aria-label="로컬 제어 코드"
              type="password"
              autoComplete="off"
              placeholder={service.operational ? 'Mac 승인 또는 코드' : '5분 제어 코드'}
              maxLength={64}
            />
          )
        )}
        {management.actions?.map((action) => (
          <button
            key={action}
            data-control={action}
            onClick={() => run(action)}
            disabled={!!pending || failed}
            className={action === 'start' ? 'accent' : ''}
          >
            {action === 'start' ? <Play /> : action === 'stop' ? <Square /> : <RotateCcw />}
            {pending === action
              ? '처리 중'
              : action === 'start'
                ? openOnDemand
                  ? '서버 시작 후 열기'
                  : '서버 시작'
                : action === 'stop'
                  ? '정상 종료'
                  : '재시작'}
          </button>
        ))}
        {service.operational && management.generation && (
          <button
            data-automatic={management.automatic ? 'on' : 'off'}
            disabled={!!pending || failed}
            aria-pressed={management.automatic}
            onClick={() => run(management.automatic ? 'disable' : 'enable')}
          >
            포털 기동 시 자동 시작 · {management.automatic ? '켬' : '끔'}
          </button>
        )}
        <button
          data-control-log=""
          onClick={() => (lines ? setLines(undefined) : healthLog())}
        >
          {lines ? '로그 닫기' : '상태 로그'}
        </button>
        <button
          data-control-history=""
          onClick={() => (events ? setEvents(undefined) : history())}
        >
          <History />
          {events ? '이력 닫기' : '실행 이력'}
        </button>
      </div>
      {!unlocked && (!!management.actions?.length || service.operational) && (
        <small>
          {service.operational
            ? '원하는 동작을 누른 뒤 Mac에서 승인하세요. 또는 '
            : '포털 설치 폴더에서 '}
          <code>./portal control-key</code>로 5분 코드를 발급하세요.
        </small>
      )}
      {management.reason && <p className="hint">{management.reason}</p>}
      {state.jobs != null && state.jobs > 0 && (
        <p className="hint">실행 중인 작업이 있어 종료와 재시작이 잠겨 있습니다.</p>
      )}
      {message && (
        <p role="status">
          {message === '준비 상태를 확인하고 있습니다.' && state.status === 'running'
            ? '서버 준비가 완료됐습니다.'
            : message}
        </p>
      )}
      {lines && (
        <pre data-control-lines="">{lines.join('\n') || '상태 변화 기록이 없습니다.'}</pre>
      )}
      {events && (
        <pre data-control-events="">
          {events
            .map(
              (event) =>
                new Date(event.at).toLocaleString('sv-SE') +
                ' · ' +
                (eventLabels[event.event] || event.event),
            )
            .join('\n') || '실행 기록이 없습니다.'}
        </pre>
      )}
    </section>
  );
}
