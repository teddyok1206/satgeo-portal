import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {preference, times, resolveMotion, modes} from '../src/motion/tokens.ts';
import {easeOut, reordered, play, cancelTransitions} from '../src/motion/transitions.ts';
import {entrance, resizeTab, shiftTab} from '../src/motion/presets.ts';

test('motion choices, system preferences and hidden documents have explicit behavior', () => {
  for (const invalid of [undefined, null, 'large', {mode: 'full'}, '__proto__'])
    assert.equal(preference(invalid), 'subtle');
  for (const mode of modes) {
    assert.equal(preference(mode), mode);
    for (const reduce of [true, false]) {
      const hidden = resolveMotion(mode, reduce, false);
      assert.equal(hidden.feedback, 0);
      for (const token of Object.keys(times)) assert.equal(hidden.duration(token), 0);
      assert.equal(hidden.distance(12), 0);
      const on = resolveMotion(mode, reduce, true);
      assert.equal(on.level, mode === 'system' ? (reduce ? 'reduced' : 'subtle') : mode);
      assert.equal(on.feedback, on.level === 'reduced' ? 80 : mode === 'off' ? 0 : 120);
      assert.equal(on.duration('instant'), 0);
      assert.equal(on.duration('fit'), on.spatial ? 200 : 0);
      assert.equal(on.distance(6), on.spatial ? (mode === 'full' ? 9 : 6) : 0);
    }
  }
});
test('common presets and easing stay bounded and non-elastic', () => {
  const motion = resolveMotion('subtle', false, true);
  assert.deepEqual(
    ['instant', 'micro', 'fast', 'normal', 'medium', 'slow', 'extended'].map(motion.duration),
    [0, 80, 120, 180, 240, 320, 450],
  );
  assert.equal(entrance(motion).frames[0].translate, '0 6px');
  const frames = resizeTab(118, true).frames;
  assert.equal(frames[0].width, '0px');
  assert.deepEqual(frames.reverse(), resizeTab(118, false).frames);
  assert.equal(shiftTab(-32).frames[0].translate, '-32px 0');
  assert.equal(easeOut(-1), 0);
  assert.equal(easeOut(2), 1);
  for (let i = 0; i < 100; i++) assert.ok(easeOut(i / 100) <= easeOut((i + 1) / 100));
});
test('interruptible animations clean up, including cancellation on preference change', async () => {
  const node = {
    isConnected: true,
    animate(_frames, options) {
      assert.equal(options.duration, 180);
      const {promise, reject} = Promise.withResolvers();
      return {
        finished: promise,
        cancel() {
          reject(new Error('interrupted'));
        },
      };
    },
  };
  const motion = resolveMotion('subtle', false, true);
  const preset = shiftTab(16);
  const start = play(node, preset, motion);
  const stop = play(node, preset, motion);
  await assert.rejects(start.finished);
  cancelTransitions();
  await assert.rejects(stop.finished);
  assert.equal(play(node, preset, resolveMotion('system', true, true)), undefined);
  node.isConnected = false;
  assert.equal(play(node, preset, motion), undefined);
});
test('reordering tabs keeps immutable input, history and boundaries', () => {
  const data = Object.freeze(['one', 'two?run=2', 'three']);
  assert.deepEqual(reordered(data, 0, 2), ['two?run=2', 'three', 'one']);
  assert.equal(reordered(data, 2, 3), data);
  assert.equal(reordered(data, 0, -1), data);
});
test('shared design tokens have no direct loops and motion durations come from the provider', () => {
  for (const file of ['styles', 'motion', 'viewer-motion', 'status-motion', 'graph-motion']) {
    const css = readFileSync(new URL('../src/' + file + '.css', import.meta.url), 'utf8');
    assert.doesNotMatch(css, /(--[\w-]+):\s*var\(\1\)/);
    assert.doesNotMatch(css, /\b[1-9][0-9]*(ms|s)\b/);
    assert.doesNotMatch(css, /transition:\s*all\b/);
  }
});
