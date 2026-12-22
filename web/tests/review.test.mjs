import {test} from 'node:test';
import assert from 'node:assert/strict';
import {browserFiles, cohort, fileLink, files, selectRun} from '../src/model.ts';

test('run-specific cohorts cannot be masked by a common pool', () => {
  const pool = {datasets: ['A', 'B']};
  assert.equal(
    cohort(pool, pool, {datasets: ['A']}, {datasets: ['B']}),
    '실행별 데이터셋 불일치',
  );
  assert.equal(cohort(pool, pool, {datasets: ['A', 'B']}, {datasets: ['B', 'A', 'A']}), '');
});
test('opening a common file retains the selected run without changing ownership', () => {
  const file = {id: 'x'};
  const exp = {
    key: 'demo/test',
    artifacts: [file],
    runs: [
      {run_id: 'r01', artifacts: [{id: 'x'}]},
      {run_id: 'r02', artifacts: []},
    ],
  };
  const common = new URLSearchParams(fileLink(files(exp)[0], 'r01').split('?')[1]);
  const run = selectRun(exp, common.get('run'));
  assert.equal(run.run_id, 'r01');
  assert.equal(browserFiles(exp, run, common).selected.file, file);
  assert.equal(browserFiles(exp, run, common).selected.scope, undefined);
  const owned = new URLSearchParams(fileLink(files(exp)[1], 'r02').split('?')[1]);
  assert.equal(owned.get('run'), 'r01');
  assert.equal(browserFiles(exp, run, owned).selected.scope, 'r01');
});
