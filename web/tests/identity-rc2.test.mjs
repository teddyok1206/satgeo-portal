import assert from 'node:assert/strict';
import test from 'node:test';
import {
  browserFiles,
  comparisonImages,
  isResolvedNode,
  provenance,
  result,
  route,
  target,
  treeState,
} from '../src/model.ts';

const metadata = {artifacts: [], parameters: {}, configuration: {}, metrics: {}};
test('run Git evidence is independent of parent commit and dirtiness', () => {
  for (const parent of [true, false, undefined]) {
    const experiment = {...metadata, git_commit: 'a', working_tree_dirty: parent};
    for (const commit of ['a', 'b', undefined]) {
      for (const dirty of [true, false, undefined]) {
        const run = {...metadata, run_id: 'r01'};
        if (dirty !== undefined) run.working_tree_dirty = dirty;
        if (commit) run.git_commit = commit;
        const resolved = result(experiment, run);
        assert.equal(resolved.working_tree_dirty, dirty);
        assert.equal(resolved.git_commit, commit);
      }
    }
  }
});

test('run configuration identifies common defaults and distinguishes missing Git evidence', () => {
  const experiment = {
    ...metadata,
    code_version: 'v1',
    environment: 'shared',
    working_tree_dirty: false,
  };
  const run = {...metadata, run_id: 'r02', git_commit: 'other'};
  for (const field of ['code_version', 'environment']) {
    assert.equal(
      provenance(result(experiment, run), run, field),
      experiment[field] + ' (실험 공통)',
    );
    const explicit = {...run, [field]: experiment[field]};
    assert.equal(
      provenance(result(experiment, explicit), explicit, field),
      experiment[field],
    );
  }
  assert.equal(treeState(result(experiment, run)), '미기록');
  assert.equal(treeState(experiment), '변경 없음');
});

test('comparison does not reuse a missing run selection for the same common file or a new revision', () => {
  const original = {id: 'same', preview: 'image'};
  const experiment = {...metadata, artifacts: [original]};
  const run = {...metadata, run_id: 'r02', artifacts: [original]};
  const [selected, common] = comparisonImages(experiment, run);
  assert.equal(selected.scope, 'r02');
  assert.notEqual(selected.key, common.key);
  const changed = {...run, artifacts: [{...original, id: 'new'}]};
  const refreshed = comparisonImages(experiment, changed);
  assert.ok(!refreshed.some((item) => item.key === selected.key));
  assert.equal(refreshed[1].key, common.key);
});

for (const kind of ['figure', 'table']) {
  test(
    kind + ' bookmark requires its citation and preserves the producer run on a shared path',
    () => {
      const artifact = {id: 'same'};
      const exp = {
        key: 'trial/E',
        artifacts: [artifact],
        runs: [
          {run_id: 'r02', artifacts: [artifact]},
          {run_id: 'r03', artifacts: []},
        ],
      };
      const pub = 'manuscript:demo/example-paper';
      const node = {
        kind,
        id: kind + ':' + pub + '/ref-proof',
        experiment_key: exp.key,
        run_id: 'r02',
        artifact_id: artifact.id,
      };
      const source = {
        source_node: node.id,
        experiment_key: exp.key,
        run_id: 'r02',
        file_id: artifact.id,
        verification: 'verified',
      };
      const catalog = {experiments: [exp], publications: [{node_id: pub, sources: [source]}]};
      assert.ok(isResolvedNode(node, catalog));
      assert.equal(route(target(node, catalog)).query.get('run'), 'r02');
      assert.equal(
        route(target({...node, id: kind + ':' + pub + '/0'}, catalog)).page,
        'graph',
      );
      assert.equal(route(target({...node, run_id: 'r03'}, catalog)).page, 'graph');
      assert.equal(route(target({...node, artifact_id: 'changed'}, catalog)).page, 'graph');
      assert.equal(route(target(node, {...catalog, publications: []})).page, 'graph');
      const compact = {...catalog, experiments: [{...exp, artifacts: [], runs: []}]};
      assert.equal(route(target(node, compact)).query.get('run'), 'r02');
    },
  );
}

test('results and inspector distinguish owners of one file and reject lost scoped links', () => {
  const common = {id: 'same', kind: 'text', title: 'report'};
  const run = {run_id: 'r02', artifacts: [{...common, title: 'copy'}]};
  const exp = {artifacts: [common], runs: [run]};
  const resolve = (query) =>
    browserFiles(exp, run, new URLSearchParams('artifact=same&' + query));
  const {entries, selected} = resolve('');
  assert.notEqual(entries[0].key, entries[1].key);
  assert.equal(selected.file, common);
  assert.equal(resolve('run=r02').selected.scope, 'r02');
  assert.equal(resolve('run=r02&scope=common').selected.file, common);
  run.artifacts = [];
  assert.equal(resolve('run=r02&scope=run').selected, undefined);
  assert.equal(resolve('run=r02').selected.file, common);
});
