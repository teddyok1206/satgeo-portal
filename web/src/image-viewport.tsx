import {useEffect, useRef, useState} from 'react';
import {Minus, Plus, RotateCcw} from 'lucide-react';
import {
  initial,
  zoomView,
  type ModuleInput,
  type ModuleProps,
  type Viewport,
} from './module-api.ts';

export function ZoomControls({state: {viewport}, emit}: ModuleProps) {
  const zoom = (factor: number) =>
    emit({type: 'viewport', value: zoomView(viewport, factor)});
  return (
    <div className="row zoom-controls">
      <button
        data-action="zoom-out"
        aria-label="축소"
        disabled={viewport.zoom <= 1}
        onClick={() => zoom(1 / 1.5)}
      >
        <Minus />
      </button>
      <output>{Math.round(viewport.zoom * 100)}%</output>
      <button
        data-action="zoom-in"
        aria-label="확대"
        disabled={viewport.zoom >= 16}
        onClick={() => zoom(1.5)}
      >
        <Plus />
      </button>
      <button
        data-action="reset"
        aria-label="배율과 위치 초기화"
        onClick={() => emit({type: 'viewport', value: initial.viewport})}
      >
        <RotateCcw />
      </button>
    </div>
  );
}
export function ImageViewport({input, props}: {input: ModuleInput; props: ModuleProps}) {
  const host = useRef<HTMLDivElement>(null);
  const image = useRef<HTMLImageElement>(null);
  const drag = useRef<{px: number; py: number; view: Viewport} | null>(null);
  const [failed, setFailed] = useState(false);
  const [size, setSize] = useState<{width: number; height: number}>();
  const [pointer, setPointer] = useState<string>();
  const raster =
    input.type === 'artifact' && /[.](?:png|jpe?g)$/i.test(input.artifact.path)
      ? input.artifact.id
      : undefined;
  useEffect(() => {
    setPointer(undefined);
    setSize(undefined);
    setFailed(false);
    if (!raster) return;
    const abort = new AbortController();
    fetch('/api/artifacts/' + encodeURIComponent(raster) + '/dimensions', {
      signal: abort.signal,
    })
      .then((response) => (response.ok ? response.json() : undefined))
      .then((value) => {
        if (!abort.signal.aborted) setSize(value);
      })
      .catch(() => {
        /* Header unavailable. The preview may still be readable. */
      });
    return () => abort.abort();
  }, [raster]);
  const {
    state: {viewport},
    emit,
    config,
    expanded,
  } = props;
  const {zoom, x, y} = viewport;
  useEffect(() => {
    const node = host.current;
    if (!node) return;
    function wheel(event: WheelEvent) {
      const img = image.current;
      if (!img?.clientWidth || !img.clientHeight) return;
      event.preventDefault();
      const rect = img.getBoundingClientRect();
      const cx = (event.clientX - rect.left - rect.width / 2) / img.clientWidth + x;
      const cy = (event.clientY - rect.top - rect.height / 2) / img.clientHeight + y;
      emit({
        type: 'viewport',
        value: zoomView(viewport, Math.exp(-event.deltaY * 0.002), cx, cy),
      });
    }
    node.addEventListener('wheel', wheel, {passive: false});
    return () => node.removeEventListener('wheel', wheel);
  }, [emit, viewport, x, y]);
  if (input.type !== 'artifact' || input.artifact.preview !== 'image')
    throw new Error('Expected image');
  const file = input.artifact;
  if (failed)
    return (
      <p className="hint" data-panel-error="">
        그림의 형식, 용량 또는 색인 시점을 확인하세요.
      </p>
    );
  return (
    <figure className="module-image">
      <figcaption>
        <span>{file.title}</span>
        <small>{input.source}</small>
      </figcaption>
      <div
        className="image-surface"
        data-viewport={file.id}
        data-zoom={zoom}
        data-pan-x={x}
        data-pan-y={y}
        style={{height: expanded ? '66vh' : Number(config.height || 340)}}
        ref={host}
        tabIndex={0}
        role="group"
        aria-label={file.title + ' 확대 및 이동'}
        onKeyDown={(event) => {
          const dx =
            (event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0) * 0.1;
          const dy = (event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0) * 0.1;
          if (dx || dy) {
            event.preventDefault();
            emit({type: 'viewport', value: {zoom, x: x + dx, y: y + dy}});
          }
        }}
        onDoubleClick={() =>
          emit({
            type: 'viewport',
            value: zoom === 1 ? zoomView(viewport, 2) : initial.viewport,
          })
        }
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          setPointer(undefined);
          drag.current = {px: e.clientX, py: e.clientY, view: viewport};
        }}
        onPointerLeave={() => setPointer(undefined)}
        onPointerMove={(e) => {
          const start = drag.current,
            img = image.current;
          if (size && img?.naturalWidth && !start) {
            const rect = img.getBoundingClientRect();
            const px = Math.floor(((e.clientX - rect.left) * size.width) / rect.width);
            const py = Math.floor(((e.clientY - rect.top) * size.height) / rect.height);
            setPointer(
              px >= 0 && py >= 0 && px < size.width && py < size.height
                ? 'x ' + px + ' · y ' + py
                : undefined,
            );
          }
          if (
            !start ||
            !img?.clientWidth ||
            !img.clientHeight ||
            !e.currentTarget.hasPointerCapture(e.pointerId)
          )
            return;
          emit({
            type: 'viewport',
            value: {
              zoom: start.view.zoom,
              x: start.view.x + (e.clientX - start.px) / img.clientWidth,
              y: start.view.y + (e.clientY - start.py) / img.clientHeight,
            },
          });
        }}
        onLostPointerCapture={() => (drag.current = null)}
      >
        <img
          ref={image}
          alt={file.title}
          draggable={false}
          src={'/api/artifacts/' + encodeURIComponent(file.id)}
          style={{transform: `translate(${x * 100}%,${y * 100}%) scale(${zoom})`}}
          onError={() => setFailed(true)}
        />
      </div>
      {size && (
        <small data-pixels="" className="subtle">
          원본 {size.width} × {size.height} px · {pointer || '그림 위에서 좌표 확인'}
        </small>
      )}
    </figure>
  );
}
