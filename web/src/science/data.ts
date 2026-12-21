/** Validate portable display data before a chart, SVG or canvas uses it. */
type Row = Record<string, unknown>;
type XY = [number, number];
export type Box = [number, number, number, number];
const palette = ['#b6a2fa', '#65d6ba', '#f7c575', '#99cbff', '#fc98ab'];

function requireData(ok: unknown, field: string): asserts ok {
  if (!ok) throw new Error('입력 확인 · ' + field);
}
function object(value: unknown, field: string): Row {
  requireData(value && typeof value === 'object' && !Array.isArray(value), field);
  return value as Row;
}
function header(value: unknown) {
  const row = object(value, 'JSON');
  requireData(row.version === 1, 'version = 1');
  return row;
}
function list(value: unknown, max: number, field: string, min = 1): unknown[] {
  requireData(Array.isArray(value) && value.length >= min && value.length <= max, field);
  return value;
}
function finite(value: unknown, field: string) {
  requireData(typeof value === 'number' && Number.isFinite(value), field);
  return value;
}
function text(value: unknown, field: string) {
  requireData(typeof value === 'string' && value.trim() && value.length <= 180, field);
  return value;
}
function rows(value: unknown, max: number, field: string, min = 1) {
  const seen = new Set<string>();
  return list(value, max, field, min).map((v) => {
    const row = object(v, field);
    const id = text(row.id, field + '.id');
    requireData(!seen.has(id), field + ' · 중복 ID');
    seen.add(id);
    const color =
      row.color === undefined
        ? palette[(seen.size - 1) % palette.length]
        : text(row.color, field + '.color');
    requireData(/^#[a-f0-9]{6}$/i.test(color), field + '.color');
    return {
      row,
      id,
      label: row.label === undefined ? id : text(row.label, field + '.label'),
      color,
    };
  });
}
function stamp(value: unknown) {
  const t = finite(value, 'UTC ms');
  requireData(Number.isSafeInteger(t) && Math.abs(t) <= 8640000000000000, 'UTC ms');
  return t;
}
function dim(value: unknown) {
  const n = finite(value, 'width / height');
  requireData(Number.isInteger(n) && n > 0 && n <= 32768, 'width / height');
  return n;
}
function attributes(value: unknown) {
  if (value === undefined) return [];
  const fields = Object.entries(object(value, 'attributes'));
  requireData(fields.length <= 32, 'attributes');
  return fields.map(([name, v]) => {
    requireData(
      typeof v === 'string' ||
        typeof v === 'boolean' ||
        (typeof v === 'number' && Number.isFinite(v)),
      'attributes',
    );
    return [text(name, 'attributes'), text(String(v), 'attributes')];
  });
}
export function project([w, s, e, n]: Box, [lon, lat]: XY): XY {
  return [(lon - w) / (e - w), (n - lat) / (n - s)];
}
export function unproject([w, s, e, n]: Box, [x, y]: XY): XY {
  return [w + x * (e - w), n - y * (n - s)];
}

export function readMap(value: unknown) {
  const data = header(value);
  requireData(data.crs === 'EPSG:4326', 'EPSG:4326');
  const bbox = list(data.bbox, 4, 'bbox', 4).map((v) => finite(v, 'bbox')) as Box;
  const [w, s, e, n] = bbox;
  requireData(
    w >= -180 && w < e && e <= 180 && s >= -90 && s < n && n <= 90,
    'bbox · west, south, east, north',
  );
  const times = new Set<number>(),
    ids = new Set<string>();
  let total = 0;
  const layers = rows(data.layers, 24, 'layers', 0).map(({id, label, color, row}) => {
    const features = rows(row.features, 1024, 'features').map(({id, label, row}) => {
      requireData(!ids.has(id) && ids.size < 1024, 'features · ID 또는 개수');
      ids.add(id);
      const type = row.type;
      requireData(
        type === 'Point' || type === 'LineString' || type === 'Polygon' || type === 'Track',
        'type',
      );
      const coords = list(
        row.coordinates,
        type === 'Point' ? 1 : 4096,
        'coordinates',
        type === 'Point' ? 1 : type === 'Polygon' ? 3 : 2,
      );
      total += coords.length;
      requireData(total <= 12000, 'coordinates · 전체 점 12000개 이내');
      const coordinates = coords.map((c): XY => {
        const p = list(c, 2, '[lon, lat]', 2);
        const lon = finite(p[0], 'lon'),
          lat = finite(p[1], 'lat');
        requireData(lon >= w && lon <= e && lat >= s && lat <= n, 'bbox 밖의 좌표');
        return [lon, lat];
      });
      const points = coordinates.map((p) => project(bbox, p));
      const stamps =
        type === 'Track'
          ? list(row.times, points.length, 'times', points.length).map(stamp)
          : [];
      stamps.forEach((t, i) => {
        requireData(!i || t > stamps[i - 1], 'times · 시간 오름차순');
        times.add(t);
      });
      return {
        id,
        label,
        type,
        points,
        coordinates,
        stamps,
        attributes: attributes(row.attributes),
      };
    });
    return {id, label, color, features};
  });
  return {
    bbox,
    width: dim(data.width),
    height: dim(data.height),
    layers,
    times: [...times].sort((a, b) => a - b),
  };
}

export function readGraph(value: unknown) {
  const data = header(value);
  const nodes = rows(data.nodes, 600, 'nodes').map(({id, label, color, row}) => {
    const x = finite(row.x, 'x'),
      y = finite(row.y, 'y');
    requireData(x >= 0 && x <= 1 && y >= 0 && y <= 1, 'x, y · 0–1');
    return {
      id,
      label,
      color,
      x: 36 + x * 568,
      y: 32 + y * 316,
      attributes: attributes(row.attributes),
    };
  });
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const edges = rows(data.edges, 3200, 'edges', 0).map(({id, label, row}) => {
    const a = byId.get(text(row.source, 'source')),
      b = byId.get(text(row.target, 'target'));
    requireData(a && b && a !== b && !byId.has(id), 'edges · 노드 및 ID');
    return {id, label, a, b, attributes: attributes(row.attributes)};
  });
  return {nodes, edges};
}
export function readPlot(value: unknown) {
  const data = header(value);
  const time = data.utc === true;
  requireData(data.utc === undefined || typeof data.utc === 'boolean', 'utc');
  let total = 0;
  const series = rows(data.series, 12, 'series').map(({id, label, color, row}) => {
    const samples = list(row.samples, 5000, 'samples').map((v) => {
      requireData(++total <= 5000, 'samples · 최대 5000개');
      const p = list(v, 3, '[x, y, id]', 2);
      return {
        x: time ? stamp(p[0]) : finite(p[0], 'x'),
        y: p[1] === null ? null : finite(p[1], 'y'),
        id: p.length === 3 ? text(p[2], 'id') : null,
      };
    });
    return {id, label, color, samples};
  });
  return {
    series,
    time,
    xLabel: text(data.xLabel, 'xLabel'),
    yLabel: text(data.yLabel, 'yLabel'),
  };
}
export function extent(values: number[]): XY {
  const min = Math.min(...values),
    max = Math.max(...values);
  requireData(Number.isFinite(max - min), '축 범위');
  return [min, max];
}
/** All series use the same bin boundaries. Only the final bin includes the right edge. */
export function histogram(values: number[], [min, max]: XY, n: number) {
  if (min === max) return [{low: min, high: max, count: values.length}];
  const edge = (i: number) => (i === n ? max : min + (max - min) * (i / n));
  const bins = Array.from({length: n}, (_, i) => ({
    low: edge(i),
    high: edge(i + 1),
    count: 0,
  }));
  requireData(
    bins.every((b) => b.high > b.low),
    '빈 구간 · 구간 수를 줄이세요',
  );
  for (const v of values) {
    const index = bins.findIndex((b) => v < b.high);
    bins[index === -1 ? n - 1 : index].count++;
  }
  return bins;
}
export function readPsf(value: unknown) {
  const data = header(value);
  const width = dim(data.width),
    height = dim(data.height);
  requireData(width * height <= 65536, '격자 크기');
  const planes = rows(data.planes, 4, 'planes').map(({id, label, row}) => ({
    id,
    label,
    values: list(row.values, width * height, 'values', width * height).map((v) =>
      v === null ? null : finite(v, 'values'),
    ),
  }));
  const range = list(data.range, 2, 'range', 2).map((v) => finite(v, 'range'));
  requireData(range[1] > range[0] && Number.isFinite(range[1] - range[0]), 'range');
  return {width, height, planes, unit: text(data.unit, 'unit'), range};
}
export function intensity(v: number | null, min: number, max: number) {
  return v === null
    ? null
    : Math.round(Math.max(0, Math.min(1, (v - min) / (max - min))) * 255);
}
