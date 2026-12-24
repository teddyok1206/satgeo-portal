import {useEffect, useLayoutEffect, useRef, useState, type ReactNode} from 'react';
import {referencedOwner} from './analysis-index.ts';
import {collectionFor, destination} from './collection.tsx';
import {useMotion} from './motion/provider.tsx';
import {play} from './motion/transitions.ts';
import {
  ChevronLeft,
  ChevronRight,
  Expand,
  Search,
  X,
  ZoomIn,
  ZoomOut,
  FileQuestion,
} from 'lucide-react';
import {
  browserFiles,
  link,
  type Experiment,
  type Run,
  bytes,
  change,
  date,
  display,
  includesAll,
  kinds,
  type Artifact,
} from './model.ts';
import {Empty, Facts, Glyph, Modal, usePortal} from './ui.tsx';

const api = (id: string) => '/api/artifacts/' + encodeURIComponent(id);
export function Figure({file, zoom = true}: {file: Artifact; zoom?: boolean}) {
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  if (failed) return <Empty>그림을 열 수 없습니다. 결과와 색인을 다시 확인하세요.</Empty>;
  const image = (
    <img
      key={file.id}
      data-scientific=""
      src={api(file.id)}
      alt={file.title}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
  if (!zoom) return image;
  return (
    <>
      <button
        className="figure"
        data-scientific=""
        onClick={() => setOpen(true)}
        title="크게 보기"
      >
        {image}
        <Expand />
      </button>
      {open && <FigureDialog file={file} key={file.id} close={() => setOpen(false)} />}
    </>
  );
}

function FigureDialog({file, close}: {file: Artifact; close: () => void}) {
  const motion = useMotion();
  const [scale, setScale] = useState(100);
  const [size, setSize] = useState<{w: number; h: number}>();
  const [pixels, setPixels] = useState(false);
  const aspect = size && size.w / size.h;
  function adjust(step: number) {
    setPixels(false);
    setScale(Math.min(400, Math.max(25, scale + step)));
  }
  const image = useRef<HTMLImageElement>(null);
  const beforeFit = useRef<DOMRect | null>(null);
  const animation = useRef<Animation | undefined>(undefined);

  function fit() {
    if (pixels) {
      setPixels(false);
      setScale(100);
      return;
    }
    if (scale === 100) return;
    if (motion.spatial && image.current)
      beforeFit.current = image.current.getBoundingClientRect();
    setScale(100);
  }

  // Only an explicit fit may interpolate geometry, always on the same image.
  useLayoutEffect(() => {
    const first = beforeFit.current;
    beforeFit.current = null;
    const node = image.current;
    if (!node || !first?.width || scale !== 100) return;
    const last = node.getBoundingClientRect();
    if (!last.width) return;
    const transform = `translate(${first.left - last.left}px, ${first.top - last.top}px) scale(${first.width / last.width})`;
    animation.current = play(
      node,
      {token: 'fit', frames: [{transform}, {transform: 'none'}]},
      motion,
    );
    return () => animation.current?.cancel();
  }, [motion, scale]);

  return (
    <Modal title={file.title} close={close} cls="lightbox">
      <div
        className="row"
        onKeyDown={(ev) => {
          if (
            ev.key === '0' &&
            !ev.ctrlKey &&
            !ev.altKey &&
            !ev.metaKey &&
            !ev.nativeEvent.isComposing
          ) {
            ev.preventDefault();
            fit();
          }
        }}
      >
        <span className="clip" title={file.title}>
          {file.title}
        </span>
        {size && (
          <small title="서버가 제공한 미리보기 크기">
            미리보기 {size.w} × {size.h} px
          </small>
        )}
        {size && !/[.]svg$/i.test(file.path) && (
          <button
            aria-pressed={pixels}
            title="미리보기 1픽셀을 1 CSS 픽셀로 표시합니다. 원본이 축소된 경우 원래 세부 정보는 복원되지 않습니다."
            onClick={() => {
              animation.current?.cancel();
              setPixels(!pixels);
              setScale(100);
            }}
          >
            1:1
          </button>
        )}
        <button aria-label="축소" disabled={scale <= 25} onClick={() => adjust(-25)}>
          <ZoomOut />
        </button>
        <button aria-label="화면에 맞추기" title="화면에 맞추기 · 0" onClick={fit}>
          {pixels ? '맞춤' : scale + '%'}
        </button>
        <button aria-label="확대" disabled={scale >= 400} onClick={() => adjust(25)}>
          <ZoomIn />
        </button>
        <button aria-label="닫기" onClick={close}>
          <X />
        </button>
      </div>
      <div
        className="zoom"
        data-scientific=""
        onPointerDown={() => animation.current?.cancel()}
        onWheel={() => animation.current?.cancel()}
      >
        <img
          ref={image}
          src={api(file.id)}
          alt={file.title}
          onLoad={({currentTarget: img}) => {
            if (img.naturalHeight) setSize({w: img.naturalWidth, h: img.naturalHeight});
          }}
          style={{
            width: pixels ? size?.w : scale + '%',
            maxWidth:
              !pixels && aspect
                ? `calc(var(--zoom-height) * ${(aspect * scale) / 100})`
                : undefined,
          }}
        />
      </div>
    </Modal>
  );
}
function Grid({rows}: {rows: string[][]}) {
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState({col: -1, dir: 1});
  if (!rows.length) return <Empty>표에 행이 없습니다.</Empty>;
  const [header, ...data] = rows;
  const filtered = data.filter((row) => includesAll(query, ...row));
  if (sort.col >= 0)
    filtered.sort((a, b) => {
      const left = a[sort.col] ?? '',
        right = b[sort.col] ?? '';
      const numeric =
        left.trim() !== '' &&
        right.trim() !== '' &&
        Number.isFinite(+left) &&
        Number.isFinite(+right);
      return (
        sort.dir *
        (numeric ? +left - +right : left.localeCompare(right, 'ko', {numeric: true}))
      );
    });
  return (
    <>
      <label className="filter row">
        <Search />
        <input
          type="search"
          placeholder="미리보기 행 검색"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <span>{filtered.length}행</span>
      </label>
      <div className="sheet">
        <table>
          <thead>
            <tr>
              {header.map((col, i) => (
                <th key={i}>
                  <button
                    className="quiet"
                    onClick={() => setSort({col: i, dir: sort.col === i ? -sort.dir : 1})}
                  >
                    {col || '—'} {sort.col === i ? (sort.dir === 1 ? '↑' : '↓') : ''}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {filtered.map((row, i) => (
              <tr key={i}>
                {row.map((value, j) => (
                  <td key={j}>{value}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
/** Display only a text subset of Markdown. Never insert producer HTML or follow URLs. */
function simpleInline(line: string) {
  return line
    .split(/(\*\*[^*]+\*\*|`[^`]+`)/)
    .map((word, i) =>
      i % 2 === 0 ? (
        word
      ) : word.startsWith('**') ? (
        <strong key={i}>{word.slice(2, -2)}</strong>
      ) : (
        <code key={i}>{word.slice(1, -1)}</code>
      ),
    );
}
export function Markdown({
  text,
  inline = simpleInline,
  equation,
}: {
  text: string;
  inline?: (line: string) => ReactNode;
  equation?: (tex: string) => ReactNode;
}) {
  const lines = text.split(/\r?\n/);
  const blocks = [];
  const lastFence = equation ? lines.map((line) => line.trim()).lastIndexOf('$$') : -1;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (equation && line.trim() === '$$' && i < lastFence) {
      const block = [];
      while (++i < lines.length && lines[i].trim() !== '$$') block.push(lines[i]);
      blocks.push(
        <div key={i} className="paper-math">
          {equation(block.join('\n'))}
        </div>,
      );
    } else if (equation && /^\$\$.+\$\$$/.test(line.trim())) {
      blocks.push(
        <div key={i} className="paper-math">
          {equation(line.trim().slice(2, -2))}
        </div>,
      );
    } else if (line.startsWith('```')) {
      const code = [];
      while (++i < lines.length && !lines[i].startsWith('```')) code.push(lines[i]);
      blocks.push(<pre key={i}>{code.join('\n')}</pre>);
    } else if (line.startsWith('|') && /^\|[\s:|-]+$/.test(lines[i + 1] || '')) {
      const cells = (l: string) => l.replace(/^\||\|$/g, '').split('|');
      const body = [];
      i++;
      while (lines[i + 1]?.startsWith('|')) body.push(cells(lines[++i]));
      blocks.push(
        <div key={i} className="scroll">
          <table>
            <thead>
              <tr>
                {cells(line).map((v, j) => (
                  <th key={j}>{inline(v)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((row, j) => (
                <tr key={j}>
                  {row.map((v, k) => (
                    <td key={k}>{inline(v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else if (/^#{1,6} /.test(line))
      blocks.push(
        <h3 key={i} data-level={equation ? line.indexOf(' ') : undefined}>
          {inline(line.replace(/^#+ /, ''))}
        </h3>,
      );
    else if (line.trim()) blocks.push(<p key={i}>{inline(line.replace(/^[-*] /, '• '))}</p>);
  }
  return <article className="markdown">{blocks}</article>;
}
type Payload = {text?: string; rows?: string[][]; truncated: boolean};
export function Content({
  file,
  renderRows,
}: {
  file: Artifact;
  renderRows?: (rows: string[][]) => ReactNode;
}) {
  const [payload, setPayload] = useState<Payload>();
  const [error, setError] = useState(false);
  const [raw, setRaw] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    setPayload(undefined);
    setError(false);
    fetch(api(file.id), {signal: abort.signal})
      .then((response) => {
        if (!response.ok) throw Error();
        return response.json();
      })
      .then((response) => {
        if (!abort.signal.aborted) setPayload(response);
      })
      .catch(() => {
        if (!abort.signal.aborted) setError(true);
      });
    return () => abort.abort();
  }, [file.id]);
  if (error)
    return <Empty>이 파일을 읽을 수 없습니다. 경로 또는 색인 시점을 확인하세요.</Empty>;
  if (!payload) return <Empty>미리보기 읽는 중…</Empty>;
  const md = /\.md$/i.test(file.path);
  return (
    <>
      {payload.truncated && (
        <p className="hint">
          파일의 앞부분만 표시합니다. 검색과 정렬도 이 범위에 적용됩니다.
        </p>
      )}
      {payload.rows ? (
        renderRows ? (
          renderRows(payload.rows)
        ) : (
          <Grid rows={payload.rows} />
        )
      ) : (
        <>
          {md && (
            <button className="quiet" onClick={() => setRaw(!raw)}>
              {raw ? '문서로 보기' : '텍스트로 보기'}
            </button>
          )}
          {md && !raw ? <Markdown text={payload.text || ''} /> : <pre>{payload.text}</pre>}
        </>
      )}
    </>
  );
}
export function Preview({file}: {file: Artifact}) {
  return (
    <div className="preview" key={file.id}>
      <header>
        <Glyph kind={file.kind} />
        <b>{file.title}</b>
        <span className="subtle">{bytes(file.size)}</span>
      </header>
      <code className="filepath">{file.path}</code>
      {file.preview === 'image' ? (
        <Figure file={file} />
      ) : file.preview === 'metadata' ? (
        <>
          <p className="hint row">
            <FileQuestion />
            파일 정보만 제공합니다. 원본은 전용 프로그램으로 열어 주세요.
          </p>
          <Facts
            rows={[
              ['유형', display(kinds, file.kind)],
              ['수정', date(file.modified, true)],
            ]}
          />
        </>
      ) : (
        <Content file={file} />
      )}
    </div>
  );
}
export function Browser({exp, run}: {exp: Experiment; run?: Run}) {
  const {route, catalog} = usePortal();
  const analysis = collectionFor(catalog, exp.key);
  const filter = route.query.get('kind') || '';
  const all = [...(run?.artifacts || []), ...exp.artifacts];
  const {entries: files, index, selected} = browserFiles(exp, run, route.query);
  const id = route.query.get('artifact');
  const file = selected?.file;
  const view =
    file && !selected?.scope
      ? analysis?.entry.views.find((v) => v.artifact === file.id)
      : undefined;
  const jump = (item: (typeof files)[number]) =>
    change(route, {
      artifact: item.file.id,
      run: item.scope || route.query.get('run') || undefined,
      scope: item.scope ? 'run' : 'common',
    });
  const types = [...new Set(all.map((a) => a.kind))];
  if ((id && file?.id !== id && file?.former_id !== id) || (filter && !file))
    return (
      <Empty>
        선택한 파일을 현재 색인에서 찾을 수 없습니다. 변경된 결과인지 다시 확인하세요.{' '}
        <a href={change(route, {artifact: undefined, kind: undefined})}>결과물 목록 열기</a>
      </Empty>
    );
  if (!file) return <Empty>등록된 결과 파일이 없습니다.</Empty>;
  return (
    <>
      <div className="row wrap selector">
        <select
          aria-label="결과 유형"
          value={filter}
          onChange={(e) => {
            location.hash = change(route, {artifact: undefined, kind: e.target.value});
          }}
        >
          <option value="">전체 유형</option>
          {types.map((k) => (
            <option key={k} value={k}>
              {display(kinds, k)}
            </option>
          ))}
        </select>
        <select
          className="stretch"
          value={index}
          aria-label="결과 파일"
          onChange={(e) => (location.hash = jump(files[Number(e.target.value)]))}
        >
          {files.map(({file: f, scope, key}, i) => (
            <option key={key} value={i}>
              {scope ? '실행' : '공통'} · {f.title}
            </option>
          ))}
        </select>
        <div className="row">
          <button
            aria-label="이전 파일"
            onClick={() => (location.hash = jump(files[index - 1]))}
            disabled={index === 0}
          >
            <ChevronLeft />
          </button>
          <span>
            {index + 1} / {files.length}
          </span>
          <button
            aria-label="다음 파일"
            onClick={() => (location.hash = jump(files[index + 1]))}
            disabled={index === files.length - 1}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      {analysis?.entry.views.map((item) => {
        const owner = referencedOwner(analysis.collection, analysis.entry, item);
        return owner ? (
          <a
            className="hint"
            key={item.id}
            href={link('experiments', owner, {
              tab: 'results',
              scope: 'common',
              artifact: item.artifact,
            })}
          >
            참조 · {owner} · {item.label}
          </a>
        ) : null;
      })}
      {view && analysis && (
        <a href={destination(analysis.collection, analysis.entry, view.id)}>분석에서 보기</a>
      )}
      <Preview key={file.id} file={file} />
      <div className="file-list">
        {files.map(({file: f, scope, key}, i) => (
          <a
            className="row"
            href={jump(files[i])}
            key={key}
            aria-current={i === index ? 'page' : undefined}
          >
            <Glyph kind={f.kind} />
            <span className="clip">{f.title}</span>
            <small>{scope ? '실행' : '공통'}</small>
            <code className="clip">{f.path.split('/').at(-1)}</code>
          </a>
        ))}
      </div>
    </>
  );
}
