import {test} from 'node:test';
import assert from 'node:assert/strict';
import {browserFiles, route, target} from '../src/model.ts';

test('a common bookmark never selects a run copy after the common file disappears', () => {
  const file = {id: 'raster'};
  const run = {run_id: 'r02', artifacts: [file]};
  const exp = {key: 'x/sample', artifacts: [file], runs: [run]};
  const selected = {
    id: 'figure:x/sample/raster',
    experiment_key: exp.key,
    artifact_id: 'raster',
  };
  const query = route(target(selected, {experiments: [exp]})).query;
  assert.equal(query.get('run'), null);
  assert.equal(browserFiles(exp, run, query).selected.scope, undefined);
  exp.artifacts = [];
  assert.equal(browserFiles(exp, run, query).selected, undefined);
  assert.equal(
    browserFiles(exp, run, new URLSearchParams('artifact=raster&scope=run')).selected,
    undefined,
  );
});

test('unscoped graph references with ambiguous producers stay unresolved', () => {
  const runs = ['r01', 'r02'].map((run_id) => ({run_id, artifacts: [{id: 'a'}]}));
  const exp = {key: 'x/sample', artifacts: [], runs};
  const selected = {id: 'figure:x/sample/a', experiment_key: exp.key, artifact_id: 'a'};
  const query = route(target(selected, {experiments: [exp]})).query;
  assert.equal(query.get('run'), null);
  assert.equal(browserFiles(exp, runs[1], query).selected, undefined);
});
