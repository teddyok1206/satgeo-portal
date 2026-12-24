/** Project manuscripts stay out of the catalog, URL, local storage and experiment ledger. */
/*! KaTeX
The MIT License (MIT)

Copyright (c) 2013-2020 Khan Academy and other contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/
import {render} from 'katex';
import {memo, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {BookOpen, Check, Code2, Copy, FileText, PencilLine, RefreshCw, X} from 'lucide-react';
import type {Project} from './model.ts';
import {Markdown} from './artifacts.tsx';

type Version = {text: string; revision: string; modified: string; editable: boolean};
const outline = '## Abstract\n\n\n## 1. Introduction\n\n\n## 2. Methods\n\n';
const endpoint = (id: string) => '/api/project-frames/' + encodeURIComponent(id);

/** Typeset locally. Invalid or unsupported TeX stays visible in source form. */
function Equation({tex, block = false}: {tex: string; block?: boolean}) {
  const element = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const node = element.current!;
    try {
      if (tex.length > 4096) throw new Error();
      render(tex, node, {
        output: 'mathml',
        displayMode: block,
        trust: false,
        strict: 'error',
        maxExpand: 250,
        maxSize: 20,
        throwOnError: true,
      });
    } catch {
      node.textContent = tex;
    }
  }, [tex, block]);
  return <span className="equation" title={tex} ref={element} />;
}

function paperInline(line: string) {
  return line
    .split(/(`[^`]+`|\$[^$]+\$|\*\*[^*]+\*\*|\*[^*]+\*|!?\[[^\]]{1,400}\]\([^)]+\))/)
    .map((s, i) => {
      if (i % 2 === 0) return s;
      if (s.startsWith('`')) return <code key={i}>{s.slice(1, -1)}</code>;
      if (s.startsWith('$')) return <Equation key={i} tex={s.slice(1, -1)} />;
      if (s.startsWith('**')) return <strong key={i}>{s.slice(2, -2)}</strong>;
      if (s.startsWith('*')) return <em key={i}>{s.slice(1, -1)}</em>;
      // A reference is never an instruction to open a path or fetch a URL.
      const middle = s.indexOf('](');
      return (
        <span key={i} className="paper-reference" title={s.slice(middle + 2, -1)}>
          {s[0] === '!' ? '그림 · ' : ''}
          {s.slice(s.indexOf('[') + 1, middle)}
        </span>
      );
    });
}

export const Paper = memo(function Paper({text}: {text: string}) {
  const paper = useRef<HTMLDivElement>(null);
  const sections: string[] = [];
  let fenced = false;
  for (const line of text.split(/\r?\n/)) {
    if (line.startsWith('```')) fenced = !fenced;
    if (!fenced && /^#{1,6} /.test(line)) sections.push(line.replace(/^#+ /, ''));
  }
  function jump(i: number) {
    paper.current?.querySelectorAll('article h3')[i]?.scrollIntoView({block: 'start'});
  }
  return (
    <div className="paper" ref={paper}>
      {sections.length > 6 ? (
        <label className="paper-toc">
          원고 목차
          <select
            aria-label="절 이동"
            value=""
            onChange={(e) => jump(Number(e.target.value))}
          >
            <option value="" disabled>
              전체 {sections.length}개 제목
            </option>
            {sections.map((s, i) => (
              <option value={i} key={i}>
                {s}
              </option>
            ))}
          </select>
        </label>
      ) : (
        sections.length > 1 && (
          <nav aria-label="원고 목차">
            {sections.map((s, i) => (
              <button className="quiet" key={i} onClick={() => jump(i)}>
                {s}
              </button>
            ))}
          </nav>
        )
      )}
      <Markdown
        text={text}
        inline={paperInline}
        equation={(tex) => <Equation tex={tex} block />}
      />
    </div>
  );
});

function Editor({
  project,
  initial,
  finish,
}: {
  project: Project;
  initial: Version;
  finish: (saved?: Version) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const key = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState(initial.text);
  const [preview, setPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const dirty = initial.text !== draft;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    input.current?.focus();
    return () => node.close();
  }, []);
  useEffect(() => {
    if (!dirty) return;
    const guard = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);
  function close() {
    if (!busy && (!dirty || window.confirm('저장하지 않은 편집 내용을 버릴까요?'))) finish();
  }
  async function save() {
    if (busy || !dirty) return;
    if (
      initial.text.trim() &&
      !draft.trim() &&
      !window.confirm('원고의 모든 내용을 지우고 빈 파일로 저장할까요?')
    )
      return;
    const code = key.current?.value.trim();
    setBusy(true);
    setError('');
    try {
      const response = await fetch('/api/project-links', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Portal-Project': 'save-frame',
          ...(code ? {'X-Project-Key': code} : {}),
        },
        body: JSON.stringify({
          action: 'save-frame',
          project_id: project.id,
          revision: initial.revision,
          text: draft,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || '저장하지 못했습니다.');
      finish(payload);
    } catch (e) {
      setError(
        e instanceof Error
          ? e.message
          : '저장 여부를 확인할 수 없습니다. 편집 내용을 복사하고 원본을 확인하세요.',
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <dialog
      ref={dialog}
      className="paper-editor"
      aria-label="논문 초안 편집"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <header className="row wrap">
        <PencilLine />
        <strong className="clip">{project.title}</strong>
        <code>frame.md</code>
        <button className="quiet" disabled={busy} onClick={close} aria-label="편집 닫기">
          <X />
        </button>
      </header>
      <div className="row wrap">
        <button aria-pressed={!preview} onClick={() => setPreview(false)}>
          <Code2 />
          Markdown
        </button>
        <button aria-pressed={preview} onClick={() => setPreview(true)}>
          <BookOpen />
          미리보기
        </button>
        {!draft && !preview && (
          <button
            className="quiet"
            onClick={() => {
              setDraft(outline);
              input.current?.focus();
              input.current?.setSelectionRange(13, 13);
            }}
          >
            기본 목차 삽입
          </button>
        )}
        <button
          className="quiet"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(draft);
              setCopied(true);
            } catch {
              setError('원고를 직접 선택해 복사하세요.');
            }
          }}
        >
          <Copy />
          {copied ? '복사됨' : '원고 복사'}
        </button>
      </div>
      <div className="paper-work">
        <textarea
          ref={input}
          hidden={preview}
          aria-label="Markdown 원고"
          placeholder="확인된 내용부터 작성하세요."
          value={draft}
          spellCheck={false}
          readOnly={busy}
          onChange={(e) => {
            setDraft(e.target.value);
            setCopied(false);
          }}
        />
        {preview &&
          (draft.trim() ? <Paper text={draft} /> : <p>아직 작성한 내용이 없습니다.</p>)}
      </div>
      {error && <p role="alert">{error}</p>}
      <footer className="row wrap">
        <details>
          <summary>Mac 승인 대신 프로젝트 코드 사용</summary>
          <label>
            <code>./portal project-key</code>로 발급한 5분 코드{' '}
            <input
              ref={key}
              type="password"
              autoComplete="off"
              aria-label="프로젝트 승인 코드"
            />
          </label>
        </details>
        <button onClick={close} disabled={busy}>
          취소
        </button>
        <button className="primary" disabled={!dirty || busy} onClick={() => void save()}>
          <Check />
          {busy ? '승인 확인 중…' : '원고 저장'}
        </button>
      </footer>
    </dialog>
  );
}

export function ProjectFrame({project}: {project: Project}) {
  const [documentVersion, setDocumentVersion] = useState<Version>();
  const [error, setError] = useState('');
  const [raw, setRaw] = useState(false);
  const [editing, setEditing] = useState<Version>();
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState('');
  const previous = useRef('');
  useEffect(() => {
    if (editing) return;
    const controller = new AbortController();
    let pending = false;
    async function read() {
      if (pending || document.hidden) return;
      pending = true;
      try {
        const r = await fetch(endpoint(project.id), {
          headers: {
            'X-Portal-Frame': 'read',
            ...(previous.current ? {'If-None-Match': '"' + previous.current + '"'} : {}),
          },
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        if (r.status !== 304) {
          const value = await r.json();
          if (controller.signal.aborted) return;
          if (!r.ok) throw new Error(value.detail);
          if (previous.current) setNotice('외부에서 저장한 원고를 반영했습니다.');
          previous.current = value.revision;
          setDocumentVersion(value);
        }
        setError('');
      } catch (e) {
        if (!controller.signal.aborted) {
          previous.current = '';
          setDocumentVersion(undefined);
          setError(e instanceof Error ? e.message : '원고를 읽을 수 없습니다.');
        }
      } finally {
        pending = false;
      }
    }
    void read();
    const timer = window.setInterval(read, 5000);
    document.addEventListener('visibilitychange', read);
    return () => {
      controller.abort();
      clearInterval(timer);
      document.removeEventListener('visibilitychange', read);
    };
  }, [project.id, refresh, editing]);
  const doc = documentVersion;
  return (
    <section className="project-paper" aria-label="논문 초안">
      <header className="row wrap">
        <FileText />
        <code>frame.md</code>
        {doc && (
          <time dateTime={doc.modified}>
            수정 {new Date(doc.modified).toLocaleString('ko-KR')}
          </time>
        )}
        <button
          className="quiet"
          title="원고 새로고침"
          aria-label="원고 새로고침"
          onClick={() => setRefresh((r) => r + 1)}
        >
          <RefreshCw />
        </button>
        {doc?.text && (
          <button aria-pressed={raw} onClick={() => setRaw(!raw)}>
            {raw ? <BookOpen /> : <Code2 />}
            {raw ? '미리보기' : '원문'}
          </button>
        )}
        {doc?.editable && (
          <button
            className="primary"
            onClick={() => {
              setEditing(doc);
              setNotice('');
            }}
          >
            <PencilLine />
            {doc.text ? '편집' : '작성 시작'}
          </button>
        )}
      </header>
      {error ? (
        <p role="alert">{error}</p>
      ) : !doc ? (
        <p role="status">원고를 확인하고 있습니다.</p>
      ) : (
        <>
          {notice && <small role="status">{notice}</small>}
          {!doc.text.trim() ? (
            <div className="paper-empty">
              <h2>아직 작성한 원고가 없습니다</h2>
              <p>Abstract · Introduction · Method</p>
              <p>
                {doc.editable ? '직접 작성하거나 연구 에이전트가 ' : '연구 에이전트가 '}
                프로젝트의 <code>frame.md</code>를 수정하면 여기에 반영됩니다.
              </p>
            </div>
          ) : raw ? (
            <pre>{doc.text}</pre>
          ) : (
            <Paper text={doc.text} />
          )}
        </>
      )}
      {editing && (
        <Editor
          project={project}
          initial={editing}
          finish={(saved) => {
            if (saved) {
              previous.current = saved.revision;
              setDocumentVersion(saved);
              setRaw(false);
              setNotice('frame.md에 저장했습니다.');
            }
            setEditing(undefined);
          }}
        />
      )}
    </section>
  );
}
