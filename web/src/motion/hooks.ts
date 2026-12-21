import {useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject} from 'react';
import {recall, remember as saveOffset} from '../preferences.ts';
import {type Experiment} from '../model.ts';
import {useMotion} from './provider.tsx';
import {entrance} from './presets.ts';
import {play} from './transitions.ts';
import {times} from './tokens.ts';

/** Measure the actual label, including mixed scripts and browser zoom. */
export function useIndicator(current: string) {
  const ref = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const nav = ref.current;
    const item = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!nav || !item) return;
    const position = () => {
      nav.style.setProperty('--indicator-x', item.offsetLeft + 'px');
      nav.style.setProperty('--indicator-y', item.offsetTop + 'px');
      nav.style.setProperty('--indicator-width', item.offsetWidth + 'px');
      nav.style.setProperty('--indicator-height', item.offsetHeight + 'px');
    };
    position();
    const observer = new ResizeObserver(position);
    for (const link of nav.querySelectorAll('a')) observer.observe(link);
    return () => observer.disconnect();
  }, [current]);
  return ref;
}

/** Visit history is bounded, per workspace, and never stores result bodies. */
export function useWorkspaceScroll(
  ref: RefObject<HTMLElement | null>,
  key: string,
  loading: boolean,
  scope = '',
  focus = false,
) {
  const offsets = useRef(new Map<string, number>());
  useEffect(() => {
    const previous = history.scrollRestoration;
    history.scrollRestoration = 'manual';
    return () => {
      history.scrollRestoration = previous;
    };
  }, []);
  useLayoutEffect(() => {
    const main = ref.current;
    if (!main || loading) return;
    const memory = offsets.current;
    const storageKey = key + (focus ? '#focus' : '');
    const prior = recall(scope, 'scroll', storageKey);
    const top =
      memory.get(storageKey) ??
      (typeof prior === 'number' && prior > 0
        ? prior
        : focus
          ? (memory.get(key) ?? main.scrollTop)
          : 0);
    const store = () => {
      const y = memory.get(storageKey);
      if (y !== undefined) saveOffset(scope, 'scroll', storageKey, y);
    };
    window.addEventListener('pagehide', store);
    memory.set(storageKey, top);
    const remember = () => {
      if (!main.isConnected) return;
      memory.delete(storageKey);
      memory.set(storageKey, main.scrollTop);
      if (memory.size > 80) memory.delete(memory.keys().next().value!);
    };
    main.scrollTop = top;
    // Image dimensions may arrive after the text. Never override a new gesture.
    let resize: ResizeObserver | undefined;
    const stop = () => {
      resize?.disconnect();
    };
    if (top > main.scrollTop + 1 && main.firstElementChild) {
      resize = new ResizeObserver(() => {
        main.scrollTop = top;
        if (main.scrollTop + 1 >= top) stop();
      });
      resize.observe(main.firstElementChild);
    }
    main.addEventListener('scroll', remember);
    for (const event of ['wheel', 'touchstart', 'pointerdown', 'keydown'])
      main.addEventListener(event, stop);
    return () => {
      stop();
      window.removeEventListener('pagehide', store);
      store();
      main.removeEventListener('scroll', remember);
      for (const event of ['wheel', 'touchstart', 'pointerdown', 'keydown'])
        main.removeEventListener(event, stop);
    };
  }, [ref, key, loading, scope, focus]);
}

/** Track additions between complete snapshots, not changes to filters or paging. */
export function useArrivals(experiments: Experiment[]) {
  const {visible} = useMotion();
  const ids = useMemo(() => new Set(experiments.map((exp) => exp.key)), [experiments]);
  const old = useRef(ids);
  const [added, setAdded] = useState<Set<string>>();
  useLayoutEffect(() => {
    const previous = old.current;
    old.current = ids;
    if (!visible) {
      setAdded(undefined);
      return;
    }
    if (previous === ids) return;
    const next = new Set<string>();
    for (const key of ids) if (!previous.has(key)) next.add(key);
    if (next.size) setAdded(next);
  }, [ids, visible]);
  useEffect(() => {
    if (!added) return;
    const clear = window.setTimeout(() => setAdded(undefined), times.highlight);
    return () => window.clearTimeout(clear);
  }, [added]);
  return added;
}

export function useListEntrance(key: string) {
  const motion = useMotion();
  const ref = useRef<HTMLDivElement>(null);
  const last = useRef(key);
  useLayoutEffect(() => {
    if (last.current !== key && ref.current)
      play(ref.current, entrance(motion, true), motion);
    last.current = key;
  }, [key, motion]);
  return ref;
}
