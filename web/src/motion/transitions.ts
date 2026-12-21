import {easing, type Motion} from './tokens.ts';
import type {Preset} from './presets.ts';

export function easeOut(progress: number) {
  return 1 - (1 - Math.min(1, Math.max(0, progress))) ** 3;
}

/** Only animations created here are cancelled when policy or visibility changes. */
const active = new Map<Element, Animation>();
export function cancelTransitions() {
  for (const animation of active.values()) animation.cancel();
  active.clear();
}
export function play(element: Element, preset: Preset, motion: Motion) {
  active.get(element)?.cancel();
  const duration = motion.duration(preset.token);
  if (!duration || !element.animate || !element.isConnected) return;
  const animation = element.animate(preset.frames, {duration, easing: easing.out});
  active.set(element, animation);
  const release = () => {
    if (active.get(element) === animation) active.delete(element);
  };
  animation.finished.then(release, release);
  return animation;
}

export function reordered<T>(items: T[], from: number, to: number) {
  if (from === to || Math.min(from, to) < 0 || Math.max(from, to) >= items.length)
    return items;
  const next = items.slice();
  next.splice(to, 0, ...next.splice(from, 1));
  return next;
}
