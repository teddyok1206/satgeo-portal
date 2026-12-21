import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const css = (file) => readFileSync(new URL('../src/' + file, import.meta.url), 'utf8');
const colors = new Map(
  Array.from(css('tokens.css').matchAll(/--([\w-]+): (#[0-9a-f]{6});/gi), (m) => [
    m[1],
    m[2],
  ]),
);
function luminance(key) {
  const value = colors.get(key);
  assert.ok(value, key);
  const linear = value.match(/\w\w/g).map((pair) => {
    const x = parseInt(pair, 16) / 255;
    return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4;
  });
  return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
}
function check(a, b, minimum) {
  const [x, y] = [luminance(a), luminance(b)].sort((a, b) => a - b);
  const ratio = (y + 0.05) / (x + 0.05);
  assert.ok(ratio >= minimum, a + ' / ' + b + ' ' + ratio);
}
test('foreground tokens retain contrast across workspace, hover, popovers and selection', () => {
  for (const surface of ['canvas', 'panel', 'raised', 'hover', 'selected', 'pressed']) {
    for (const ink of [
      'text',
      'bright',
      'dim',
      'soft',
      'accent',
      'selected-text',
      'good',
      'caution',
      'bad',
      'running',
    ])
      check(ink, surface, 4.5);
  }
  for (const surface of ['canvas', 'panel', 'raised', 'hover'])
    check('border-control', surface, 3);
  for (const surface of ['action', 'action-hover']) check('action-text', surface, 4.5);
});
test('interface and measurement marks have independent paint sources', () => {
  assert.equal(colors.get('accent'), '#69dcff');
  assert.equal(colors.get('action'), '#5ccfca');
  assert.equal(colors.get('psf-missing'), '#c0aff9');
  assert.equal(colors.get('psf-probe'), '#e1b779');
  assert.match(css('science/science.css'), /\.science-plane \{[^}]+var\(--psf-missing\)/);
  assert.equal(colors.get('series-mark'), '#ad9ae5');
  assert.equal(colors.get('network-edge'), '#c0aff9');
  assert.equal(colors.get('plot-mark'), '#ab99e6');
  assert.notEqual(colors.get('selected'), colors.get('psf-missing'));
});
