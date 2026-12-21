import {execFileSync} from 'node:child_process';
import {test} from 'node:test';

/** Synthetic observations only. A status badge never promotes an unverified process. */
test('status, processing and storage markers reflect only supported evidence', () => {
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
        import {MonitorContext} from './src/monitor.tsx';
        import {StoragePage} from './src/storage.tsx';
        import {Services} from './src/applications.tsx';
        import {route} from './src/model.ts';
        import {serviceLabels,unknown} from './src/services.ts';
        const render=(body, hash, catalog={}, data={}) => renderToStaticMarkup(
          <Context.Provider value={{catalog, route:route(hash)}}>
            <MonitorContext.Provider value={{data}}>{body}</MonitorContext.Provider>
          </Context.Provider>
        );
        for (const status of Object.keys(serviceLabels)) {
          for (const verified of [false,true]) {
            for (const jobs of [undefined,0,2]) {
              const state={...unknown,status,verified,jobs};
              const html=render(<Services/>, '#/services', {}, {
                services:[{id:'example',title:'Example'}],states:{example:state}
              });
              const shown=status==='running'&&!verified?'unknown':status;
              assert.ok(html.includes('data-status="'+shown+'"'));
              assert.ok(html.includes(serviceLabels[shown]));
              assert.equal(html.includes('data-processing'), shown==='running' && jobs===2);
            }
          }
        }

        const item={path:'archived/sample',project_id:'sample',dataset_id:'tiles'};
        const storage=[
          {id:'one',title:'One',status:'connected',entries:[item],missing:[]},
          {id:'two',title:'Two',status:'disconnected',entries:[
            {...item,availability:'offline'}],missing:['unresolved']},
          {id:'other',title:'Other',status:'unknown',entries:[],missing:[]},
        ];
        const catalog={projects:[{id:'sample',title:'Sample'}],storage};
        const html=render(<StoragePage/>,'#/storage?device=two&project=sample',catalog);
        assert.equal(html.match(/data-related="true"/g)?.length,2);
        assert.equal(html.match(/&amp;project=sample/g)?.length,3);
        assert.ok(html.includes('data-connection="disconnected"'));
        assert.ok(html.includes('data-availability="offline"'));
        assert.ok(html.includes('class="storage-missing"'));
        assert.ok(!render(<StoragePage/>,'#/storage',catalog).includes('data-related'));
      `,
    },
  );
  execFileSync(process.execPath, ['--input-type=commonjs'], {input: fixture});
});
