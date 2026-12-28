import {isResolvedNode, type Catalog, type Edge, type GraphNode} from './model.ts';

export type Stage = {
  node: GraphNode;
  step: number;
  scope?: 'run' | 'experiment';
  planning?: boolean;
};

/**
 * Follow one resolved citation, or one directly generated figure/table.
 * Steps control emphasis order. Only the supplied directed edges are drawn;
 * in particular, an experiment-wide dataset is never attributed to a run.
 */
export function traceProvenance(catalog: Catalog, selected?: GraphNode) {
  if (
    !selected ||
    !['figure', 'table'].includes(selected.kind) ||
    !selected.experiment_key ||
    !selected.artifact_id ||
    !isResolvedNode(selected, catalog)
  )
    return;
  const {nodes, edges} = catalog.graph;
  const byID = new Map(nodes.map((node) => [node.id, node]));
  const current = byID.get(selected.id);
  if (
    !current ||
    current.kind !== selected.kind ||
    current.experiment_key !== selected.experiment_key ||
    current.run_id !== selected.run_id ||
    current.artifact_id !== selected.artifact_id
  )
    return;
  const path = new Set<Edge>();
  const stages: Stage[] = [];
  const add = (node: GraphNode) => stages.push({node, step: stages.length});
  const outgoing = (node: GraphNode, type: string) =>
    edges.filter((e) => e.source === node.id && e.type === type);
  const experiment = byID.get('experiment:' + selected.experiment_key);
  if (experiment?.kind !== 'experiment') return;
  const owner = selected.run_id
    ? byID.get('run:' + selected.experiment_key + '/' + selected.run_id)
    : experiment;
  if (!owner) return;
  if (selected.run_id) {
    const parent = outgoing(owner, 'included_in').find((e) => e.target === experiment.id);
    if (owner.kind !== 'run' || !parent) return;
    path.add(parent);
  }

  let result = selected;
  const citation = catalog.publications?.find(
    (p) =>
      selected.id.startsWith(selected.kind + ':' + p.node_id + '/ref-') &&
      p.sources.some(
        (s) =>
          !s.missing &&
          s.source_node === selected.id &&
          s.verification !== 'mismatch' &&
          s.file_id === selected.artifact_id &&
          s.experiment_key === selected.experiment_key &&
          s.run_id === selected.run_id,
      ),
  );
  if (citation) {
    const paper = byID.get(citation.node_id);
    const publication = outgoing(selected, 'included_in').find((e) => e.target === paper?.id);
    const source = outgoing(selected, 'derived_from');
    if (!paper || !publication || source.length !== 1) return;
    const artifact = byID.get(source[0].target);
    if (
      artifact?.kind !== 'artifact' ||
      artifact.artifact_id !== selected.artifact_id ||
      artifact.run_id !== selected.run_id ||
      artifact.experiment_key !== selected.experiment_key
    )
      return;
    result = artifact;
    path.add(publication);
    path.add(source[0]);
    add(paper);
  }
  const produced = outgoing(result, 'generated_by');
  if (produced.length !== 1 || produced[0].target !== owner.id) return;
  path.add(produced[0]);
  add(selected);
  if (result !== selected) add(result);
  add(experiment);
  if (owner !== experiment) add(owner);

  const last = stages.length;
  const inputs = new Set<string>();
  for (const source of owner === experiment ? [experiment] : [owner, experiment]) {
    for (const edge of outgoing(source, 'uses')) {
      const node = byID.get(edge.target);
      if (node?.kind !== 'dataset') continue;
      path.add(edge);
      if (inputs.has(node.id)) continue;
      inputs.add(node.id);
      stages.push({node, step: last, scope: source === experiment ? 'experiment' : 'run'});
    }
  }
  const seenPlan = new Set<string>();
  const planStep = stages.length;
  for (const edge of outgoing(experiment, 'derived_from')) {
    const planNode = byID.get(edge.target);
    if (planNode?.kind !== 'plan') continue;
    path.add(edge);
    if (!seenPlan.has(planNode.id)) {
      seenPlan.add(planNode.id);
      stages.push({node: planNode, step: planStep, planning: true});
    }
    const decStep = planStep + 1;
    for (const decEdge of outgoing(planNode, 'derived_from')) {
      const decNode = byID.get(decEdge.target);
      if (decNode?.kind !== 'decision') continue;
      path.add(decEdge);
      if (!seenPlan.has(decNode.id)) {
        seenPlan.add(decNode.id);
        stages.push({node: decNode, step: decStep, planning: true});
      }
    }
  }
  const nodeSteps = new Map(stages.map((s) => [s.node.id, s.step]));
  const edgeSteps = new Map(
    [...path].map((e) => [e, Math.max(nodeSteps.get(e.source)!, nodeSteps.get(e.target)!)]),
  );
  return {stages, nodeSteps, edgeSteps, last: stages.at(-1)!.step};
}
