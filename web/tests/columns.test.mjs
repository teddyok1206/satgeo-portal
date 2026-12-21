import test from 'node:test';
import assert from 'node:assert/strict';
import {experimentQuery, ordered, settings, width} from '../src/columns.ts';

test('table sorted before paging retains immutable numeric ids, total files and tie order', () => {
  const items = ['A-10', 'A-2', 'A-01'].map((experiment_id, i) => ({
    experiment_id,
    artifact_count: i === 2 ? 8 : 2,
    runs: [],
  }));
  const by = (sort, desc = false) =>
    ordered(items, settings({sort, desc})).map((e) => e.experiment_id);
  assert.deepEqual(by('experiment_id'), ['A-01', 'A-2', 'A-10']);
  assert.deepEqual(by('files', true), ['A-01', 'A-10', 'A-2']);
  assert.deepEqual(by('unknown'), ['A-10', 'A-2', 'A-01']);
  assert.equal(ordered(items, settings()), items);
});
test('table preferences cannot hide identifiers or navigate to an arbitrary target', () => {
  const value = settings({
    hidden: ['experiment_id', 'title', 'files', 'other'],
    sizes: {runs: 1, files: Infinity},
  });
  assert.deepEqual(value.hidden, ['files']);
  assert.equal(value.sizes.files, settings().sizes.files);
  assert.ok(value.sizes.runs >= 72);
  assert.equal(width('title', 9999), 640);
  assert.equal(experimentQuery('project=origin&q=it&p=2'), 'project=origin&q=it&p=2');
  assert.equal(experimentQuery('view=x&collection=y'), '');
  assert.equal(experimentQuery({}), '');
});
