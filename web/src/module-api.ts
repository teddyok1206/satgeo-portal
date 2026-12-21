import type {Motion} from './motion/tokens.ts';
import type {ComponentType} from 'react';
import type {Artifact, Experiment, Metric, Run} from './model.ts';

interface Origin {
  origin?: string;
  origins?: Record<string, string>;
}
export interface Panel extends Origin {
  id: string;
  module: string;
  digest?: string;
  version?: string;
  inputs: Record<string, string>;
  config: Record<string, unknown>;
  sync_group?: string;
  error?: string;
}
export interface ViewTab extends Origin {
  id: string;
  title: string;
  layout: 'vertical' | 'two-column';
  panels: Panel[];
}
export interface ResolvedView {
  default_tab?: string;
  default_origin?: string;
  schema_version: 1;
  tabs: ViewTab[];
  sources: {scope: string; path: string; sha256: string}[];
  issues: string[];
  versions: Record<string, string>;
}
export interface Manifest {
  digest?: string;
  id: string;
  version: string;
  name: string;
  description: string;
  inputs: Record<string, string[]>;
  optional_inputs: Record<string, string[]>;
  config_schema: Record<string, unknown>;
  defaults: Record<string, unknown>;
  entry: string;
  interactions: string[];
  dependencies: string[];
  error_handling: string;
}
export interface Registration {
  manifest: Manifest;
  load: () => Promise<{default: ComponentType<ModuleProps>}>;
}
export interface Viewport {
  zoom: number;
  x: number;
  y: number;
}
export type Interaction =
  | {type: 'time'; value: number}
  | {type: 'viewport'; value: Viewport; fit?: true}
  | {type: 'hover' | 'selection'; value: string | null};
export interface InteractionState {
  /** Optional intent shared by a sync group only for explicit fit commands. */
  fit?: boolean;
  time?: number;
  viewport: Viewport;
  hover: string | null;
  selection: string | null;
}
export type ModuleInput =
  | {type: 'metrics'; metrics: Record<string, Metric>; source: string}
  | {type: 'artifact'; artifact: Artifact; source: string};
export interface ModuleProps {
  /** A storage namespace tied to input revisions, never a filesystem path. */
  memory?: {scope: string; revision: string};
  /** Read-only UI policy. Never interpolate observed values or incoming pixels. */
  motion?: Readonly<Motion>;
  inputs: Record<string, ModuleInput>;
  config: Record<string, unknown>;
  state: InteractionState;
  emit: (event: Interaction) => void;
  expanded: boolean;
}
export const initial: InteractionState = {
  viewport: {zoom: 1, x: 0, y: 0},
  hover: null,
  selection: null,
};
/** Keep positions in fractions of each fitted image, independent of source resolution. */
export function clampView(value: Viewport): Viewport {
  if (![value.zoom, value.x, value.y].every(Number.isFinite)) return initial.viewport;
  const zoom = Math.max(1, Math.min(16, value.zoom));
  const limit = (zoom - 1) / 2;
  const clamp = (d: number) => Math.min(limit, Math.max(-limit, d));
  return {zoom, x: clamp(value.x), y: clamp(value.y)};
}
export function zoomView(view: Viewport, factor: number, x = 0, y = 0) {
  const zoom = clampView({...view, zoom: view.zoom * factor}).zoom;
  const ratio = zoom / view.zoom;
  return clampView({zoom, x: x + (view.x - x) * ratio, y: y + (view.y - y) * ratio});
}
export const interactionKey = (panel: Panel) =>
  panel.sync_group ? 'group:' + panel.sync_group : 'panel:' + panel.id;
export type Events = Map<string, InteractionState>;
/** One state per group. Incoming changes never emit another event. */
export function updateInteraction(
  groups: Events,
  {key, event}: {key: string; event: Interaction},
): Events {
  const previous = groups.get(key) || initial;
  if (event.type === 'time' && !Number.isFinite(event.value)) return groups;
  if (event.type !== 'viewport') {
    if (previous[event.type] === event.value) return groups;
    return new Map(groups).set(key, {...previous, [event.type]: event.value});
  }
  const viewport = clampView(event.value);
  const fit = event.fit === true && event.value.zoom === 1;
  if (
    Boolean(previous.fit) === fit &&
    previous.viewport.zoom === viewport.zoom &&
    previous.viewport.x === viewport.x &&
    previous.viewport.y === viewport.y
  )
    return groups;
  return new Map(groups).set(key, {...previous, viewport, fit});
}
export function resolveInputs(
  panel: Panel,
  manifest: Manifest,
  exp: Experiment,
  run?: Run,
): Record<string, ModuleInput> {
  const inputs: Record<string, ModuleInput> = Object.create(null);
  const allowed = {...manifest.optional_inputs, ...manifest.inputs};
  for (const key of Object.keys(manifest.inputs)) {
    if (!Object.hasOwn(panel.inputs, key)) throw new Error('Missing input');
  }
  for (const [key, id] of Object.entries(panel.inputs)) {
    if (!Object.hasOwn(allowed, key)) throw new Error('Unknown input');
    if (id === '$metrics') {
      if (!allowed[key].includes('metrics')) throw new Error('Invalid metric input');
      const owner = run && Object.keys(run.metrics).length ? run : undefined;
      inputs[key] = {
        type: 'metrics',
        metrics: owner?.metrics || exp.metrics,
        source: owner
          ? '실행 ' + owner.run_id
          : run
            ? '실험 공통 지표 · 실행 판정 제외'
            : '실험 공통 지표',
      };
    } else {
      const local = run?.artifacts.find((item) => item.id === id);
      const artifact = local || exp.artifacts.find((item) => item.id === id);
      if (!artifact || !allowed[key].includes(artifact.preview))
        throw new Error('Unsupported or inaccessible artifact');
      inputs[key] = {
        type: 'artifact',
        artifact,
        source: local && run ? '실행 ' + run.run_id : '실험 공통',
      };
    }
  }
  return inputs;
}
export function measurements({inputs, config}: ModuleProps) {
  const input = inputs.metrics;
  if (input.type !== 'metrics') throw new Error('Expected metrics');
  const keys = Array.isArray(config.keys) ? config.keys : [];
  const entries = Object.entries(input.metrics).filter(
    ([key, metric]) => (!keys.length || keys.includes(key)) && Number.isFinite(metric.value),
  );
  return {entries, source: input.source};
}
