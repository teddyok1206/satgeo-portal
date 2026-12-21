import {useLayoutEffect, useRef} from 'react';

/** Coalesce camera, splitter and time updates without losing a final navigation gesture. */
export function useSave(key: string, value: unknown, save: () => void) {
  const pending = useRef<(() => void) | undefined>(undefined);
  useLayoutEffect(() => {
    const flush = () => {
      pending.current?.();
      pending.current = undefined;
    };
    window.addEventListener('pagehide', flush);
    return () => {
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, [key]);
  useLayoutEffect(() => {
    pending.current = save;
    const timer = window.setTimeout(() => {
      pending.current?.();
      pending.current = undefined;
    }, 250);
    return () => window.clearTimeout(timer);
  }, [key, value]);
}
