/** Observation instants are UTC milliseconds. A trail start is an independent bound. */
export function observation(ms: number, zone: 'UTC' | 'KST' = 'UTC') {
  if (!validTime(ms)) return '시각 범위 초과';
  const local = ms + 9 * 3600000;
  if (zone === 'KST' && validTime(local))
    return new Date(local).toISOString().replace('Z', '+09:00');
  return new Date(ms).toISOString();
}
export function validTime(value: unknown): value is number {
  return (
    typeof value === 'number' &&
    Number.isSafeInteger(value) &&
    Math.abs(value) <= 8640000000000000
  );
}

/** A linked cursor can fall between samples. Never infer an observation there. */
export function trail(times: number[], startIndex: number, time: number) {
  const start = times[startIndex];
  const previous = times.reduce((i, t, j) => (t < time && t >= start ? j : i), -1);
  const next = times.findIndex((t) => t > time && t >= start);
  const exact = time >= start ? times.indexOf(time) : -1;
  return {
    start,
    previous,
    next,
    exact,
    slider: exact < 0 ? Math.max(previous, startIndex) : exact,
  };
}
