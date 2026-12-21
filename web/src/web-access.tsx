import {useEffect, useRef, useState} from 'react';
import {AlertTriangle, ArrowUpRight} from 'lucide-react';
import {navigationUrl, verifyNavigation, type Service, type State} from './services.ts';

export function LaunchWarning({service}: {service?: Service}) {
  if (service?.type !== 'web') return null;
  if (service.observation && !service.operational)
    return (
      <span className="launch-warning" data-launch-warning="">
        {service.observation === 'display'
          ? '표시 전용 화면입니다. 열기와 새로고침 전에 등록된 서버를 다시 확인합니다.'
          : '운영 화면으로 직접 연결하지 않습니다. 이 프로필에서는 서비스 제어와 작업 제출이 차단됩니다.'}
        {service.warning && ' ' + service.warning}
      </span>
    );
  return (
    <>
      {service.warning && (
        <span className="app-warning" data-app-warning="" role="note">
          <AlertTriangle />
          <span>
            <strong>원본 화면 열기 전 주의</strong>
            {service.warning}
          </span>
        </span>
      )}
      <span className="launch-warning" data-launch-warning="">
        기존 앱의 조작은 실제 시스템과 연구 작업에 적용될 수 있습니다. 상태 확인이 만료되면
        포털 안의 화면이 닫히므로 긴 작업에는 새 탭을 권장합니다.
      </span>
    </>
  );
}
export function useWebAccess(service: Service | undefined, state: State) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const active = useRef<AbortController | null>(null);
  const cancel = () => {
    active.current?.abort();
    active.current = null;
    setBusy(false);
  };
  useEffect(
    () => () => {
      active.current?.abort();
    },
    [
      service?.id,
      service?.url,
      state.pid,
      state.management?.generation,
      state.started_at,
      state.verified,
      state.responding,
      state.port,
      state.status,
      state.embed,
    ],
  );
  async function verify(embed: boolean) {
    if (!service || active.current) return false;
    setBusy(true);
    setError('');
    const controller = new AbortController();
    active.current = controller;
    const ok = await verifyNavigation(service, state, embed, controller.signal);
    if (active.current === controller) {
      active.current = null;
      setBusy(false);
      if (!ok)
        setError(
          '서버 신원 또는 연결 권한을 재확인할 수 없어 열기를 차단했습니다. 서비스 상태를 다시 확인하세요.',
        );
    }
    return ok && !controller.signal.aborted;
  }
  return {
    busy,
    verify,
    cancel,
    setError,
    message: error ? (
      <span role="alert" className="open-error" data-open-error="">
        {error}
      </span>
    ) : null,
  };
}
export function NewTab({
  service,
  state,
  url,
  label = '새 탭',
}: {
  service?: Service;
  state: State;
  url?: string;
  label?: string;
}) {
  const access = useWebAccess(service, state);
  const target = navigationUrl(service, state, url);
  if (!target) return null;
  async function open() {
    // Reserve a blank tab synchronously while browser user activation is valid.
    const tab = window.open('about:blank', '_blank');
    if (!tab) {
      access.setError('브라우저가 새 탭을 차단했습니다. 팝업 허용 상태를 확인하세요.');
      return;
    }
    try {
      tab.opener = null;
      tab.document.title = 'SATGEO · 서버 확인';
      if (tab.document.body) tab.document.body.textContent = '서버 신원을 확인하는 중입니다.';
      const allowed = await access.verify(false);
      if (tab.closed || tab.location.href !== 'about:blank') return;
      if (allowed && target) tab.location.replace(target);
      else tab.close();
    } catch {
      access.setError('새 탭으로 연결하지 못했습니다.');
      try {
        if (!tab.closed && tab.location.href === 'about:blank') tab.close();
      } catch {
        /* A different origin owns the tab. */
      }
    }
  }
  return (
    <>
      <button data-action="new-tab" disabled={access.busy} onClick={open}>
        {label}
        <ArrowUpRight />
      </button>
      {access.message}
    </>
  );
}
