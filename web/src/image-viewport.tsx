import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react';
import {recall, remember} from './preferences.ts';
import {useSave} from './use-save.ts';
import {Minus, Plus, RotateCcw} from 'lucide-react';
import {
  clampView,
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
        title="화면에 맞추기"
        onClick={() => emit({type: 'viewport', value: initial.viewport, fit: true})}
      >
        <RotateCcw />
      </button>
    </div>
  );
}

/** Continue a direct gesture from the visible frame of an interrupted fit. */
function displayedView(
  image: HTMLImageElement | null,
  target: Viewport,
  fit?: boolean,
): Viewport {
  if (!fit || !image?.clientWidth || !image.clientHeight || !image.getAnimations().length) {
    return target;
  }
  const matrix = new DOMMatrixReadOnly(getComputedStyle(image).transform);
  return clampView({
    zoom: matrix.a,
    x: matrix.e / image.clientWidth,
    y: matrix.f / image.clientHeight,
  });
}

export function ImageViewport({input, props}: {input: ModuleInput; props: ModuleProps}) {
  const host = useRef<HTMLDivElement>(null);
  const image = useRef<HTMLImageElement>(null);
  const drag = useRef<{px: number; py: number; view: Viewport} | null>(null);
  const [failed, setFailed] = useState(false);
  const [size, setSize] = useState<{width: number; height: number}>();
  const [pointer, setPointer] = useState<string>();
  const [decoded, setDecoded] = useState<{w: number; h: number}>();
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
    state: {viewport, fit},
    emit,
    config,
    expanded,
  } = props;
  const {zoom, x, y} = viewport;
  useLayoutEffect(() => setPointer(undefined), [viewport, expanded]);
  useEffect(() => {
    const node = host.current;
    if (!node) return;
    function wheel(event: WheelEvent) {
      const img = image.current;
      if (!img?.clientWidth || !img.clientHeight) return;
      event.preventDefault();
      const view = displayedView(img, viewport, fit);
      const rect = img.getBoundingClientRect();
      const cx = (event.clientX - rect.left - rect.width / 2) / img.clientWidth + view.x;
      const cy = (event.clientY - rect.top - rect.height / 2) / img.clientHeight + view.y;
      emit({
        type: 'viewport',
        value: zoomView(view, Math.exp(-event.deltaY * 0.002), cx, cy),
      });
    }
    node.addEventListener('wheel', wheel, {passive: false});
    return () => node.removeEventListener('wheel', wheel);
  }, [emit, viewport, fit]);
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
    <figure className="module-image" data-scientific="">
      <figcaption>
        <span title={file.title}>{file.title}</span>
        <small>{input.source}</small>
      </figcaption>
      <div
        className="image-surface"
        data-viewport={file.id}
        data-fit={fit || undefined}
        data-zoom={zoom}
        data-pan-x={x}
        data-pan-y={y}
        style={{
          height:
            config.height === 'pair'
              ? 'var(--paired-image-height)'
              : expanded
                ? '66vh'
                : Number(config.height || 340),
        }}
        ref={host}
        tabIndex={0}
        role="group"
        aria-label={file.title + ' 확대 및 이동'}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing || event.metaKey || event.ctrlKey || event.altKey)
            return;
          if (event.key === '0') {
            event.preventDefault();
            emit({type: 'viewport', value: initial.viewport, fit: true});
            return;
          }
          const dx =
            (event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0) * 0.1;
          const dy = (event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0) * 0.1;
          if (dx || dy) {
            event.preventDefault();
            const view = displayedView(image.current, viewport, fit);
            emit({
              type: 'viewport',
              value: {zoom: view.zoom, x: view.x + dx, y: view.y + dy},
            });
          }
        }}
        onDoubleClick={() =>
          emit({
            type: 'viewport',
            value: zoom === 1 ? zoomView(viewport, 2) : initial.viewport,
            fit: zoom === 1 ? undefined : true,
          })
        }
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          setPointer(undefined);
          const view = displayedView(image.current, viewport, fit);
          if (fit) emit({type: 'viewport', value: view});
          drag.current = {px: e.clientX, py: e.clientY, view};
        }}
        onPointerLeave={() => setPointer(undefined)}
        onPointerMove={(e) => {
          const start = drag.current,
            img = image.current;
          if (size && img?.naturalWidth && !start) {
            // Coordinates are meaningful only while this pixel stays under the cursor.
            if (fit && img.getAnimations().length) return;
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
          key={file.id}
          ref={image}
          alt={file.title}
          draggable={false}
          src={'/api/artifacts/' + encodeURIComponent(file.id)}
          style={{transform: `translate(${x * 100}%,${y * 100}%) scale(${zoom})`}}
          onLoad={({currentTarget: i}) => setDecoded({w: i.naturalWidth, h: i.naturalHeight})}
          onError={() => setFailed(true)}
        />
      </div>
      {size && (
        <small data-pixels="" className="subtle">
          원본 {size.width} × {size.height} px
          {decoded && (size.width !== decoded.w || size.height !== decoded.h) && (
            <>
              {' '}
              · 축소본 {decoded.w} × {decoded.h} px
            </>
          )}
          {' · '}브라우저 보간(auto) · {pointer || '그림 위에서 좌표 확인'}
        </small>
      )}
    </figure>
  );
}

/** Resize both panes in one layout pass. The camera and artifact identity stay intact. */
export function ComparisonPanes({
  name,
  children: [left, right],
  memory,
}: {
  name: string;
  memory?: ModuleProps['memory'];
  children: [ReactNode, ReactNode];
}) {
  const id = useId();
  const [ratio, setRatio] = useState(() => {
    const saved = memory && recall(memory.scope, 'split', memory.revision);
    return typeof saved === 'number' && saved >= 20 && saved <= 80 ? saved : 50;
  });
  useSave(memory?.revision || id, ratio, () => {
    if (memory) remember(memory.scope, 'split', memory.revision, ratio);
  });
  function move(value: number) {
    // A whole percentage would make the divider jump on wide displays.
    setRatio(Math.round(Math.min(80, Math.max(20, value)) * 100) / 100);
  }
  return (
    <div
      className={'split resizable-pair ' + name}
      data-scientific=""
      style={{'--pane-a': ratio + 'fr', '--pane-b': 100 - ratio + 'fr'} as CSSProperties}
    >
      <div id={id}>{left}</div>
      <div
        className="comparison-divider"
        role="separator"
        tabIndex={0}
        aria-label="왼쪽 그림 너비"
        aria-orientation="vertical"
        aria-controls={id}
        aria-valuemin={20}
        aria-valuemax={80}
        aria-valuenow={ratio}
        aria-valuetext={ratio + '%'}
        title="끌거나 ← → 로 조절 · 더블클릭 또는 Enter로 균등 분할"
        onKeyDown={(event) => {
          switch (event.key) {
            case 'ArrowLeft':
              move(ratio - 2);
              break;
            case 'ArrowRight':
              move(ratio + 2);
              break;
            case 'Home':
              move(20);
              break;
            case 'End':
              move(80);
              break;
            case 'Enter':
              move(50);
              break;
            default:
              return;
          }
          event.preventDefault();
        }}
        onDoubleClick={() => move(50)}
        onPointerDown={(event) => {
          if (event.button === 0) event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          const divider = event.currentTarget;
          if (!divider.hasPointerCapture(event.pointerId)) return;
          const box = divider.parentElement!.getBoundingClientRect();
          const width = divider.offsetWidth;
          if (box.width > width)
            move((100 * (event.clientX - box.left - width / 2)) / (box.width - width));
        }}
      />
      <div>{right}</div>
    </div>
  );
}
