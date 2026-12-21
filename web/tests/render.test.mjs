import {test} from 'node:test';
import {execFileSync} from 'node:child_process';

/** Bundle only into memory so synthetic records cannot enter dist or the real catalog. */
test('all workspace views render against an isolated producer and escape markup', () => {
  const fixture = execFileSync('node_modules/@esbuild/darwin-arm64/bin/esbuild', [
    'tests/views.tsx',
    '--bundle',
    '--platform=node',
    '--format=cjs',
    '--jsx=automatic',
    '--external:react',
    '--external:react-dom',
    '--external:lucide-react',
  ]);
  execFileSync(process.execPath, ['--input-type=commonjs'], {input: fixture});
});
