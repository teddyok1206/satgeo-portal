import {test} from 'node:test';
import assert from 'node:assert/strict';
import {observation, trail} from '../src/science/clock.ts';
import {loadLayers, saveLayers} from '../src/science/layers.ts';
import {
  restoreGroups,
  serialise,
  timeLink,
  linkedTime,
  panelRevision,
} from '../src/science/restore.ts';
import {change, route} from '../src/model.ts';
import {initial, updateInteraction} from '../src/module-api.ts';

const base = Date.UTC(2024, 0, 1);
const times = [base, base + 500, base + 1000, base + 1500];
test('a trail can begin before the shared timestamp, including sub-second endpoints', () => {
  assert.deepEqual(trail(times, 0, times.at(-1)), {
    start: base,
    previous: 2,
    next: -1,
    exact: 3,
    slider: 3,
  });
  assert.deepEqual(trail(times, 1, times[1]), {
    start: base + 500,
    previous: -1,
    next: 2,
    exact: 1,
    slider: 1,
  });
  assert.equal(observation(times[3]), '2024-01-01T00:00:01.500Z');
  assert.equal(observation(times[3], 'KST'), '2024-01-01T09:00:01.500+09:00');
  assert.equal(observation(base - 1, 'KST'), '2024-01-01T08:59:59.999+09:00');
});
test('a shared time outside the local trail or between samples is never an exact position', () => {
  for (const time of [base - 1, base, base + 750, base + 1600])
    assert.equal(trail(times, 1, time).exact, -1);
  assert.equal(trail(times, 1, base).next, 1);
  assert.equal(trail(times, 0, base + 750).next, 2);
  assert.equal(trail(times, 0, base + 750).previous, 1);
});
const tab = {
  id: 'scene',
  panels: [
    {id: 'left', module: 'raster-map', inputs: {file: 'a'}, config: {}, sync_group: 'pair'},
  ],
};
const run = {run_id: 'r02'};
const key = 'group:pair';
test('moment links bind to view, active run, time origin, input file and sync group', () => {
  const link = timeLink(tab, key, run, base);
  assert.deepEqual(linkedTime(tab, run, link), {key, event: {type: 'time', value: base}});
  for (const candidate of [undefined, {run_id: 'r01'}])
    assert.equal(linkedTime(tab, candidate, link), undefined);
  for (const patch of [
    {inputs: {file: 'b'}},
    {config: {originMs: base}},
    {sync_group: 'other'},
  ]) {
    const second = {...tab, panels: [{...tab.panels[0], ...patch}]};
    assert.equal(linkedTime(second, run, link), undefined);
    assert.notEqual(
      panelRevision({key: 'e'}, run, tab),
      panelRevision({key: 'e'}, run, second),
    );
  }
  for (const bad of ['{}', 'null', '{', '[1,2,3,4,1e100]', '["scene","left","a","r02",null]'])
    assert.equal(linkedTime(tab, run, bad), undefined);
  const current = route('#/experiments/p/e?tab=a&run=r02&moment=one');
  assert.equal(change(current, {run: 'r03'}), '#/experiments/p/e?tab=a&run=r03');
  assert.equal(change(current, {tab: 'b'}), '#/experiments/p/e?tab=b&run=r02');
});
test('reopening a view restores only durable state and rejects stray groups', () => {
  let groups = new Map([
    [key, {...initial, selection: 'a', hover: 'b', time: base}],
    [1, initial],
  ]);
  groups = updateInteraction(groups, {
    key,
    event: {type: 'viewport', value: {zoom: 2, x: 0.5, y: 0}},
  });
  const fresh = restoreGroups(tab, JSON.parse(JSON.stringify(serialise(groups))));
  assert.deepEqual([...fresh.keys()], [key]);
  assert.deepEqual(fresh.get(key), {
    viewport: {zoom: 2, x: 0.5, y: 0},
    selection: 'a',
    hover: null,
    time: base,
  });
  assert.deepEqual(
    restoreGroups(tab, [[key, {viewport: {zoom: 'x'}, time: '0', selection: 3}]]).get(key),
    {...initial, time: undefined},
  );
});
test('a corrupted layer preference must not change the underlying order or hide any layer', () => {
  const layers = [
    {key: 'a', opacity: 100, feature: 5},
    {key: 'b', opacity: 60, feature: 7},
  ];
  const desired = [
    {key: 'b', opacity: 0},
    {key: 'a', opacity: 75},
  ];
  for (const bad of [
    [...desired, desired[1]],
    [desired[0], desired[0]],
    [desired[0], {key: 'a', opacity: -1}],
    null,
    {},
    [],
  ])
    assert.equal(loadLayers(layers, bad), layers);
  assert.deepEqual(saveLayers(loadLayers(layers, desired)), desired);
  assert.equal(loadLayers(layers, desired)[0].feature, 7);
});
