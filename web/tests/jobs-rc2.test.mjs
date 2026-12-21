import {test} from 'node:test';
import {execFileSync} from 'node:child_process';

test('unavailable jobs control and unresolved PID files show a safe reason without actions', () => {
  const bundle = execFileSync(
    'node_modules/@esbuild/darwin-arm64/bin/esbuild',
    [
      '--loader=tsx',
      '--bundle',
      '--platform=node',
      '--format=cjs',
      '--jsx=automatic',
      '--external:react',
      '--external:react-dom',
      '--external:lucide-react',
    ],
    {
      input: `
        import assert from 'node:assert/strict';
        import {renderToStaticMarkup} from 'react-dom/server';
        import {Controls} from './src/control.tsx';
        import {counts} from './src/services.ts';
        const service = {id: 'worker', capabilities: ['jobs']};
        const services = [service, {...service, id:'other'}];
        assert.equal(counts({services, states:{worker:{jobs:0}}}).jobs, undefined);
        assert.equal(counts({services, states:{worker:{jobs:0},other:{jobs:0}}}).jobs, 0);
        for (const management of [
          {blocked: true, reason: 'jobs 계약 필요'},
          {actions: [], reason: 'PID 파일 확인'},
        ]) {
          const html = renderToStaticMarkup(
            <Controls service={service} state={{management, status:'unknown'}}/>
          );
          assert.ok(html.includes(management.reason));
          assert.doesNotMatch(html, /data-control=|data-control-key/);
        }
      `,
    },
  );
  execFileSync(process.execPath, ['--input-type=commonjs'], {input: bundle});
});
