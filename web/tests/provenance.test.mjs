import assert from 'node:assert/strict';
import test from 'node:test';
import {frameCamera, stableLayout} from '../src/layout.ts';
import {traceProvenance} from '../src/provenance.ts';

function evidence(kind = 'figure') {
  const attrs = {artifact_id: 'file', experiment_key: 'case/E', run_id: 'r02'};
  const paper = {id: 'manuscript:demo/paper', kind: 'manuscript'};
  const figure = {id: kind + ':' + paper.id + '/ref-item', kind, ...attrs};
  const artifact = {id: 'artifact:run:case/E/r02/a', kind: 'artifact', ...attrs};
  const exp = {id: 'experiment:case/E', kind: 'experiment'};
  const run = {id: 'run:case/E/r02', kind: 'run'};
  const other = {id: 'run:case/E/r01', kind: 'run'};
  const a = {id: 'dataset:case/a', kind: 'dataset'};
  const b = {id: 'dataset:case/b', kind: 'dataset'};
  const nodes = [paper, figure, artifact, exp, run, a, b, other];
  const edge = (source, target, type) => ({source: source.id, target: target.id, type});
  const edges = [
    edge(figure, paper, 'included_in'),
    edge(figure, artifact, 'derived_from'),
    edge(artifact, run, 'generated_by'),
    edge(run, exp, 'included_in'),
    edge(run, a, 'uses'),
    edge(exp, b, 'uses'),
    edge(other, exp, 'included_in'),
    edge(other, b, 'uses'),
    edge(exp, paper, 'included_in'),
  ];
  const source = {
    source_node: figure.id,
    file_id: attrs.artifact_id,
    experiment_key: attrs.experiment_key,
    run_id: attrs.run_id,
    verification: 'verified',
  };
  const catalog = {
    graph: {nodes, edges},
    publications: [{node_id: paper.id, sources: [source]}],
  };
  return {catalog, source, nodes, edges, figure, artifact, run, edge, other};
}

for (const kind of ['figure', 'table']) {
  test(kind + ' traces only the cited run, keeping experiment-wide datasets separate', () => {
    const {catalog, nodes, edges, figure} = evidence(kind);
    const trace = traceProvenance(catalog, figure);
    assert.deepEqual(
      trace.stages.map((s) => s.node),
      nodes.slice(0, 7),
    );
    assert.deepEqual(
      trace.stages.map((s) => s.step),
      [0, 1, 2, 3, 4, 5, 5],
    );
    assert.deepEqual(
      trace.stages.slice(-2).map((s) => s.scope),
      ['run', 'experiment'],
    );
    assert.deepEqual(
      edges.map((e) => trace.edgeSteps.get(e)),
      [1, 2, 4, 4, 5, 5, undefined, undefined, undefined],
    );
    assert.equal(trace.last, 5);
  });
  test(kind + ' refuses stale, mismatched, ambiguous and dangling evidence', () => {
    for (const invalidate of [
      ({source}) => {
        source.missing = true;
      },
      ({source}) => {
        source.verification = 'mismatch';
      },
      ({source}) => {
        source.run_id = 'r01';
      },
      ({source}) => {
        source.file_id = 'different';
      },
      ({artifact}) => {
        artifact.run_id = 'r01';
      },
      ({edges}) => {
        edges.splice(3, 1);
      },
      ({edges}) => {
        edges.splice(1, 1);
      },
      ({edges, edge, artifact, other}) => {
        edges.push(edge(artifact, other, 'generated_by'));
      },
      ({catalog}) => {
        catalog.publications = [];
      },
    ]) {
      const fixture = evidence(kind);
      invalidate(fixture);
      assert.equal(traceProvenance(fixture.catalog, fixture.figure), undefined);
    }
  });
}

test('direct results work without a publication or guessed run and dataset', () => {
  const result = {
    kind: 'table',
    id: 'table:case/E/file',
    experiment_key: 'case/E',
    artifact_id: 'file',
  };
  const experiment = {kind: 'experiment', id: 'experiment:case/E'};
  const catalog = {
    graph: {
      nodes: [result, experiment],
      edges: [{source: result.id, target: experiment.id, type: 'generated_by'}],
    },
  };
  const trace = traceProvenance(catalog, result);
  assert.deepEqual(
    trace.stages.map((s) => s.node),
    [result, experiment],
  );
  assert.equal(traceProvenance(catalog, experiment), undefined);
});

test('index refresh preserves coordinates and only an explicit project anchors arrivals', () => {
  const project = {id: 'project:case', kind: 'project'};
  const old = {id: 'experiment:case/E', kind: 'experiment'};
  const fresh = {id: 'experiment:case/F', kind: 'experiment'};
  const orphan = {id: 'experiment:case/G', kind: 'experiment'};
  const initial = stableLayout([project, old], []);
  const positions = new Map(initial.points.map((p) => [p.node.id, p]));
  const {points} = stableLayout(
    [old, fresh, orphan, project],
    [{source: fresh.id, target: project.id, type: 'included_in'}],
    positions,
  );
  const xy = (p) => ({x: p.x, y: p.y});
  assert.deepEqual(xy(points[0]), xy(initial.points[1]));
  assert.deepEqual(xy(points[3]), xy(initial.points[0]));
  assert.deepEqual(points[1].origin, xy(initial.points[0]));
  assert.notDeepEqual(xy(points[1]), points[1].origin);
  assert.equal(points[2].origin, undefined);
});

test('a local camera centers the chosen node while preserving all relative positions', () => {
  const {nodes, edges, run} = evidence();
  const {points} = stableLayout(nodes, edges);
  const original = structuredClone(points);
  const {x, y, z} = frameCamera(points, run.id);
  const position = points.find((p) => p.node.id === run.id);
  assert.equal(450 + x + (position.x - 450) * z, 450);
  assert.equal(300 + y + (position.y - 300) * z, 300);
  assert(
    points.every(
      (p) => Math.abs(x + (p.x - 450) * z) < 396 && Math.abs(y + (p.y - 300) * z) < 256,
    ),
  );
  assert.deepEqual(points, original);
  assert.deepEqual(frameCamera([], ''), {x: 0, y: 0, z: 1});
});
