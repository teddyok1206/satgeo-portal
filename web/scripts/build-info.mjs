// Bind the local UI to the revision at build time, not the checkout at request time.
import {execFileSync} from 'node:child_process';
import {readFileSync, writeFileSync, existsSync} from 'node:fs';
const version = readFileSync('../VERSION', 'utf8').trim();
let commit = 'unversioned';
if (existsSync('../.git')) {
  commit = execFileSync('git', ['-c', 'core.hooksPath=/dev/null', 'rev-parse', 'HEAD'], {
    encoding: 'utf8',
  }).trim();
  if (!/^[a-f0-9]{40,64}$/.test(commit)) throw Error('Invalid local revision');
}
writeFileSync('dist/build.json', JSON.stringify({version, commit}) + '\n');
