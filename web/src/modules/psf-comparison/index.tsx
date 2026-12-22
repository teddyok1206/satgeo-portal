import {useEffect, useRef, useState} from 'react';
import type {ModuleProps} from '../../module-api.ts';
import {Document} from '../../science/shared.tsx';
import {intensity, readPsf} from '../../science/data.ts';

type Data = ReturnType<typeof readPsf>;
function Plane({
  plane,
  width,
  height,
  min,
  max,
  probe,
  pick,
}: {
  plane: Data['planes'][number];
  width: number;
  height: number;
  min: number;
  max: number;
  probe: number;
  pick: (i: number) => void;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = ref.current?.getContext('2d');
    if (!ctx) return;
    const pixels = ctx.createImageData(width, height);
    plane.values.forEach((v, i) => {
      const g = intensity(v, min, max);
      if (g !== null) pixels.data.set([g, g, g, 255], i * 4);
    });
    ctx.putImageData(pixels, 0, 0);
  }, [plane, width, height, min, max]);
  function save() {
    ref.current?.toBlob((blob) => {
      if (!blob) return;
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = 'plane.png';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 5000);
    });
  }
  return (
    <div>
      <div className="row wrap">
        <b className="stretch">{plane.label}</b>
        <output className="number">{plane.values[probe] ?? '결측'}</output>
        <button onClick={save} aria-label={plane.label + ' PNG 저장'}>
          PNG
        </button>
      </div>
      <div className="science-plane">
        <canvas
          ref={ref}
          width={width}
          height={height}
          aria-label={plane.label}
          onPointerMove={(e) => {
            const b = e.currentTarget.getBoundingClientRect();
            const x = Math.floor(((e.clientX - b.left) / b.width) * width),
              y = Math.floor(((e.clientY - b.top) / b.height) * height);
            if (x >= 0 && x < width && y >= 0 && y < height) pick(x + width * y);
          }}
        />
        <span
          aria-hidden="true"
          style={{
            left: (((probe % width) + 0.5) / width) * 100 + '%',
            top: ((Math.floor(probe / width) + 0.5) / height) * 100 + '%',
          }}
        />
      </div>
    </div>
  );
}
function Comparison({data, props}: {data: Data; props: ModuleProps}) {
  const {planes, width, height, range, unit} = data;
  const [min, max] = [
    Number(props.config.min ?? range[0]),
    Number(props.config.max ?? range[1]),
  ];
  const [probe, setProbe] = useState(Math.floor(width / 2) + Math.floor(height / 2) * width);
  if (!(max > min && Number.isFinite(max - min)))
    return <p data-panel-error="">공통 범위를 확인하세요.</p>;
  return (
    <>
      <div className="row wrap module-controls">
        <span>
          선형 {min} – {max} {unit}
        </span>
        <span>
          픽셀 [{probe % width}, {Math.floor(probe / width)}]
        </span>
      </div>
      <input
        type="range"
        aria-label="공통 격자 픽셀"
        min={0}
        max={width * height - 1}
        value={probe}
        onChange={(e) => setProbe(+e.target.value)}
      />
      <small>연보라 배경은 결측입니다. PNG에는 투명 픽셀로 저장합니다.</small>
      <div className="science-planes">
        {planes.map((p) => (
          <Plane key={p.id} {...{plane: p, width, height, min, max, probe, pick: setProbe}} />
        ))}
      </div>
    </>
  );
}

export default function PsfComparison(props: ModuleProps) {
  return (
    <Document file={props.inputs.file} parse={readPsf}>
      {(data) => <Comparison {...{data, props}} />}
    </Document>
  );
}
