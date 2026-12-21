import {test} from 'node:test';
import {execFileSync} from 'node:child_process';

/** Render the actual storage tree in memory, without querying mounted volumes. */
test('shared storage paths retain each matching dataset in both orders and filters', () => {
  const fixture = execFileSync(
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
        import {Context} from './src/ui.tsx';
        import {StoragePage} from './src/storage.tsx';
        import {route} from './src/model.ts';
        const items = [
          {path: 'shared/tiles', project_id: 'alpha', dataset_id: 'd1'},
          {path: 'shared/tiles', project_id: 'beta', dataset_id: 'd2'},
          {path: 'shared/tiles', project_id: 'alpha', dataset_id: 'd3'},
        ];
        for (const entries of [items, [...items].reverse()]) {
          for (const project of ['', 'alpha', 'beta']) {
            const catalog = {projects: [], storage: [
              {id:'test', title:'test', status:'unknown', entries, missing:[]}
            ]};
            const value = {catalog, route:route('#/storage?project=' + project)};
            const html = renderToStaticMarkup(
              <Context.Provider value={value}><StoragePage /></Context.Provider>
            );
            for (const item of items) {
              const target = 'dataset:' + item.project_id + '/' + item.dataset_id;
              assert.equal(decodeURIComponent(html).includes(target),
                !project || item.project_id === project, 'rendered link for ' + target);
            }
          }
        }
      `,
    },
  );
  execFileSync(process.execPath, ['--input-type=commonjs'], {input: fixture});
});
