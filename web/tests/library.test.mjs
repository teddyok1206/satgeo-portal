import {test} from 'node:test';
import assert from 'node:assert/strict';
import {findFiles} from '../src/library-model.ts';

const file = (path, modified) => ({
  id: path,
  name: path.split('/').pop(),
  path,
  type: 'pdf',
  size: 1,
  modified,
});
const files = [
  file('literature/Radar 10.pdf', '2026-01-01'),
  file('literature/Radar 2.pdf', '2026-03-01'),
  file('literature/안테나 조사.pdf'.normalize('NFD'), '2026-02-01'),
];

test('library search matches every word and decomposed Korean names', () => {
  assert.equal(findFiles(files, '안테나', 'name').length, 1);
  assert.equal(findFiles(files, 'RADAR 10', 'name')[0].name, 'Radar 10.pdf');
  assert.equal(findFiles(files, 'radar 안테나', 'name').length, 0);
});

test('library sorts numbers naturally or by the newest change without changing the input', () => {
  const names = findFiles(files, 'radar', 'name').map((f) => f.name);
  assert.deepEqual(names, ['Radar 2.pdf', 'Radar 10.pdf']);
  assert.equal(findFiles(files, '', 'modified')[0].name, 'Radar 2.pdf');
  assert.equal(files[0].name, 'Radar 10.pdf');
});
