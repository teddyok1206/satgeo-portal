import {useEffect, useState} from 'react';
import {type Artifact, type Catalog, type FileRef} from './model.ts';

interface Page {
  total: number;
  items: {key: string; file: Artifact; run?: string}[];
  indexed_at: string;
}

/** Query a bounded slice of artifact metadata without loading every experiment. */
export function useFilePage(
  catalog: Catalog,
  q: string,
  project: string,
  kind: string,
  page: number,
  limit: number,
  optional = false,
) {
  const [value, setValue] = useState<{
    url: string;
    total: number;
    refs: FileRef[];
    error?: boolean;
  }>();
  const url =
    '/api/experiments?' +
    new URLSearchParams({
      files: 'true',
      q: q.slice(0, 256),
      project,
      kind,
      offset: String(page * limit),
      limit: String(limit),
    });
  useEffect(() => {
    if (!catalog.compact || (optional && !q.trim())) return;
    const abort = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const response = await fetch(url, {signal: abort.signal});
        if (!response.ok) throw Error();
        const payload: Page = await response.json();
        if (payload.indexed_at !== catalog.indexed_at) throw Error();
        const experiments = new Map(catalog.experiments.map((e) => [e.key, e]));
        const refs = payload.items.flatMap(({key, run, file}) => {
          const exp = experiments.get(key);
          return exp ? [{exp, run: run || undefined, file}] : [];
        });
        if (!abort.signal.aborted) setValue({url, total: payload.total, refs});
      } catch {
        if (!abort.signal.aborted) setValue({url, total: 0, refs: [], error: true});
      }
    }, 160);
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [url, catalog, optional, q]);
  return value?.url === url ? value : undefined;
}
