import {test} from 'node:test';
import assert from 'node:assert/strict';
import {entryHistory, category, tabRevision} from '../src/analysis-index.ts';
import {remember, recall} from '../src/preferences.ts';

test('use declared renderer families and registered categories, never labels or experiment numbers', () => {
  const v = {id: 'plot', label: 'map', src: 'report.csv', type: 'csv'};
  assert.equal(category(v), '데이터 표');
  assert.equal(category({...v, type: 'new-geometry'}), 'new-geometry');
  assert.equal(category({...v, type: 'html', src: 'example.mp4'}), '동영상');
  assert.equal(category({...v, category: '보정 결과'}), '보정 결과');
});
test('favorites and recent panels are scoped, bounded and pruned against registered ids', () => {
  const values = new Map();
  const prior = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: (k) => values.get(k) ?? null,
      setItem: (k, v) => values.set(k, v),
    },
  });
  try {
    const entry = {id: 'a', views: [{id: 'v1'}, {id: 'v2'}]};
    const revision = tabRevision({id: 'c', version: 'v1'}, entry, entry.views[0], 'sample');
    remember('lab', 'analysis', revision, {
      star: ['v2', 'gone', 'v2'],
      recent: ['v1', 1, 'v2'],
    });
    assert.deepEqual(entryHistory('lab', revision, entry), {
      star: ['v2'],
      recent: ['v1', 'v2'],
    });
    assert.equal(recall('other', 'analysis', revision), undefined);
    assert.equal(
      recall(
        'lab',
        'analysis',
        tabRevision({id: 'c', version: 'v2'}, entry, entry.views[0], 'sample'),
      ),
      undefined,
    );
    for (let i = 0; i < 51; i++) remember('lab', 'analysis', 'r' + i, i);
    assert.equal(recall('lab', 'analysis', revision), undefined);
    assert.equal(recall('lab', 'analysis', 'r50'), 50);
  } finally {
    if (prior) Object.defineProperty(globalThis, 'localStorage', prior);
    else delete globalThis.localStorage;
  }
});

test('references require the exact common artifact in the owning experiment', async () => {
  const {referencedOwner} = await import('../src/analysis-index.ts');
  const f = {artifact: 'id', src: 'sample.csv'};
  const a = {key: 'x/A', views: [f]};
  const ref = {...f, owner_key: a.key};
  const b = {key: 'x/B', views: [ref]};
  const c = {entries: [b, a]};
  assert.equal(referencedOwner(c, b, ref), a.key);
  assert.equal(referencedOwner(c, a, ref), undefined);
  assert.equal(referencedOwner(c, b, {...ref, artifact: 'stale'}), undefined);
  assert.equal(referencedOwner(c, b, {...ref, src: 'other.csv'}), undefined);
  a.views = [];
  assert.equal(referencedOwner(c, b, ref), undefined);
});
