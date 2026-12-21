import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import {Check, Monitor, CircleOff, Minus, AlignLeft, AlignJustify} from 'lucide-react';
import {
  easing,
  modes,
  preference,
  resolveMotion,
  times,
  travel,
  type MotionMode,
  type TimeToken,
} from './tokens.ts';
import {cancelTransitions} from './transitions.ts';

const storageKey = 'satgeo.motion.v1';
function readMode() {
  try {
    return preference(localStorage.getItem(storageKey));
  } catch {
    return 'subtle';
  }
}

const defaultMotion = {
  ...resolveMotion('off', false, true),
  mode: 'subtle' as MotionMode,
  setMode: (_mode: MotionMode) => {},
};
const Context = createContext(defaultMotion);
export const useMotion = () => useContext(Context);

export function MotionProvider({children}: {children: ReactNode}) {
  const [mode, setPreference] = useState<MotionMode>(readMode);
  const [media] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)'));
  const [reduce, setReduce] = useState(media.matches);
  const [visible, setVisible] = useState(!document.hidden);
  useEffect(() => {
    const system = () => setReduce(media.matches);
    const visibility = () => setVisible(!document.hidden);
    const storage = (event: StorageEvent) => {
      if (event.key === storageKey || event.key === null) setPreference(readMode());
    };
    media.addEventListener('change', system);
    document.addEventListener('visibilitychange', visibility);
    window.addEventListener('storage', storage);
    system();
    visibility();
    return () => {
      media.removeEventListener('change', system);
      document.removeEventListener('visibilitychange', visibility);
      window.removeEventListener('storage', storage);
    };
  }, [media]);
  const value = useMemo(
    () => ({
      ...resolveMotion(mode, reduce, visible),
      mode,
      setMode: (next: MotionMode) => {
        setPreference(next);
        try {
          localStorage.setItem(storageKey, next);
        } catch {
          /* Retain this tab's settings in memory. */
        }
      },
    }),
    [mode, reduce, visible],
  );
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.dataset.motion = value.level;
    root.dataset.hidden = String(!value.visible);
    const set = (key: string, v: string) => root.style.setProperty('--' + key, v);
    for (const token of Object.keys(times) as TimeToken[])
      set('motion-' + token, value.duration(token) + 'ms');
    for (const [key, px] of Object.entries(travel))
      set('travel-' + key, value.distance(px) + 'px');
    set('motion-feedback', value.feedback + 'ms');
    set('ease-out', easing.out);
    set('ease-in-out', easing.inOut);
    return cancelTransitions;
  }, [value]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

const options = {
  full: ['Full', AlignJustify, '패널과 화면이 조금 더 멀리 이동합니다.'],
  subtle: ['Subtle', AlignLeft, '짧은 이동으로 선택과 화면 전환을 표시합니다.'],
  reduced: ['Reduced', Minus, '위치는 고정하고 색상만 짧게 전환합니다.'],
  off: ['Off', CircleOff, '모든 상태 변화를 즉시 표시합니다.'],
  system: ['Follow System', Monitor, '시스템의 동작 줄이기 설정을 따릅니다.'],
} as const;

export function MotionSettings() {
  const {mode, level, setMode} = useMotion();
  return (
    <section className="motion-settings" aria-labelledby="motion-title">
      <div className="section-heading">
        <h2 id="motion-title">화면 동작</h2>
      </div>
      <div className="motion-options" role="radiogroup" aria-labelledby="motion-title">
        {modes.map((id) => {
          const [label, Icon] = options[id];
          return (
            <label key={id}>
              <input
                type="radio"
                name="motion"
                value={id}
                checked={id === mode}
                onChange={() => setMode(id)}
              />
              <Icon aria-hidden="true" />
              {label}
              {id === mode && <Check aria-hidden="true" className="choice-check" />}
            </label>
          );
        })}
      </div>
      <p aria-live="polite">
        {options[mode][2]} {mode === 'system' && '현재 ' + options[level][0] + ' 모드입니다.'}{' '}
        영상 프레임과 관측값은 항상 즉시 바뀝니다.
      </p>
    </section>
  );
}
