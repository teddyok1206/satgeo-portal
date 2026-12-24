import {FolderPlus, FolderSymlink, SlidersHorizontal, X} from 'lucide-react';
import {useEffect, useRef, useState} from 'react';
import {link, type Project} from './model.ts';
import {usePortal} from './ui.tsx';

const actions = {
  create: '새 프로젝트',
  register: '기존 폴더 연결',
  pause: '감시 중지',
  resume: '감시 재개',
  remove: '연결 해제',
};
type Action = keyof typeof actions;
type Registration = {id: string; enabled: boolean; missing: boolean};
type State = {create: boolean; interval: number; error?: string; projects: Registration[]};
const endpoint = '/api/project-links';

export function ProjectActions({project}: {project?: Project}) {
  const {catalog} = usePortal();
  const [settings, setSettings] = useState<State>();
  const [action, setAction] = useState<Action>();
  const [pid, setPid] = useState('');
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const enabled = Boolean(catalog.project_links);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    async function read() {
      try {
        const response = await fetch(endpoint, {signal: controller.signal});
        if (!response.ok) throw Error();
        setSettings(await response.json());
      } catch {
        if (!controller.signal.aborted)
          setError('연결 상태를 읽을 수 없습니다. 개인 등록 정보를 확인하세요.');
      }
    }
    void read();
    return () => controller.abort();
  }, [enabled, catalog.indexed_at]);
  if (!enabled) return null;
  function open(next?: Action, id = '') {
    setPid(id);
    setError('');
    setMessage('');
    setAction(next);
    dialog.current?.showModal();
  }
  async function confirm(form: HTMLFormElement) {
    if (!action || busy) return;
    const fields = new FormData(form);
    const code = String(fields.get('approval') || '').trim();
    const body = {
      action,
      project_id: pid,
      title: fields.get('title') || '',
      project_type: fields.get('type') || '',
    };
    setBusy(true);
    setError('');
    try {
      const result = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Portal-Project': 'confirm',
          ...(code ? {'X-Project-Key': code} : {}),
        },
        body: JSON.stringify(body),
      });
      const state = await result.json();
      if (!result.ok) {
        setError(
          typeof state.detail === 'string' ? state.detail : '요청을 완료할 수 없습니다.',
        );
        return;
      }
      setSettings(state);
      setMessage(pid + ' · ' + actions[action] + ' 완료');
      setAction(undefined);
    } catch {
      setError(
        '응답을 확인할 수 없습니다. 다시 시도하기 전에 폴더와 등록 상태를 확인하세요.',
      );
    } finally {
      setBusy(false);
    }
  }
  const registration = settings?.projects.find((p) => p.id === project?.id);
  const editing = action === 'create' || action === 'register';
  const notice =
    action === 'create'
      ? '새 폴더에 project.yaml, 빈 frame.md, 예약 원장, README.md와 AGENTS.md를 만들고 자동 감지를 켭니다.'
      : action === 'register'
        ? '이름이 같은 폴더만 읽기 전용으로 연결합니다. 기존 파일과 예약 원장을 변경하지 않습니다.'
        : action === 'resume'
          ? '원래 연결한 폴더에서 선언한 실험과 결과를 다시 확인합니다.'
          : '직접 읽은 결과는 목록에서 빠집니다. 원본과 기존 저장 색인은 유지됩니다.';
  return (
    <>
      {!project && (
        <button onClick={() => open('register')} disabled={!settings}>
          <FolderSymlink />
          기존 폴더 연결
        </button>
      )}
      {!project && settings?.create && (
        <button className="primary" onClick={() => open('create')}>
          <FolderPlus />새 프로젝트
        </button>
      )}
      <button title="프로젝트 연결 및 감시 설정" onClick={() => open()}>
        <SlidersHorizontal />
        {registration ? (registration.enabled ? '감시 설정' : '감시 중지됨') : '연결 관리'}
      </button>
      <dialog
        className="project-dialog"
        aria-labelledby="project-dialog-title"
        ref={dialog}
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
        onClose={() => {
          setAction(undefined);
          setError('');
          setMessage('');
        }}
      >
        <header>
          <h2 id="project-dialog-title">{action ? actions[action] : '프로젝트 연결 관리'}</h2>
          <button aria-label="닫기" disabled={busy} onClick={() => dialog.current?.close()}>
            <X />
          </button>
        </header>
        {action ? (
          <form
            key={action + String(editing)}
            onSubmit={(e) => {
              e.preventDefault();
              void confirm(e.currentTarget);
            }}
          >
            {editing && (
              <label>
                프로젝트 ID
                <input
                  autoFocus
                  required
                  value={pid}
                  onChange={(e) => setPid(e.target.value)}
                  maxLength={96}
                  pattern="[a-z0-9]+(-[a-z0-9]+)*"
                  name="pid"
                  autoComplete="off"
                  placeholder="sample-lab"
                />
                <small>폴더명과 같은 영문 소문자·숫자·하이픈을 사용하세요.</small>
              </label>
            )}
            {action === 'create' && (
              <>
                <label>
                  프로젝트 이름
                  <input
                    required
                    name="title"
                    maxLength={128}
                    placeholder="프로젝트 표시 이름"
                  />
                </label>
                <label>
                  연구 유형
                  <select name="type">
                    <option value="">미지정</option>
                    <option value="laboratory_assignment">연구실 과제</option>
                    <option value="independent_research">독립 연구</option>
                  </select>
                </label>
              </>
            )}
            <div className="project-path">
              <code>projects/{pid || '…'}/</code>
              {action === 'create' && <span>계획 중</span>}
            </div>
            <p>{notice}</p>
            <details>
              <summary>Mac 승인 창 대신 프로젝트 코드 사용</summary>
              <label>
                <code>./portal project-key</code>로 발급한 5분 코드
                <input type="password" name="approval" autoComplete="off" maxLength={43} />
              </label>
            </details>
            {error && <p role="alert">{error}</p>}
            <footer>
              <button type="button" disabled={busy} onClick={() => dialog.current?.close()}>
                취소
              </button>
              <button type="submit" className="primary" disabled={busy}>
                {busy
                  ? '승인 확인 중…'
                  : action === 'create'
                    ? '생성 및 연결'
                    : actions[action]}
              </button>
            </footer>
          </form>
        ) : (
          <>
            {message && <p role="status">{message}</p>}
            {error && <p role="alert">{error}</p>}
            {settings && (
              <>
                <p>
                  승인한 폴더에서 선언한 실험과 결과를 {settings.interval}초마다 확인합니다.
                  연구 파일은 읽기 전용입니다.
                </p>
                {settings.error && <p role="alert">{settings.error}</p>}
                {!settings.projects.length && <p>직접 연결한 폴더가 없습니다.</p>}
                {settings.projects.map((p) => {
                  const live = catalog.projects.find(
                    (entry) => entry.id === p.id && entry.direct,
                  );
                  return (
                    <section key={p.id}>
                      <div>
                        {live ? (
                          <a
                            href={link('projects', p.id)}
                            onClick={() => dialog.current?.close()}
                          >
                            {live.title}
                          </a>
                        ) : (
                          <strong>{p.id}</strong>
                        )}
                        <small>
                          {!p.enabled
                            ? '감시 중지됨'
                            : p.missing
                              ? '폴더 또는 선언 확인 필요'
                              : live
                                ? '직접 감시 중'
                                : '색인 반영 대기'}{' '}
                          · {p.id}
                        </small>
                      </div>
                      <button onClick={() => open(p.enabled ? 'pause' : 'resume', p.id)}>
                        {p.enabled ? '감시 중지' : '감시 재개'}
                      </button>
                      <button onClick={() => open('remove', p.id)}>연결 해제</button>
                    </section>
                  );
                })}
                <footer>
                  <button
                    onClick={() =>
                      open('register', project && !registration ? project.id : '')
                    }
                  >
                    기존 폴더 연결
                  </button>
                  {settings.create && (
                    <button className="primary" onClick={() => open('create')}>
                      새 프로젝트
                    </button>
                  )}
                </footer>
              </>
            )}
          </>
        )}
      </dialog>
    </>
  );
}
