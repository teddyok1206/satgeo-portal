import {useMemo, useRef, useState, type KeyboardEvent} from 'react';
import {ArrowDown, ArrowUp, ChevronRight, Columns3} from 'lucide-react';
import {
  columns,
  headings,
  optional,
  ordered,
  settings,
  sizes,
  totalFiles,
  width,
  type Column,
} from './columns.ts';
import {change, link, selectRun, title, type Experiment} from './model.ts';
import {readPreference, savePreference} from './preferences.ts';
import {ComparePick, Empty, Pagination, Status, usePortal} from './ui.tsx';

function move(event: KeyboardEvent<HTMLTableSectionElement>) {
  if (
    event.nativeEvent.isComposing ||
    event.metaKey ||
    event.ctrlKey ||
    event.altKey ||
    event.shiftKey
  )
    return;
  const element = event.target as HTMLElement;
  const row = element.closest('tr');
  if (!row) return;
  if (event.key === ' ' && element.tagName === 'A') {
    event.preventDefault();
    row.querySelector('input')?.click();
    return;
  }
  if (!['ArrowUp', 'ArrowDown'].includes(event.key)) return;
  event.preventDefault();
  const next =
    event.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling;
  next
    ?.querySelector<HTMLElement>(
      element.matches('input') ? 'input' : element.matches('.topic') ? '.topic' : 'a',
    )
    ?.focus();
}

function Handle({
  column,
  size,
  set,
}: {
  column: Column;
  size: number;
  set: (n: number) => void;
}) {
  const anchor = useRef<number | null>(null);
  const label = headings[column] + ' 열 너비';
  return (
    <span
      role="separator"
      tabIndex={0}
      aria-label={label}
      aria-orientation="vertical"
      aria-valuenow={size}
      aria-valuemin={width(column, 0)}
      aria-valuemax={width(column, 1000)}
      className="column-grip"
      title={label + ' · ← → 조절 · 두 번 클릭하면 초기화'}
      onPointerDown={(ev) => {
        if (ev.button !== 0) return;
        ev.currentTarget.setPointerCapture(ev.pointerId);
        const cell = ev.currentTarget.closest('th');
        anchor.current = ev.clientX - (cell?.getBoundingClientRect().width ?? size);
      }}
      onPointerMove={(ev) => {
        if (anchor.current !== null && ev.currentTarget.hasPointerCapture(ev.pointerId))
          set(ev.clientX - anchor.current);
      }}
      onLostPointerCapture={() => {
        anchor.current = null;
      }}
      onDoubleClick={() => set(sizes[column])}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === 'Home') set(sizes[column]);
        else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight')
          set(size + (e.key === 'ArrowLeft' ? -8 : 8));
        else return;
        e.preventDefault();
      }}
    />
  );
}

/** Only the full catalog persists its presentation. Overview keeps its chronology. */
export function ResearchList({list}: {list: Experiment[]}) {
  const {catalog, route, arrivals, lastExperiment} = usePortal();
  const full = route.page === 'experiments' && !route.id;
  const scope = catalog.workspace || 'session';
  const [prefs, update] = useState(() =>
    settings(full ? readPreference(scope, 'table') : undefined),
  );
  const [localPage, setLocalPage] = useState(0);
  const [editing, setEditing] = useState(false);
  const page = full
    ? Math.max(0, Number.parseInt(route.query.get('p') || '0', 10) || 0)
    : localPage;
  function setPage(value: number) {
    if (full) location.hash = change(route, {p: value ? String(value) : undefined});
    else setLocalPage(value);
  }
  function apply(changes: Partial<typeof prefs>) {
    const next = {...prefs, ...changes};
    update(next);
    if (full) savePreference(scope, 'table', next);
  }
  const {sort, desc} = prefs;
  const items = useMemo(() => ordered(list, prefs), [list, sort, desc]);
  const limit = 50;
  const current = Math.min(page, Math.max(0, Math.ceil(list.length / limit) - 1));
  const shown = columns.filter((k) => !prefs.hidden.includes(k));
  const minimum = shown.reduce((total, k) => total + prefs.sizes[k], 40);
  return (
    <>
      {full && (
        <div className="section-heading list-tools">
          <h2>
            실험 목록 <small role="status">{list.length}건</small>
          </h2>
          <div className="row">
            {route.query.size > 0 && (
              <a className="subtle" href={link('experiments')}>
                필터 초기화
              </a>
            )}
            <button
              aria-expanded={editing}
              aria-controls="column-options"
              onClick={() => setEditing(!editing)}
            >
              <Columns3 />열 설정
            </button>
          </div>
        </div>
      )}
      {full && (
        <div hidden={!editing} id="column-options">
          <div className="row wrap">
            {optional.map((k) => (
              <label key={k} className="row">
                <input
                  type="checkbox"
                  checked={shown.includes(k)}
                  onChange={(ev) =>
                    apply({
                      hidden: ev.target.checked
                        ? prefs.hidden.filter((c) => c !== k)
                        : [...prefs.hidden, k],
                    })
                  }
                />
                {headings[k]}
              </label>
            ))}
            <button onClick={() => apply(settings())}>표 초기화</button>
            <small>열 경계를 끌거나 방향키로 조절 · 이 브라우저에 저장</small>
          </div>
        </div>
      )}
      {!list.length ? (
        <Empty>일치하는 실험이 없습니다. 검색어나 필터를 확인하세요.</Empty>
      ) : (
        <div className="scroll">
          <table
            className="research"
            aria-label="실험 목록"
            style={{
              minWidth: full ? minimum : undefined,
              width: full && prefs.fixed ? minimum : undefined,
            }}
          >
            {full && (
              <colgroup>
                <col style={{width: 40}} />
                {shown.map((k) => (
                  <col
                    key={k}
                    style={{
                      width: k === 'title' && !prefs.fixed ? undefined : prefs.sizes[k],
                    }}
                  />
                ))}
              </colgroup>
            )}
            <thead>
              <tr>
                <th aria-label="비교" scope="col" />
                {shown.map((k) => (
                  <th
                    key={k}
                    scope="col"
                    data-column={k}
                    className={['runs', 'files'].includes(k) ? 'extra' : undefined}
                    aria-sort={sort === k ? (desc ? 'descending' : 'ascending') : undefined}
                  >
                    {full ? (
                      <div className="row">
                        <button
                          className="column-sort"
                          title={headings[k] + ' 정렬 · 오름차순, 내림차순, 원래 순서'}
                          onClick={() => {
                            apply({
                              sort: sort === k && desc ? undefined : k,
                              desc: sort === k && !desc,
                            });
                            if (page) setPage(0);
                          }}
                        >
                          {headings[k]}
                          {sort === k && (desc ? <ArrowDown /> : <ArrowUp />)}
                        </button>
                        <Handle
                          column={k}
                          size={prefs.sizes[k]}
                          set={(n) =>
                            apply({
                              sizes: {...prefs.sizes, [k]: width(k, n)},
                              fixed: k === 'title' ? n !== sizes.title : prefs.fixed,
                            })
                          }
                        />
                      </div>
                    ) : (
                      headings[k]
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody onKeyDown={move}>
              {items.slice(current * limit, (current + 1) * limit).map((e) => {
                const href = link('experiments', e.key);
                const total = totalFiles(e);
                return (
                  <tr
                    key={e.key}
                    data-experiment={e.key}
                    data-arrival={arrivals?.has(e.key) || undefined}
                    data-recent={e.key === lastExperiment || undefined}
                  >
                    <td>
                      <ComparePick item={{key: e.key, run: selectRun(e)?.run_id}} compact />
                    </td>
                    <td>
                      <a href={href} className="clip" title={e.experiment_id}>
                        <code>{e.experiment_id}</code>
                      </a>
                    </td>
                    <td>
                      <a
                        className="topic"
                        href={href}
                        title={[e.title, e.objective].filter(Boolean).join('\n')}
                      >
                        {title(e)}
                      </a>
                      {full && (
                        <small className="clip" title={e.project_id + ' · ' + e.series_id}>
                          {e.project_id} · {e.series_id}
                        </small>
                      )}
                    </td>
                    {shown.includes('status') && (
                      <td title={e.status_note}>
                        <Status value={e.status} />
                      </td>
                    )}
                    {shown.includes('runs') && (
                      <td className="extra">{e.runs.length || '—'}</td>
                    )}
                    {shown.includes('files') && (
                      <td className="extra">
                        {total ? (
                          <a
                            className="files-count"
                            href={link('experiments', e.key, {tab: 'results'})}
                          >
                            {total}
                            <ChevronRight />
                          </a>
                        ) : (
                          '—'
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <Pagination total={list.length} page={current} limit={limit} setPage={setPage} />
    </>
  );
}
