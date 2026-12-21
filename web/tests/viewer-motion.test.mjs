import assert from 'node:assert/strict';
import {test} from 'node:test';
import {initial, interactionKey, updateInteraction, zoomView} from '../src/module-api.ts';

const left = interactionKey({id: 'a', sync_group: 'pair'});
const right = interactionKey({id: 'b', sync_group: 'pair'});
const other = interactionKey({id: 'c'});
const pan = zoomView(initial.viewport, 4, 0.2, 0.3);
const direct = (value) => ({type: 'viewport', value});
const fit = {...direct(initial.viewport), fit: true};
const send = (state, key, event) => updateInteraction(state, {key, event});

test('only explicit fit shares a transition intent with the matching viewport group', () => {
  const state = send(send(new Map(), left, direct(pan)), other, direct(pan));
  const manual = send(state, left, direct(zoomView(pan, 0.25)));
  assert.equal(manual.get(right).viewport.zoom, 1);
  assert.equal(manual.get(right).fit, false);
  const reset = send(state, right, fit);
  assert.equal(reset.get(left).fit, true);
  assert.equal(reset.get(left).viewport.zoom, 1);
  assert.equal(reset.get(other), state.get(other));
  assert.equal(send(reset, left, fit), reset);
  assert.equal(send(state, left, {...fit, value: pan}), state);
});

test('direct interaction interrupts fit immediately even at the target zoom', () => {
  const reset = send(send(new Map(), left, direct(pan)), right, fit);
  const marked = send(reset, left, {type: 'selection', value: 'peak'});
  assert.equal(marked.get(right).fit, true);
  const interrupted = send(marked, right, direct(initial.viewport));
  assert.equal(interrupted.get(left).fit, false);
  assert.equal(interrupted.get(right).selection, 'peak');
  const moved = send(marked, left, direct(pan));
  assert.equal(moved.get(right).fit, false);
  assert.deepEqual(moved.get(right).viewport, pan);
  assert.equal(send(moved, right, direct(pan)), moved);
});
