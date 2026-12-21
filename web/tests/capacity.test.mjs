import {test} from 'node:test';
import assert from 'node:assert/strict';
import {usage, capacitySource, bytes} from '../src/model.ts';

test('capacity text and bar use the same unrounded decimal byte difference', () => {
  const d = {
    total: 549800000000,
    available: 143900000000,
    evidence: 'historical',
    status: 'unknown',
  };
  const value = usage(d);
  assert.equal(bytes(value.used), '405.9 GB');
  assert.equal(value.percent, '73.8%');
  assert.equal(value.fraction, 405900000000 / 549800000000);
  assert.equal(capacitySource(d), '과거 조사');
  assert.equal(d.status, 'unknown');
  assert.equal(usage({total: 100, available: 0}).percent, '100.0%');
  assert.equal(usage({total: 100, available: 100}).percent, '0.0%');
  for (const available of [null, undefined, -1, 999, NaN])
    assert.equal(usage({total: 100, available}), undefined);
});
