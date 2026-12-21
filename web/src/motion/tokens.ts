/** Motion vocabulary shared by React, the Web Animations API and CSS. */
export const times = {
  instant: 0,
  micro: 80,
  fast: 120,
  normal: 180,
  fit: 200,
  medium: 240,
  slow: 320,
  extended: 450,
  highlight: 1000,
  cycle: 960,
  stopping: 1600,
} as const;
export type TimeToken = keyof typeof times;
export const modes = ['full', 'subtle', 'reduced', 'off', 'system'] as const;
export type MotionMode = (typeof modes)[number];
export type MotionLevel = Exclude<MotionMode, 'system'>;
export const easing = {
  // x(t) = t, y(t) = 1 − (1 − t)³. Same curve as the graph camera.
  out: 'cubic-bezier(0.333333,1,0.666667,1)',
  inOut: 'cubic-bezier(0.4,0,0.2,1)',
};
export const travel = {page: 6, panel: 12, list: 3, press: 1} as const;
export function preference(value: unknown): MotionMode {
  return modes.find((mode) => value === mode) ?? 'subtle';
}
export function resolveMotion(mode: MotionMode, reduce: boolean, visible: boolean) {
  const level: MotionLevel = mode === 'system' ? (reduce ? 'reduced' : 'subtle') : mode;
  const spatial = visible && (level === 'full' || level === 'subtle');
  return {
    level,
    spatial,
    visible,
    duration: (token: TimeToken) => (spatial ? times[token] : 0),
    distance: (px: number) => (spatial ? px * (level === 'full' ? 1.5 : 1) : 0),
    feedback:
      !visible || level === 'off' ? 0 : level === 'reduced' ? times.micro : times.fast,
  };
}
export type Motion = ReturnType<typeof resolveMotion>;
