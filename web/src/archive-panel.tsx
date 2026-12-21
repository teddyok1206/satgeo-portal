import {useState} from 'react';
import {FileImage, Files, Maximize2, Minimize2, RefreshCw} from 'lucide-react';
import {link} from './model.ts';
import {type Application, type ObservationNote} from './services.ts';
import {Expandable, usePortal} from './ui.tsx';

/** Display a recorded result without invoking the source application. */
export function ArchivePanel({app, note}: {app: Application; note: ObservationNote}) {
  const {catalog} = usePortal();
  const [expanded, setExpanded] = useState(false);
  const [revision, setRevision] = useState(0);
  const [failed, setFailed] = useState(false);
  const key = app.experiment_keys?.[0];
  const experiment = catalog.experiments.find((e) => e.key === key);
  const src = app.archive
    ? '/api/summary-image'
    : note.artifact
      ? '/api/artifacts/' + encodeURIComponent(note.artifact)
      : undefined;
  if (!src) return null;
  return (
    <Expandable
      expanded={expanded}
      close={() => setExpanded(false)}
      title={app.title}
      cls="app-window"
    >
      <div className="row wrap frame-tools">
        <strong>
          {app.title} · {note.label}
        </strong>
        <button
          data-action="app-refresh"
          onClick={() => {
            setFailed(false);
            setRevision((n) => n + 1);
          }}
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
      </div>
      {failed ? (
        <p className="hint" role="alert">
          저장된 이미지를 열 수 없습니다. 사본과 파일 식별자를 확인하세요.
        </p>
      ) : (
        <img
          className="archive-image"
          key={revision}
          src={src + (revision ? '?refresh=' + revision : '')}
          alt={app.title + ' · ' + note.label}
          onError={() => setFailed(true)}
        />
      )}
      {expanded && <small>{note.detail}</small>}
      {key && !app.archive && (
        <nav className="row wrap archive-files" aria-label="실험 파일">
          <code>{experiment?.experiment_id || key}</code>
          {note.run && note.artifact && (
            <a
              className="button"
              href={link('experiments', key, {
                tab: 'results',
                run: note.run,
                artifact: note.artifact,
              })}
            >
              <FileImage />
              {note.run} 결과 열기
            </a>
          )}
          {note.common && (
            <a
              className="button"
              href={link('experiments', key, {tab: 'results', artifact: note.common})}
            >
              <Files />
              실험 공통 자료 열기
            </a>
          )}
        </nav>
      )}
    </Expandable>
  );
}
