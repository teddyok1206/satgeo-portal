import {recall, record, remember} from './preferences.ts';

export interface StudyView {
  id: string;
  type: string;
  label: string;
  src: string;
  layer: string;
  artifact?: string;
  owner_key?: string;
  /** Optional explicit category from a reviewed collection. Never inferred from a study number. */
  category?: string;
}
/** Show a cross-experiment reference only for its declared owner and exact common file. */
export function referencedOwner(collection: Collection, entry: Entry, view: StudyView) {
  if (!view.owner_key || !view.artifact || view.owner_key === entry.key) return;
  return collection.entries.find(
    (owner) =>
      owner.key === view.owner_key &&
      owner.views.some(
        (item) => !item.owner_key && item.artifact === view.artifact && item.src === view.src,
      ),
  )?.key;
}

export interface Entry {
  id: string;
  key?: string;
  title: string;
  description?: string;
  date?: string;
  views: StudyView[];
}
export interface Collection {
  id: string;
  version: string;
  title: string;
  entries: Entry[];
}

const categories: Record<string, string> = {
  map: '지도 및 항적',
  'raster-map': '지도 및 항적',
  image: '이미지',
  'image-comparison': '영상 비교',
  'video-player': '동영상',
  'network-graph': '네트워크',
  'spatial-graph': '공간 그래프',
  'psf-network': 'PSF 네트워크',
  'psf-comparison': 'PSF 분석',
  'psf-compare': 'PSF 분석',
  'phase-patches': '위상 비교',
  report: '보고서',
  text: '텍스트',
  csv: '데이터 표',
  'scientific-plot': '그래프',
  'metrics-table': '지표',
  html: '대화형 분석',
};
export function category(view: StudyView) {
  if (view.category?.trim()) return view.category;
  if (/\.mp4(?:$|[?#])/i.test(view.src)) return '동영상';
  return Object.hasOwn(categories, view.type) ? categories[view.type] : view.type;
}
export function tabRevision(c: Collection, e: Entry, v: StudyView, stamp: string) {
  return JSON.stringify([stamp, c.id, c.version, e.id, v.id, v.artifact, v.src]);
}
export function entryHistory(scope: string, key: string, entry: Entry) {
  const valid = new Set(entry.views.map((v) => v.id));
  const old = recall(scope, 'analysis', key);
  const ids = (item: unknown) =>
    Array.isArray(item)
      ? [...new Set(item.filter((x): x is string => typeof x === 'string' && valid.has(x)))]
      : [];
  return record(old)
    ? {star: ids(old.star), recent: ids(old.recent)}
    : {star: [], recent: []};
}

/** Optional private renderer channel for bounded, revision-specific presentation state. */
export function panelSession(
  scope: string,
  revision: string,
  signal: AbortSignal,
  root: ShadowRoot,
) {
  let last: unknown;
  let dirty = false;
  let timer: number | undefined;
  const state = recall(scope, 'instruments', revision);
  function flush() {
    window.clearTimeout(timer);
    if (!dirty) return;
    remember(scope, 'instruments', revision, last);
    dirty = false;
  }
  function save(next: unknown) {
    if (signal.aborted) return;
    last = next;
    dirty = true;
    window.clearTimeout(timer);
    timer = window.setTimeout(flush, 250);
  }
  window.addEventListener('pagehide', flush, {signal});
  signal.addEventListener('abort', flush, {once: true});
  // A video element may be reused for several sources within a single view.
  let queued: {key: string; time: number} | undefined;
  function storeMovie() {
    if (!queued) return;
    remember(scope, 'movies', queued.key, queued.time);
    queued = undefined;
  }
  window.addEventListener('pagehide', storeMovie, {signal});
  signal.addEventListener('abort', storeMovie, {once: true});
  function video(e: Event) {
    const media = e.target;
    if (
      !(media instanceof HTMLVideoElement) ||
      !media.currentSrc ||
      !Number.isFinite(media.duration) ||
      media.readyState < 1
    )
      return;
    const source = new URL(media.currentSrc);
    if (
      source.origin !== location.origin ||
      source.search ||
      !source.pathname.startsWith('/api/collections/')
    )
      return;
    const key = JSON.stringify([
      revision,
      source.pathname,
      media.duration,
      media.videoWidth,
      media.videoHeight,
    ]);
    if (e.type === 'loadedmetadata') {
      storeMovie();
      const t = recall(scope, 'movies', key);
      if (typeof t === 'number' && t > 0 && t <= media.duration) media.currentTime = t;
    } else if (!media.seeking && Number.isFinite(media.currentTime)) {
      if (queued?.key !== key) storeMovie();
      queued = {key, time: media.currentTime};
      if (media.paused || e.type === 'seeked') storeMovie();
    }
  }
  for (const name of ['loadedmetadata', 'timeupdate', 'pause', 'seeked'])
    root.addEventListener(name, video, {signal, capture: true});
  return {state, save};
}
