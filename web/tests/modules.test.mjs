import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {
  mkdtempSync,
  mkdirSync,
  copyFileSync,
  linkSync,
  writeFileSync,
  rmSync,
  symlinkSync,
  readFileSync,
} from 'node:fs';
import {join, resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {discover, source, prepareRegistry} from '../scripts/register.mjs';
import {
  initial,
  clampView,
  zoomView,
  interactionKey,
  updateInteraction,
  resolveInputs,
  measurements,
} from '../src/module-api.ts';

const manifests = discover('src/modules');
const viewer = manifests.find((m) => m.id === 'image-viewer');
const table = manifests.find((m) => m.id === 'metrics-table');
const plot = manifests.find((m) => m.id === 'interactive-plot');
const item = {id: 'demo-img', preview: 'image'};
const exp = {artifacts: [item], metrics: {x: {value: 4}}};
const run = {run_id: 'r03', artifacts: [{...item, id: 'specific'}], metrics: {}};

test('trusted manifests discover four core modules with unique identities', () => {
  const ids = manifests.map((m) => m.id);
  assert.equal(ids.length, new Set(ids).size);
  for (const id of ['image-viewer', 'image-comparison', 'metrics-table', 'interactive-plot'])
    assert.ok(ids.includes(id));
  assert.equal(viewer.version, '1.0.0');
  assert.deepEqual(plot.interactions, ['hover', 'selection']);
});
test('installer discovers and bundles a fifth renderer without changing the app', () => {
  const root = mkdtempSync('.test-registration-');
  try {
    const dest = join(root, 'modules', 'metric-count');
    mkdirSync(dest, {recursive: true});
    for (const path of ['index.tsx', 'module.json'])
      copyFileSync(join('../templates/module', path), join(dest, path));
    const registry = join(root, 'registry.generated.ts');
    writeFileSync(registry, source(discover(join(root, 'modules'))));
    const compiled = execFileSync('node_modules/@esbuild/darwin-arm64/bin/esbuild', [
      registry,
      '--platform=node',
      '--bundle',
      '--jsx=automatic',
      '--external:react',
      '--format=cjs',
    ]);
    execFileSync(process.execPath, ['--input-type=commonjs'], {
      input:
        compiled +
        "\nmodule.exports.registry.get('metric-count').load().then(m=>require('node:assert/strict').equal(typeof m.default,'function'));",
    });
    writeFileSync(join(dest, 'module.json'), JSON.stringify({...viewer, id: '../outside'}));
    assert.throws(() => discover(join(root, 'modules')));
  } finally {
    rmSync(root, {recursive: true});
  }
});
test('binding validates input types and scopes file ids to the selected run', () => {
  const panel = (id) => ({inputs: {image: id}});
  assert.equal(resolveInputs(panel(item.id), viewer, exp, run).image.source, '실험 공통');
  assert.equal(resolveInputs(panel('specific'), viewer, exp, run).image.source, '실행 r03');
  for (const invalid of [
    panel('specific'),
    panel('/tmp/a.png'),
    panel('$metrics'),
    {inputs: {}},
    {inputs: {image: item.id, other: item.id}},
  ]) {
    assert.throws(() => resolveInputs(invalid, viewer, exp));
  }
  assert.throws(() =>
    resolveInputs(panel(item.id), viewer, {
      ...exp,
      artifacts: [{...item, preview: 'metadata'}],
    }),
  );
});
test('metric input falls back to labelled common references and never mixes scopes', () => {
  const panel = {inputs: {metrics: '$metrics'}};
  const common = resolveInputs(panel, table, exp, run);
  assert.match(common.metrics.source, /실험 공통.*제외/);
  assert.equal(common.metrics.metrics.x.value, 4);
  const inputs = resolveInputs(panel, plot, exp, {
    ...run,
    metrics: {y: {value: 3}, z: {value: 2}},
  });
  assert.deepEqual(measurements({inputs, config: {keys: ['z']}}).entries, [
    ['z', {value: 2}],
  ]);
  assert.equal(inputs.metrics.metrics.x, undefined);
});
test('viewport broadcasts are normalized, shared only by group and reset by a new tab', () => {
  const a = interactionKey({id: 'a', sync_group: 'figures'}),
    b = interactionKey({id: 'b', sync_group: 'figures'});
  const solo = interactionKey({id: 'figures'});
  assert.equal(a, b);
  assert.notEqual(a, solo);
  let state = new Map();
  const zoomed = zoomView(initial.viewport, 2, 0.1, 0.2);
  state = updateInteraction(state, {key: a, event: {type: 'viewport', value: zoomed}});
  assert.deepEqual(state.get(b).viewport, {zoom: 2, x: -0.1, y: -0.2});
  state = updateInteraction(state, {
    key: b,
    event: {type: 'viewport', value: {zoom: 2, x: 0.25, y: -0.2}},
  });
  assert.equal(state.get(a).viewport.x, 0.25);
  assert.equal(state.has(solo), false);
  assert.equal(initial.viewport.zoom, 1);
  assert.deepEqual(clampView({zoom: 0, x: 1, y: 1}), initial.viewport);
  assert.deepEqual(clampView({zoom: NaN, x: 0, y: 0}), initial.viewport);
  assert.equal(clampView({zoom: 100, x: 100, y: 0}).zoom, 16);
});
test('hover and selection are independent and repeat events do not bounce', () => {
  const event = (type, value) => ({key: 'group:a', event: {type, value}});
  const selected = updateInteraction(new Map(), event('selection', 'first'));
  const hovered = updateInteraction(selected, event('hover', 'second'));
  assert.equal(hovered.get('group:a').selection, 'first');
  assert.equal(hovered.get('group:a').hover, 'second');
  assert.equal(hovered, updateInteraction(hovered, event('hover', 'second')));
  assert.equal(
    updateInteraction(hovered, event('hover', null)).get('group:a').selection,
    'first',
  );
});

function fixture() {
  const root = resolve(mkdtempSync('.test-registration-'));
  const module = join(root, 'private-directory', 'metric-count'),
    src = join(root, 'src'),
    config = join(root, 'config', 'modules.json');
  mkdirSync(join(root, 'config'));
  mkdirSync(module, {recursive: true});
  mkdirSync(join(src, 'modules'), {recursive: true});
  for (const file of ['module.json', 'index.tsx'])
    copyFileSync(join('../templates/module', file), join(module, file));
  const pin = () => {
    const {id, version} = JSON.parse(readFileSync(join(module, 'module.json'), 'utf8'));
    const sha256 = createHash('sha256')
      .update(readFileSync(join(module, 'module.json')))
      .update('\0')
      .update(readFileSync(join(module, 'index.tsx')))
      .digest('hex');
    const destination = join(root, 'modules', sha256, 'metric-count');
    mkdirSync(destination, {recursive: true});
    for (const file of ['module.json', 'index.tsx'])
      copyFileSync(join(module, file), join(destination, file));
    return {id, version, sha256, enabled: true};
  };
  return {root, src, config, module, pin};
}
test('a trusted external renderer is opt-in and builds without retaining private paths', () => {
  const {root, src, config, module, pin} = fixture();
  try {
    assert.doesNotMatch(prepareRegistry(src, config), /metric-count/);
    writeFileSync(config, JSON.stringify({modules: [module]}));
    assert.doesNotMatch(prepareRegistry(src, config), /metric-count/);
    const registration = pin();
    writeFileSync(
      config,
      JSON.stringify({schema_version: 2, modules: [registration], pending: []}),
    );
    const source = prepareRegistry(src, config);
    assert.equal(source, prepareRegistry(src, config));
    assert.match(source, /metric-count/);
    assert.ok(!source.includes(root));
    const registry = join(src, 'registry.generated.ts');
    writeFileSync(registry, source);
    const bundle = execFileSync('node_modules/@esbuild/darwin-arm64/bin/esbuild', [
      registry,
      '--bundle',
      '--platform=node',
      '--format=cjs',
      '--minify',
      '--jsx=automatic',
      '--external:react',
    ]).toString();
    assert.ok(!bundle.includes(root));
    assert.doesNotMatch(bundle, /private-directory|modules[.]json/);
    execFileSync(process.execPath, ['--input-type=commonjs'], {
      input:
        bundle +
        "\nmodule.exports.registry.get('metric-count').load().then(m=>require('node:assert/strict').equal(typeof m.default,'function'));",
    });
    const path = join(root, 'modules', registration.sha256, registration.id, 'index.tsx');
    writeFileSync(path, '/* changed */');
    assert.throws(() => prepareRegistry(src, config), /changed/);
    writeFileSync(
      config,
      JSON.stringify({
        schema_version: 2,
        modules: [{...registration, enabled: false}],
        pending: [],
      }),
    );
    assert.doesNotMatch(prepareRegistry(src, config), /metric-count/);
  } finally {
    rmSync(root, {recursive: true});
  }
});
test('module allowlist rejects duplicates, mismatched names, relative paths and symlinks', () => {
  const {root, src, config, module, pin} = fixture();
  try {
    const assertBlocked = (modules) => {
      writeFileSync(config, JSON.stringify({schema_version: 2, modules, pending: []}));
      assert.throws(() => prepareRegistry(src, config));
    };
    const row = pin();
    assertBlocked([row, row]);
    assertBlocked([{...row, id: '../untrusted'}]);
    const file = join(module, 'module.json');
    const original = readFileSync(file);
    writeFileSync(file, JSON.stringify({...table, id: 'other'}));
    assertBlocked([{...pin(), id: row.id}]);
    writeFileSync(file, original);
    const linked = join(root, 'modules', '0'.repeat(64));
    symlinkSync(join(root, 'private-directory'), linked);
    assertBlocked([{...row, sha256: '0'.repeat(64)}]);
    writeFileSync(join(module, 'index.tsx'), "import '../other/local-file.tsx';");
    assertBlocked([pin()]);
    symlinkSync(module, join(src, '.registered'));
    assertBlocked([row]);
    assert.deepEqual(readFileSync(file), original);
  } finally {
    rmSync(root, {recursive: true});
  }
});
test('one transient snapshot link is accepted and further hard links are rejected', () => {
  const {root, src, config, module, pin} = fixture();
  try {
    const row = pin();
    const file = join(root, 'modules', row.sha256, row.id, 'module.json');
    writeFileSync(config, JSON.stringify({schema_version: 2, modules: [row], pending: []}));
    linkSync(file, join(root, 'snapshot-1'));
    assert.doesNotThrow(() => prepareRegistry(src, config));
    linkSync(file, join(root, 'snapshot-2'));
    assert.throws(() => prepareRegistry(src, config), /Unsafe/);
  } finally {
    rmSync(root, {recursive: true});
  }
});
