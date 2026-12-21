import test from 'node:test';
import assert from 'node:assert/strict';
import {
  nextIndex,
  paneContext,
  paneDefaults,
  parsePanes,
  selectedChoices,
} from '../src/panes.ts';
import {route} from '../src/model.ts';

function pair(url, width = 1280, prefs = null, native = false) {
  const view = route('#/' + url);
  const {left, right} = paneDefaults(
    paneContext(view, native),
    view,
    width,
    parsePanes(prefs),
  );
  return [left, right];
}
test('first visits prioritize data and only reveal relevant inspector details', () => {
  for (const page of [
    'overview',
    'experiments/p/e?tab=summary',
    'graph?node=x',
    'services/id',
    'storage?device=x',
    'publications?publication=paper',
  ])
    assert.deepEqual(pair(page), [true, true], page);
  for (const page of [
    'experiments',
    'systems',
    'simulations',
    'services',
    'graph',
    'storage',
    'outputs',
    'settings',
  ])
    assert.deepEqual(pair(page), [true, false], page);
  for (const page of [
    'experiments?entry=one&tab=analysis',
    'experiments/p/e?tab=view%3Azoom',
    'compare',
  ])
    assert.deepEqual(pair(page), [false, false], page);
  assert.deepEqual(pair('experiments/p/e', 1512, null, true), [false, false]);
});
test('explicit choices survive another selection without overriding other workspaces', () => {
  const prefs = {
    width: {left: 405, right: 999},
    opened: {graph: {right: false}, services: {left: false}, analysis: {left: true}},
  };
  assert.deepEqual(pair('graph?node=one', 1440, prefs), [true, false]);
  assert.deepEqual(pair('graph?node=two', 1440, prefs), [true, false]);
  assert.deepEqual(pair('experiments/p/e?tab=analysis', 1440, prefs), [true, false]);
  assert.deepEqual(pair('services/x', 1440, prefs), [false, true]);
  assert.deepEqual(pair('overview', 1440, prefs), [true, true]);
  assert.deepEqual(parsePanes(prefs).width, {left: 405, right: 470});
  assert.deepEqual(
    parsePanes({opened: {detail: {left: 'x'}}, width: {right: Infinity}}),
    parsePanes(null),
  );
});
test('keyboard movement leaves activation to the user', () => {
  assert.equal(nextIndex('ArrowLeft', 0, 3), 2);
  assert.equal(nextIndex('End', 0, 4), 3);
  assert.equal(nextIndex('ArrowRight', 1, 2), 0);
  assert.equal(nextIndex('Enter', 0, 3), undefined);
  assert.equal(nextIndex('ArrowLeft', -1, 3), undefined);
});
test('a stale saved comparison never silently upgrades to the newest run', () => {
  const catalog = {experiments: [{key: 'p/e', runs: [{run_id: 'r02'}]}]};
  for (const value of [[{key: 'p/e'}], [{key: 'p/e', run: 'r01'}], [{key: 'gone'}], null, {}])
    assert.deepEqual(selectedChoices(value, catalog), []);
  const valid = [{key: 'p/e', run: 'r02'}];
  assert.deepEqual(selectedChoices(valid, catalog), valid);
});
