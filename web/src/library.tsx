import {useEffect, useState} from 'react';
import {ExternalLink, FolderOpen, RefreshCw, Search} from 'lucide-react';
import {bytes, date} from './model.ts';
import {findFiles, type Library, type LibrarySort} from './library-model.ts';
import {Empty, Section} from './ui.tsx';

/** A project or a system, written as its folder below the research root. */
export type Owner = `projects/${string}` | `systems/${string}`;

const endpoint = (owner: Owner) => '/api/library/' + owner;

/** Ask this Mac to open a listed file. The server accepts document IDs only. */
export function OpenButtons({owner, id, name}: {owner: Owner; id: string; name: string}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function run(action: 'open' | 'reveal') {
    setBusy(true);
    setError('');
    try {
      const res = await fetch(`${endpoint(owner)}/${action}/${id}`, {
        method: 'POST',
        headers: {'X-Portal-Library': action},
      });
      if (!res.ok) {
        const payload = (await res.json().catch(() => ({}))) as {detail?: unknown};
        setError(
          typeof payload.detail === 'string' ? payload.detail : '파일을 열 수 없습니다.',
        );
      }
    } catch {
      setError('포털에 연결할 수 없습니다.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <span className="library-actions">
      <button
        className="button"
        disabled={busy}
        aria-label={`${name} 열기`}
        onClick={() => void run('open')}
      >
        <ExternalLink />
        열기
      </button>
      <button
        className="quiet"
        disabled={busy}
        aria-label={`${name} Finder에서 보기`}
        onClick={() => void run('reveal')}
      >
        <FolderOpen />
        Finder에서 보기
      </button>
      {error && (
        <span className="hint" role="alert">
          {error}
        </span>
      )}
    </span>
  );
}

export function LibraryView({
  owner,
  data,
  onRefresh,
}: {
  owner: Owner;
  data: Library;
  onRefresh: () => void;
}) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<LibrarySort>('name');
  const total = data.groups.reduce((n, group) => n + group.files.length, 0);
  const groups = data.groups.map((group) => ({
    ...group,
    found: findFiles(group.files, query, sort),
  }));
  const shown = groups.reduce((n, group) => n + group.found.length, 0);
  return (
    <div data-library={owner}>
      <div className="filters row wrap">
        <label className="filter row">
          <Search />
          <input
            type="search"
            placeholder="파일 이름 검색"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <span>
            {shown} / {total}
          </span>
        </label>
        <button
          className="quiet"
          onClick={() => setSort(sort === 'name' ? 'modified' : 'name')}
        >
          정렬: {sort === 'name' ? '이름순' : '최근 수정순'}
        </button>
        <button className="quiet" onClick={onRefresh}>
          <RefreshCw />
          새로고침
        </button>
      </div>
      {data.issues.map((issue) => (
        <p className="hint" key={issue}>
          {issue}
        </p>
      ))}
      {groups.map((group) => (
        <section key={group.path} data-library-group={group.path}>
          <Section>
            {group.label} ({group.found.length})
          </Section>
          <code className="filepath">
            {owner}/{group.path}/
          </code>
          {group.found.length > 0 ? (
            <table className="planning-table library-table">
              <thead>
                <tr>
                  <th>파일</th>
                  <th>종류</th>
                  <th>크기</th>
                  <th>수정일</th>
                  <th>
                    <span className="sr-only">동작</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {group.found.map((file) => {
                  const inner = file.path
                    .slice(group.path.length + 1)
                    .split('/')
                    .slice(0, -1);
                  return (
                    <tr key={file.id}>
                      <td>
                        <span className="library-name">{file.name}</span>
                        {inner.length > 0 && (
                          <code className="subtle">{inner.join('/')}/</code>
                        )}
                      </td>
                      <td>{file.type.toUpperCase()}</td>
                      <td>{bytes(file.size)}</td>
                      <td>{date(file.modified)}</td>
                      <td>
                        <OpenButtons owner={owner} id={file.id} name={file.name} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <p className="subtle">
              {query && group.files.length > 0
                ? '검색 결과가 없습니다.'
                : group.exists
                  ? '열 수 있는 문서가 없습니다.'
                  : '폴더가 없습니다. 이 위치에 폴더를 만들고 파일을 넣으면 표시됩니다.'}
            </p>
          )}
          {group.left_out > 0 && (
            <p className="subtle">
              목록에서 제외한 파일 {group.left_out}개 (Finder에서 확인)
            </p>
          )}
        </section>
      ))}
    </div>
  );
}

export function LibraryPanel({owner}: {owner: Owner}) {
  const [data, setData] = useState<Library | null>(null);
  const [error, setError] = useState('');
  async function refresh() {
    try {
      const res = await fetch(endpoint(owner), {
        headers: {'X-Portal-Library': 'read'},
        cache: 'no-store',
      });
      if (!res.ok) throw new Error();
      setData((await res.json()) as Library);
      setError('');
    } catch {
      setError('자료실을 읽을 수 없습니다.');
    }
  }
  useEffect(() => {
    const update = () => void refresh();
    update();
    // Files are usually added in Finder, so look again when the user comes back.
    window.addEventListener('focus', update);
    return () => window.removeEventListener('focus', update);
  }, [owner]);
  if (error)
    return (
      <>
        <Empty>{error}</Empty>
        <button className="button" onClick={() => void refresh()}>
          <RefreshCw />
          다시 시도
        </button>
      </>
    );
  if (!data) return <p className="subtle">자료실을 불러오는 중…</p>;
  return <LibraryView owner={owner} data={data} onRefresh={() => void refresh()} />;
}

/** Shown only for systems that the local deployment approved. */
export function SystemLibrary({id}: {id: string}) {
  const [approved, setApproved] = useState(false);
  useEffect(() => {
    let current = true;
    fetch('/api/library', {cache: 'no-store'})
      .then((res) => (res.ok ? res.json() : {systems: []}))
      .then((data: {systems: string[]}) => {
        if (current) setApproved(data.systems.includes(id));
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [id]);
  if (!approved) return null;
  return (
    <>
      <Section>자료실</Section>
      <LibraryPanel owner={`systems/${id}`} />
    </>
  );
}
