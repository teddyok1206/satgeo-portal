import {test} from 'node:test';
import assert from 'node:assert/strict';
import {cohort} from '../src/model.ts';

test('a missing, redacted or different input set prevents ranking', () => {
  const e = {datasets: ['sample']};
  const run = {datasets: ['holdout']};
  for (const id of ['', ' ', '[비공개]', 'abc[비공개]']) {
    const missing = {datasets: [id]};
    assert.equal(cohort(missing, missing), '데이터셋 미확인');
  }
  assert.equal(cohort({datasets: []}, e), '데이터셋 미확인');
  assert.equal(cohort(e, e, run, {datasets: ['test']}), '데이터셋 불일치');
  assert.equal(cohort(e, e, run, run), '');
  assert.equal(cohort({datasets: []}, {datasets: []}, run, run), '');
  assert.equal(cohort(e, {datasets: ['holdout', 'sample']}, run), '');
});
