import {bytes} from './model.ts';
import {useInstrument} from './readout.tsx';
import {serviceLabels, status, type Service, type State} from './services.ts';

export const missing = '미확인';

export function stamp(value?: string) {
  if (!value) return missing;
  const time = new Date(value);
  return Number.isFinite(time.valueOf()) ? time.toLocaleString('sv-SE') : value;
}

export function numeric(value: number | undefined, unit: string) {
  return value == null || !Number.isFinite(value)
    ? missing
    : value.toLocaleString('en', {maximumFractionDigits: 2}) + unit;
}
export function Measurement({label, value}: {label: string; value: string}) {
  if (value !== missing) return <span className="number">{value}</span>;
  return (
    <span className="unmeasured" title={label + ' 미확인'}>
      <span aria-hidden="true">—</span>
      <span className="sr-only">{label} 미확인</span>
    </span>
  );
}

export function Stamp({iso, label}: {iso?: string; label: string}) {
  const absolute = stamp(iso);
  if (!iso || !Number.isFinite(Date.parse(iso)))
    return <Measurement label={label} value={absolute} />;
  const age = Math.floor((Date.now() - Date.parse(iso)) / 1000);
  const relative =
    age < 0
      ? ''
      : age < 60
        ? age + '초 전'
        : age < 3600
          ? Math.floor(age / 60) + '분 전'
          : age < 86400
            ? Math.floor(age / 3600) + '시간 전'
            : Math.floor(age / 86400) + '일 전';
  return (
    <time dateTime={iso} title={[relative, iso].filter(Boolean).join(' · ')}>
      {absolute}
    </time>
  );
}

/** Report evidence on separate axes. No polling, permissions or inferred failures. */
export function useServiceInfo(service: Service | undefined, state: State, archive?: string) {
  const observed = state.stale ? '확인 만료' : serviceLabels[status(state)];
  const rows: [string, string][] = [['서비스', observed]];
  if (service) {
    rows.push(['신원', state.verified ? '확인됨' : '미확인']);
    if (state.pid) rows.push(['PID', String(state.pid)]);
    if (state.port || service.port)
      rows.push([state.port ? '포트' : '등록 포트', String(state.port || service.port)]);
    if (['web', 'api'].includes(service.type))
      rows.push([
        '응답',
        state.responding == null ? missing : state.responding ? '응답 있음' : '응답 없음',
      ]);
    if (state.jobs != null || service.capabilities?.includes('jobs'))
      rows.push(['작업', state.jobs == null ? missing : state.jobs + '건']);
    if (state.cycle)
      rows.push(['실행 단계', state.cycle.phase === 'busy' ? '작업 중' : '대기']);
    if (state.engine)
      rows.push([
        '엔진',
        {ready: '준비 완료', starting: '초기화 중', unavailable: '사용 불가'}[state.engine],
      ]);
    rows.push(['상태 확인', stamp(state.checked_at)]);
    if (state.last_message_at) rows.push(['수신', stamp(state.last_message_at)]);
    if (state.last_analysis_at) rows.push(['수동 분석', stamp(state.last_analysis_at)]);
    rows.push(['자료 갱신', stamp(state.updated_at)]);
    if (state.memory_bytes != null) rows.push(['메모리', bytes(state.memory_bytes)]);
    const management = state.management;
    const locked =
      state.stale ||
      !management ||
      management.blocked ||
      (service.observation && !service.operational && !service.managed_display);
    rows.push([
      '제어',
      locked ? '제어 불가' : management.actions?.length ? '동작별 인증 필요' : '현재 잠김',
    ]);
  }
  useInstrument(
    archive
      ? {
          title: archive,
          status: ['저장 기록'],
          values: [
            ['구분', '저장 기록'],
            ['현재 연결', '미확인'],
          ],
        }
      : service
        ? {
            title: service.title,
            status: [service.title, observed],
            values: rows,
          }
        : undefined,
  );
}
