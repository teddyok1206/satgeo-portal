import {ArrowDown, ArrowUp, ChevronLeft, ChevronRight} from 'lucide-react';
import {useInstrument} from '../../readout.tsx';
import {recall, record, remember} from '../../preferences.ts';
import {useSave} from '../../use-save.ts';
import {observation, trail} from '../../science/clock.ts';
import {loadLayers, saveLayers} from '../../science/layers.ts';
import {useMemo, useRef, useState} from 'react';
import {ZoomControls} from '../../image-viewport.tsx';
import {clampView, initial, type ModuleProps} from '../../module-api.ts';
import {readMap, unproject} from '../../science/data.ts';
import {Details, Document, source, transform, useCamera} from '../../science/shared.tsx';

type Scene = ReturnType<typeof readMap>;
type Feature = Scene['layers'][number]['features'][number];

function Shape({
  feature: f,
  width,
  height,
  start,
  end,
  radius,
  selected,
  choose,
}: {
  feature: Feature;
  width: number;
  height: number;
  start: number;
  end: number;
  radius: number;
  selected: boolean;
  choose: () => void;
}) {
  const timed = f.stamps.length > 0;
  const coords = f.points.filter(
    (_, i) => !timed || (f.stamps[i] >= start && f.stamps[i] <= end),
  );
  if (!coords.length) return null;
  const points = coords.map(([x, y]) => x * width + ',' + y * height).join(' ');
  const active = timed ? f.stamps.indexOf(end) : 0;
  const dots = timed ? coords : f.type === 'Point' ? coords : [];
  return (
    <g
      data-feature={f.id}
      onClick={choose}
      stroke={selected ? 'white' : 'currentColor'}
      fill="currentColor"
      strokeWidth={selected ? 3 : 1.6}
    >
      <title>{f.label}</title>
      {f.type === 'Polygon' ? (
        <polygon points={points} fillOpacity={0.14} vectorEffect="non-scaling-stroke" />
      ) : (
        coords.length > 1 && (
          <polyline fill="none" points={points} vectorEffect="non-scaling-stroke" />
        )
      )}
      {dots.map((p, i) => (
        <circle
          key={i}
          cx={p[0] * width}
          cy={p[1] * height}
          r={radius * (timed && p !== f.points[active] ? 0.55 : 1)}
          vectorEffect="non-scaling-stroke"
        />
      ))}
    </g>
  );
}

function MapPanel({scene, props}: {scene: Scene; props: ModuleProps}) {
  const {config, state, emit, inputs} = props;
  const {width, height, bbox, layers, times} = scene;
  const {scope = '', revision = ''} = props.memory ?? {};
  const [saved] = useState(() => {
    const s = recall(scope, 'layers', revision);
    return record(s) ? s : {};
  });
  const [stack, setStack] = useState(() =>
    loadLayers(
      [
        ...['raster', 'overlay']
          .filter((k) => inputs[k])
          .map((key) => ({
            key: 'image:' + key,
            label: inputs[key].type === 'artifact' ? inputs[key].artifact.title : key,
            opacity: key === 'raster' ? 100 : Number(config.overlayOpacity),
            href: source(inputs[key], 'png'),
            features: [] as Feature[],
            color: '',
          })),
        ...layers.map((layer) => ({
          ...layer,
          key: 'vector:' + layer.id,
          opacity: 100,
          href: '',
        })),
      ],
      saved.stack,
    ),
  );
  const cursor = useRef<HTMLOutputElement>(null);
  const hint = '경도, 위도 · ' + width + ' × ' + height;
  const [errors, setErrors] = useState<string[]>([]);
  const [startIndex, setStart] = useState(() =>
    typeof saved.start === 'number' ? Math.max(0, times.indexOf(saved.start)) : 0,
  );
  const time = state.time ?? times[Number(config.at)] ?? times[times.length - 1];
  const {start, previous, next, exact, slider} = trail(times, startIndex, time);
  const options = useMemo(
    () =>
      times.map((t, i) => (
        <option key={t} value={i} disabled={t > time}>
          {observation(t)}
        </option>
      )),
    [times, time],
  );
  const layerState = useMemo(() => ({stack: saveLayers(stack), start}), [stack, start]);
  useSave(revision, layerState, () => remember(scope, 'layers', revision, layerState));
  const selected = layers.flatMap((l) => l.features).find((f) => f.id === state.selection);
  const position =
    selected?.type === 'Point'
      ? selected.coordinates[0]
      : selected?.type === 'Track' && time >= start
        ? selected.coordinates[selected.stamps.indexOf(time)]
        : undefined;
  const zoom = Number(config.zoom);
  const view =
    state.viewport === initial.viewport
      ? clampView({
          zoom,
          x: (0.5 - Number(config.centerX)) * zoom,
          y: (0.5 - Number(config.centerY)) * zoom,
        })
      : state.viewport;
  const camera = useCamera(view, emit);
  const point = useInstrument({
    title: typeof config.title === 'string' ? config.title : '경위도 지도',
    status: [
      ...(times.length ? [observation(time)] : []),
      'EPSG:4326',
      Math.round(view.zoom * 100) + '%',
    ],
    values: [
      ['좌표계', 'EPSG:4326 · 경도, 위도'],
      ['영상 격자', width + ' × ' + height + ' px'],
      ['표시 방식', '픽셀 격자 · 최근접 확대'],
      ...(times.length
        ? ([
            ['항적 시작 · UTC', observation(start)],
            [exact < 0 ? '공유 시각 · UTC' : '현재 관측 · UTC', observation(time)],
            ['한국 시각 · KST', observation(time, 'KST')],
          ] as [string, string][])
        : []),
      ...stack.map((layer) => [layer.label, layer.opacity + '%'] as [string, string]),
    ],
  });
  if (config.at !== undefined && !Number.isFinite(times[Number(config.at)]))
    return <p data-panel-error="">초기 관측 번호가 자료 범위를 벗어났습니다.</p>;
  const choose = (id: string) =>
    emit({type: 'selection', value: state.selection === id ? null : id});
  const seek = (i: number) => {
    if (times[i] !== undefined) emit({type: 'time', value: times[i]});
  };
  function reorder(i: number, delta: number) {
    const next = [...stack];
    next.splice(i + delta, 0, ...next.splice(i, 1));
    setStack(next);
  }
  return (
    <>
      <div className="row wrap module-controls">
        <ZoomControls {...props} state={{...state, viewport: view}} />
        <select
          aria-label="관측 객체"
          value={selected?.id ?? ''}
          onChange={(e) => emit({type: 'selection', value: e.target.value || null})}
        >
          <option value="">전체 객체</option>
          {layers.map((l) => (
            <optgroup key={l.id} label={l.label}>
              {l.features.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.label}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </div>
      {times.length > 0 && (
        <div className="science-time">
          <div className="row wrap">
            <label className="row">
              항적 시작
              <select
                title={'이 지도의 항적 표시 시작점 · ' + observation(start, 'KST') + ' KST'}
                aria-label="항적 시작 시각"
                value={startIndex}
                onChange={(e) => setStart(+e.target.value)}
              >
                {options}
              </select>
            </label>
            <button
              aria-label="이전 관측"
              disabled={previous < 0}
              onClick={() => seek(previous)}
            >
              <ChevronLeft />
            </button>
            <button aria-label="다음 관측" disabled={next < 0} onClick={() => seek(next)}>
              <ChevronRight />
            </button>
          </div>
          <div className="row wrap">
            <span>{exact < 0 ? '공유 시각' : '현재 관측'}</span>
            <output title={observation(time, 'KST') + ' KST'} data-time={time}>
              {observation(time)}
            </output>
            <small>UTC</small>
            {exact < 0 && (
              <span className="time-alert" role="status">
                {time < start ? '항적 시작 전' : '해당 시각 표본 없음'}
              </span>
            )}
          </div>
          <input
            type="range"
            aria-label="관측 시각"
            min={startIndex}
            max={times.length - 1}
            aria-valuetext={
              exact < 0 ? '표본 없음 · ' + observation(time) : observation(time)
            }
            value={slider}
            onChange={(e) => seek(+e.target.value)}
          />
        </div>
      )}
      <svg
        {...camera}
        className="science-map"
        tabIndex={0}
        viewBox={'0 0 ' + width + ' ' + height}
        aria-label="경위도 레이어 지도"
        onPointerMove={(e) => {
          camera.onPointerMove(e);
          const b = e.currentTarget.getBoundingClientRect();
          const x = ((e.clientX - b.left) / b.width - 0.5 - view.x) / view.zoom + 0.5;
          const y = ((e.clientY - b.top) / b.height - 0.5 - view.y) / view.zoom + 0.5;
          const [lon, lat] = unproject(bbox, [x, y]);
          const label =
            x >= 0 && x < 1 && y >= 0 && y < 1
              ? lon.toFixed(6) +
                '°, ' +
                lat.toFixed(6) +
                '° · 픽셀 [' +
                Math.floor(x * width) +
                ', ' +
                Math.floor(y * height) +
                ']'
              : hint;
          if (cursor.current) cursor.current.textContent = label;
          point(label === hint ? undefined : label);
        }}
        onFocus={() => point()}
        onPointerEnter={() => point()}
        onPointerLeave={() => {
          point();
          if (cursor.current) cursor.current.textContent = hint;
        }}
      >
        <g transform={transform(view, width, height)}>
          {stack.map((layer) => (
            <g
              key={layer.key}
              opacity={layer.opacity / 100}
              color={layer.color || undefined}
              pointerEvents={layer.opacity ? 'auto' : 'none'}
            >
              {layer.href ? (
                <foreignObject width={width} height={height} pointerEvents="none">
                  <img
                    width={width}
                    height={height}
                    alt={layer.label}
                    src={layer.href}
                    hidden={errors.includes(layer.label)}
                    onLoad={(e) => {
                      const img = e.currentTarget;
                      if (img.naturalWidth !== width || img.naturalHeight !== height) {
                        setErrors((prev) =>
                          prev.includes(layer.label) ? prev : [...prev, layer.label],
                        );
                      } else img.style.visibility = 'visible';
                    }}
                    style={{visibility: 'hidden'}}
                    onError={() =>
                      setErrors((prev) =>
                        prev.includes(layer.label) ? prev : [...prev, layer.label],
                      )
                    }
                  />
                </foreignObject>
              ) : (
                layer.features.map((f) => (
                  <Shape
                    key={f.id}
                    {...{
                      feature: f,
                      width,
                      height,
                      start,
                      end: time,
                      selected: f.id === selected?.id,
                    }}
                    choose={() => choose(f.id)}
                    radius={width / 130 / view.zoom}
                  />
                ))
              )}
            </g>
          ))}
        </g>
      </svg>
      {errors.length > 0 && (
        <p role="status" data-panel-error="">
          불러오지 못한 레이어 · {errors.join(', ')}
        </p>
      )}
      <div className="science-readout">
        EPSG:4326 · <output ref={cursor}>{hint}</output>
      </div>
      <Details item={selected} />
      {position && (
        <output className="science-readout">
          선택 위치 · {position[0]}°, {position[1]}°
        </output>
      )}
      {selected?.type === 'Track' && !position && (
        <small>선택 항적에 해당 시각 위치가 없습니다.</small>
      )}
      <details open={Boolean(config.legend)}>
        <summary>레이어 · 마지막 행이 맨 앞</summary>
        {stack.map((l, i) => (
          <div className="row science-layer" key={l.key}>
            <span>
              {l.color && <i aria-hidden="true" style={{backgroundColor: l.color}} />}
              {l.label}
            </span>
            <input
              type="range"
              min={0}
              max={100}
              aria-label={l.label + ' 불투명도'}
              value={l.opacity}
              onChange={(e) =>
                setStack(stack.map((x) => (x === l ? {...x, opacity: +e.target.value} : x)))
              }
            />
            <output>{l.opacity}%</output>
            <button
              aria-label={l.label + ' 뒤로'}
              disabled={!i}
              onClick={() => reorder(i, -1)}
            >
              <ArrowUp />
            </button>
            <button
              aria-label={l.label + ' 앞으로'}
              disabled={i === stack.length - 1}
              onClick={() => reorder(i, 1)}
            >
              <ArrowDown />
            </button>
          </div>
        ))}
      </details>
    </>
  );
}

export default function RasterMap(props: ModuleProps) {
  const revision = JSON.stringify([
    props.config,
    Object.values(props.inputs).map((v) => (v.type === 'artifact' ? v.artifact.id : null)),
  ]);
  return (
    <Document file={props.inputs.file} parse={readMap}>
      {(scene) => <MapPanel key={revision} {...{scene, props}} />}
    </Document>
  );
}
