import {useEffect, useState} from 'react';
import {paneContext, paneDefaults, parsePanes, sizeLimit, type Side} from './panes.ts';
import {readPreference, savePreference} from './preferences.ts';
import {useSave} from './use-save.ts';
import type {Route} from './model.ts';

export function usePanes(view: Route, scope: string, nativeDefault: boolean) {
  const [prefs, setPrefs] = useState(() => parsePanes(readPreference(scope, 'panels')));
  const [overlay, setOverlay] = useState<Side>();
  const [width, setWidth] = useState(innerWidth);
  const context = paneContext(view, nativeDefault);
  const desktop = paneDefaults(context, view, width, prefs);
  const leftOverlay = width <= 800,
    rightOverlay = width <= 1130;
  const left = leftOverlay ? overlay === 'left' : desktop.left;
  const right = rightOverlay ? overlay === 'right' : desktop.right;
  useSave(scope, prefs, () => savePreference(scope, 'panels', prefs));
  useEffect(() => {
    const resize = () => {
      setWidth(innerWidth);
      setOverlay(undefined);
    };
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);
  useEffect(() => setOverlay(undefined), [view.page, view.id, context]);
  function toggle(side: Side) {
    if (side === 'left' ? leftOverlay : rightOverlay) {
      setOverlay((old) => (old === side ? undefined : side));
      return;
    }
    setPrefs((old) => {
      const current = paneDefaults(context, view, width, old);
      return {
        ...old,
        opened: {...old.opened, [context]: {...old.opened[context], [side]: !current[side]}},
      };
    });
  }
  function resize(side: Side, n?: number) {
    setPrefs((old) => ({
      ...old,
      width: {...old.width, [side]: n === undefined ? undefined : sizeLimit(n)},
    }));
  }
  return {
    ...desktop,
    left,
    right,
    context,
    overlay,
    closeOverlay: () => setOverlay(undefined),
    toggle,
    resize,
    reset: () => {
      setOverlay(undefined);
      setPrefs(parsePanes(null));
    },
  };
}
