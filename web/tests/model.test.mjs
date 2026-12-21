import assert from 'node:assert/strict';
import test from 'node:test';
import {
  route,
  link,
  change,
  comparison,
  choose,
  defaultPair,
  verdict,
  canonical,
  viewerUrl,
  includesAll,
  tree,
  target,
  files,
  fileLink,
  result,
  selectRun,
  newestFirst,
  projectNodes,
  bytes,
  display,
  statuses,
} from '../src/model.ts';
import {layout} from '../src/layout.ts';

test('project/experiment paths preserve ids and URI-encode query fields', () => {
  const view = route(
    link('experiments', 'radar/EXP-001', {run: 'r02', tab: 'results', artifact: '과제?100%'}),
  );
  assert.equal(view.id, 'radar/EXP-001');
  assert.equal(view.query.get('artifact'), '과제?100%');
  assert.equal(
    change(view, {tab: 'config', artifact: undefined}),
    '#/experiments/radar/EXP-001?run=r02&tab=config',
  );
  assert.doesNotThrow(() => route('#/experiments/%GG'));
});
test('selecting the same experiment with a different run retains both sides', () => {
  const list = [
    {key: 'radar/EXP-001', run: 'r01'},
    {key: 'radar/EXP-001', run: 'r02'},
  ];
  const chosen = choose(choose([], list[0]), list[1]);
  assert.deepEqual(chosen, list);
  assert.deepEqual(choose(chosen, list[0]), [list[1]]);
  assert.deepEqual(choose(chosen, {key: 'radar/EXP-002'}), [list[1], {key: 'radar/EXP-002'}]);
  const {query} = route(comparison(...chosen));
  assert.equal(query.get('ra'), 'r01');
  assert.equal(query.get('rb'), 'r02');
});
test('strict metric compatibility and direction control judgments', () => {
  const a = {value: 0.4, unit: 'ratio', condition: 'holdout 1', direction: 'max'};
  const b = {...a, value: 0.5};
  assert.equal(verdict(a, b), '개선');
  assert.equal(verdict(a, a), '동일');
  assert.equal(verdict({...a, direction: 'min'}, {...b, direction: 'min'}), '악화');
  assert.equal(verdict(a, undefined), '누락');
  for (const changed of [
    {unit: '%'},
    {direction: 'min'},
    {unit: undefined},
    {condition: 'holdout 2'},
    {value: Infinity},
  ]) {
    assert.equal(verdict(a, {...b, ...changed}), '판정 보류');
  }
  for (const missing of [{condition: ''}, {unit: ' '}, {direction: undefined}]) {
    assert.equal(verdict({...a, ...missing}, {...b, ...missing}), '판정 보류');
  }
});
test('diff compares nested value types and ignores object key ordering', () => {
  assert.equal(
    canonical({x: 2, y: [3, {a: true, b: null}]}),
    canonical({y: [3, {b: null, a: true}], x: 2}),
  );
  assert.notEqual(canonical('1'), canonical(1));
  assert.notEqual(canonical(null), canonical(undefined));
  assert.notEqual(canonical([{x: 'x'}, '7']), canonical(['7', {x: 'x'}]));
});
test('viewer accepts only explicit HTTP loopback links', () => {
  for (const url of [
    'https://example.test',
    'javascript:alert(1)',
    'file:///test',
    'http://127.0.0.1.example.test',
    'http://user@localhost',
    '//localhost',
    'http://[::1]',
  ])
    assert.equal(viewerUrl(url), undefined);
  assert.equal(
    viewerUrl('http://127.0.0.1:59599/?exp=example'),
    'http://127.0.0.1:59599/?exp=example',
  );
});
test('all search tokens must match, including composed Korean text', () => {
  assert.ok(includesAll('탐지 RADAR', 'radar', '표적 탐지'.normalize('NFD')));
  assert.ok(!includesAll('gamma radar', 'radar', '표적 탐지'));
  assert.equal(display(statuses, '__proto__'), '__proto__');
});
test('storage tree preserves raw path entries on intermediate nodes', () => {
  const roots = tree([
    {path: 'projects/example/experiments/E-001', size: 12},
    {path: 'projects/example', project_id: 'example'},
    {path: 'systems/lab'},
  ]);
  assert.equal(roots.length, 2);
  const project = roots[0].children.get('example');
  assert.equal(project.entry.project_id, 'example');
  assert.equal(project.children.get('experiments').children.get('E-001').entry.size, 12);
  assert.equal(bytes(undefined), '미확인');
  assert.equal(bytes(0), '0 B');
});
test('graph target resolves an artifact to the exact producer run', () => {
  const exp = {
    key: 'example/E-001',
    artifacts: [{id: 'shared'}],
    metrics: {m: 1},
    parameters: {x: 2},
    configuration: {},
    runs: [
      {run_id: 'r01', metrics: {m: 3}, parameters: {}, artifacts: [{id: 'r1'}]},
      {run_id: 'r02', artifacts: []},
    ],
  };
  const catalog = {experiments: [exp]};
  assert.equal(
    target({experiment_key: exp.key, artifact_id: 'r1'}, catalog),
    '#/experiments/example/E-001?tab=results&run=r01&artifact=r1',
  );
  assert.equal(
    fileLink(files(exp)[0]),
    '#/experiments/example/E-001?tab=results&artifact=shared',
  );
  assert.equal(selectRun(exp).run_id, 'r02');
  assert.equal(selectRun(exp, 'bad'), undefined);
  const combined = result(exp, selectRun(exp, 'r01'));
  assert.deepEqual(combined.artifacts, [{id: 'r1'}, {id: 'shared'}]);
  assert.equal(combined.parameters.x, 2);
  assert.equal(combined.metrics.m, 3);
  assert.equal(exp.metrics.m, 1);
});
test('graph keeps isolated nodes, drops dangling edges and pins the local center', () => {
  const nodes = ['project', 'run', 'dataset'].map((id) => ({id}));
  const edges = [
    {source: 'dataset', target: 'run'},
    {source: 'run', target: 'absent'},
  ];
  const {points, lines} = layout(nodes, edges, 'run');
  assert.equal(points.length, 3);
  assert.equal(lines.length, 1);
  assert.equal(points.find((p) => p.node.id === 'run').x, 450);
  assert.equal(points.find((p) => p.node.id === 'run').y, 300);
  for (const p of points) {
    assert.ok(Math.abs(p.x - 450) <= 395);
    assert.ok(Math.abs(p.y - 300) <= 255);
  }
  assert.deepEqual(layout(nodes, edges, 'run'), {points, lines});
  assert.equal(layout([], []).points.length, 0);
});
test('large layouts remain bounded without pairwise relaxation', () => {
  const nodes = Array.from({length: 2000}, (_, i) => ({id: String(i)}));
  const {points} = layout(nodes, []);
  assert.equal(points.length, 2000);
  assert.ok(points.every((p) => Number.isFinite(p.x) && Number.isFinite(p.y)));
});

test('redacted evaluation conditions and units are never equivalent evidence', () => {
  for (const hidden of [
    {unit: '[비공개]'},
    {condition: '[비공개]'},
    {condition: 'scene [비공개]'},
  ]) {
    const a = {unit: 'm', condition: 'sample', direction: 'min', value: 4, ...hidden};
    assert.equal(verdict(a, {...a, value: 3}), '판정 보류');
    assert.equal(verdict(a, a), '판정 보류');
  }
});
test('run measurements never inherit experiment-wide results', () => {
  const exp = {metrics: {f1: {value: 0.8}}, artifacts: [], interpretation: 'common'};
  for (const status of ['completed', 'partial', 'planned', 'failed', 'interrupted']) {
    const selected = result(exp, {metrics: {}, artifacts: [], run_id: 'r02', status});
    assert.deepEqual(selected.metrics, {});
    assert.equal(selected.interpretation, undefined);
  }
});

test('default run respects update time, creation time and natural numbering', () => {
  const e = {runs: [{run_id: 'r100'}, {run_id: 'r99'}, {run_id: 'r09'}]};
  assert.equal(selectRun(e).run_id, 'r100');
  assert.equal(selectRun(e, 'r09').run_id, 'r09');
  assert.deepEqual(
    [...e.runs]
      .reverse()
      .sort(newestFirst)
      .map((r) => r.run_id),
    ['r100', 'r99', 'r09'],
  );
  e.runs[1].created_at = '2026-12-21T16:00:00+09:00';
  assert.equal(selectRun(e).run_id, 'r99');
  e.runs[2].created_at = '2026-11-01T08:00:00Z';
  e.runs[2].updated_at = '2026-12-21T08:00:00Z';
  assert.equal(selectRun(e).run_id, 'r09');
  e.runs[0].created_at = e.runs[2].updated_at;
  assert.equal(selectRun(e).run_id, 'r100');
  assert.equal(selectRun({runs: []}), undefined);
});
test('shared outputs are found by experiment and run edges without transitive ownership', () => {
  const graph = {
    nodes: [
      {id: 'pub', kind: 'manuscript', project_id: 'one'},
      {id: 'grant', kind: 'funded_project', project_id: 'one'},
      {id: 'other', kind: 'funded_project', project_id: 'one'},
      {id: 'exp', kind: 'experiment', project_id: 'two'},
      {id: 'run', kind: 'run', experiment_key: 'two/E-001'},
    ],
    edges: [
      {source: 'exp', target: 'pub'},
      {source: 'grant', target: 'run'},
      {source: 'pub', target: 'other'},
    ],
  };
  assert.deepEqual(
    projectNodes(graph, 'two')
      .filter((n) => ['manuscript', 'funded_project'].includes(n.kind))
      .map((n) => n.id),
    ['pub', 'grant'],
  );
  assert.equal(projectNodes(graph, 'unseen').length, 0);
  assert.equal(projectNodes(graph, '').length, 5);
});

test('default comparison finds shared series, metrics and images without preferred ids', () => {
  const base = {
    project_id: 'demo',
    series_id: 'EXAM',
    artifacts: [{preview: 'image'}],
    metrics: {score: {value: 5}},
    runs: [],
  };
  const dataset = [
    {...base, key: 'other', project_id: 'other'},
    {...base, key: 'first'},
    {...base, key: 'no-image', artifacts: []},
    {...base, key: 'second'},
  ];
  assert.deepEqual(defaultPair(dataset), ['first', 'second']);
  assert.deepEqual(defaultPair(dataset.slice(0, 2)), ['other', 'first']);
});
