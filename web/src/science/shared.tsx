import {useEffect, useRef, useState, type ReactNode} from 'react';
import type {ModuleInput, ModuleProps, Viewport} from '../module-api.ts';
import {zoomView} from '../module-api.ts';

export function source(input: ModuleInput, suffix: string) {
  if (input.type !== 'artifact' || !input.artifact.path.toLowerCase().endsWith('.' + suffix))
    throw Error('Expected ' + suffix);
  return '/api/science/' + encodeURIComponent(input.artifact.id);
}
function request(url: string) {
  const abort = new AbortController();
  const promise = fetch(url, {signal: abort.signal, redirect: 'error'}).then((res) => {
    if (!res.ok || !res.headers.get('content-type')?.includes('application/json'))
      throw Error('Unavailable');
    return res.json() as Promise<unknown>;
  });
  return {abort, promise, readers: 0};
}
// Simultaneous panels share one response. No cached data after the last unmount.
const active = new Map<string, ReturnType<typeof request>>();
export function Document<T>({
  file,
  parse,
  children,
}: {
  file: ModuleInput;
  parse: (value: unknown) => T;
  children: (data: T) => ReactNode;
}) {
  const url = source(file, 'json');
  const [state, setState] = useState<{url: string; data?: T; error?: string}>();
  useEffect(() => {
    const record = active.get(url) ?? request(url);
    active.set(url, record);
    record.readers++;
    let current = true;
    record.promise.then(
      (value) => {
        if (!current) return;
        try {
          setState({url, data: parse(value)});
        } catch (e) {
          setState({url, error: e instanceof Error ? e.message : '입력 형식 오류'});
        }
      },
      () => {
        if (current)
          setState({
            url,
            error: '결과 파일을 확인할 수 없습니다. 등록 형식과 버전을 확인하세요.',
          });
      },
    );
    return () => {
      current = false;
      if (--record.readers === 0) {
        active.delete(url);
        record.abort.abort();
      }
    };
  }, [url, parse]);
  if (state?.url !== url) return <small>결과를 읽는 중…</small>;
  if (!state.data)
    return (
      <p data-panel-error="" role="status">
        {state.error}
      </p>
    );
  return (
    <div className="science" key={url}>
      {children(state.data)}
      <small>{file.source}</small>
    </div>
  );
}

export function Details({item}: {item?: {label: string; attributes: string[][]}}) {
  if (!item) return null;
  return (
    <div className="science-details">
      <b>{item.label}</b>
      {item.attributes.map(([k, v]) => (
        <span key={k}>
          {k} {v}
        </span>
      ))}
    </div>
  );
}

/** Pan relative to the fitted extent and zoom around the pointer. */
export function useCamera(view: Viewport, emit: ModuleProps['emit']) {
  const drag = useRef<{id: number; x: number; y: number; view: Viewport} | undefined>(
    undefined,
  );
  const ref = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      if (e.deltaY === 0) return;
      e.preventDefault();
      const box = el.getBoundingClientRect();
      emit({
        type: 'viewport',
        value: zoomView(
          view,
          Math.exp(-e.deltaY * 0.002),
          (e.clientX - box.left) / box.width - 0.5,
          (e.clientY - box.top) / box.height - 0.5,
        ),
      });
    };
    el.addEventListener('wheel', wheel, {passive: false});
    return () => el.removeEventListener('wheel', wheel);
  }, [emit, view]);
  return {
    ref,
    onPointerDown: (e: React.PointerEvent<SVGSVGElement>) => {
      if (e.button !== 0) return;
      drag.current = {id: e.pointerId, x: e.clientX, y: e.clientY, view};
    },
    onPointerUp: () => {
      drag.current = undefined;
    },
    onPointerCancel: () => {
      drag.current = undefined;
    },
    onLostPointerCapture: () => {
      drag.current = undefined;
    },
    onPointerMove: (e: React.PointerEvent<SVGSVGElement>) => {
      const d = drag.current;
      if (!d || d.id !== e.pointerId || !(e.buttons & 1)) return;
      if (!e.currentTarget.hasPointerCapture(e.pointerId)) {
        if (Math.hypot(e.clientX - d.x, e.clientY - d.y) < 3) return;
        e.currentTarget.setPointerCapture(e.pointerId);
      }
      const box = e.currentTarget.getBoundingClientRect();
      emit({
        type: 'viewport',
        value: {
          zoom: d.view.zoom,
          x: d.view.x + (e.clientX - d.x) / box.width,
          y: d.view.y + (e.clientY - d.y) / box.height,
        },
      });
    },
    onKeyDown: (e: React.KeyboardEvent<SVGSVGElement>) => {
      if (e.nativeEvent.isComposing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === '0') {
        e.preventDefault();
        emit({type: 'viewport', value: {zoom: 1, x: 0, y: 0}, fit: true});
        return;
      }
      const x = Number(e.key === 'ArrowLeft') - Number(e.key === 'ArrowRight');
      const y = Number(e.key === 'ArrowUp') - Number(e.key === 'ArrowDown');
      if (!x && !y) return;
      e.preventDefault();
      emit({
        type: 'viewport',
        value: {zoom: view.zoom, x: view.x + x / 10, y: view.y + y / 10},
      });
    },
  };
}
export function transform({zoom, x, y}: Viewport, w: number, h: number) {
  return (
    'translate(' +
    ((1 - zoom) / 2 + x) * w +
    ' ' +
    ((1 - zoom) / 2 + y) * h +
    ') scale(' +
    zoom +
    ')'
  );
}
