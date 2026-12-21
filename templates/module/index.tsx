import type {ModuleProps} from '../../module-api.ts';

/** Copy this directory to web/src/modules/metric-count before building. */
export default function MetricCount({inputs}: ModuleProps) {
  const input = inputs.metrics;
  if (input.type !== 'metrics') throw new Error('Expected metrics');
  return (
    <p>
      {input.source} · {Object.keys(input.metrics).length}개
    </p>
  );
}
