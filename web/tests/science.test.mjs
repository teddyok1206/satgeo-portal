import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {
  histogram,
  intensity,
  project,
  readGraph,
  readMap,
  readPlot,
  readPsf,
  unproject,
} from '../src/science/data.ts';
import {updateInteraction} from '../src/module-api.ts';

function fixture(name) {
  return JSON.parse(
    readFileSync('../templates/science/projects/orbit/experiments/ORB-001/' + name + '.json'),
  );
}

test('registered north-up grids use lon/lat and outside pixel edges, not centers', () => {
  const {bbox, width, height, times} = readMap(fixture('map'));
  assert.deepEqual(project(bbox, [10, 0]), [0, 0]);
  assert.deepEqual(project(bbox, [18, -4]), [1, 1]);
  const first = unproject(bbox, [0.5 / width, 0.5 / height]);
  assert.deepEqual(first, [10.00625, -0.00625]);
  assert.deepEqual(unproject(bbox, project(bbox, [14, -2.25])), [14, -2.25]);
  assert.deepEqual(times, [1704067200000, 1704067200500, 1704067201000, 1704067201500]);
  const map = fixture('map');
  assert.throws(() => readMap({...map, crs: 'EPSG:3857'}));
  assert.throws(() => readMap({...map, bbox: [18, -4, 10, 0]}));
  map.layers[1].features[0].times.reverse();
  assert.throws(() => readMap(map));
});
test('group time, object and camera are independent, invalid timestamps are ignored', () => {
  const key = 'group:example';
  const selection = updateInteraction(new Map(), {
    key,
    event: {type: 'selection', value: 'a'},
  });
  const time = updateInteraction(selection, {key, event: {type: 'time', value: 0}});
  assert.equal(time.get(key).selection, 'a');
  assert.equal(time.get(key).time, 0);
  assert.equal(time, updateInteraction(time, {key, event: {type: 'time', value: NaN}}));
  assert.equal(time, updateInteraction(time, {key, event: {type: 'time', value: 0}}));
});
test('null gaps remain gaps and shared histogram bins count the right boundary once', () => {
  const data = readPlot(fixture('plot'));
  assert.equal(data.series[1].samples[2].y, null);
  assert.deepEqual(histogram([0, 1, 2, 3, 4], [0, 4], 2), [
    {low: 0, high: 2, count: 2},
    {low: 2, high: 4, count: 3},
  ]);
  assert.deepEqual(histogram([9, 9], [9, 9], 3), [{low: 9, high: 9, count: 2}]);
  const file = fixture('plot');
  file.series[0].samples[0][1] = Infinity;
  assert.throws(() => readPlot(file));
});
test('stored PSF data are never renormalized or filled and null is not zero', () => {
  const {planes} = readPsf(fixture('psf'));
  assert.equal(intensity(planes[0].values[0], 0, 1), null);
  assert.equal(intensity(0, 0, 1), 0);
  assert.equal(intensity(planes[0].values[12], 0, 1), 204);
  assert.equal(planes[0].values[12], 0.8);
  assert.equal(intensity(-3, -2, 0), 0);
  assert.equal(intensity(0.5, 0, 1), 128);
  assert.equal(intensity(1.5, 0, 1), 255);
  assert.throws(() => readPsf({...fixture('psf'), width: 6}));
});
test('network endpoints use existing identities; invalid references and styles fail closed', () => {
  const dataset = fixture('graph');
  const graph = readGraph(dataset);
  assert.equal(graph.edges[0].b.id, 'c');
  assert.equal(graph.edges[0].a, graph.nodes[0]);
  dataset.edges[0].target = 'missing';
  assert.throws(() => readGraph(dataset));
  const map = fixture('map');
  map.layers[0].color = 'url(#test)';
  assert.throws(() => readMap(map));
});
