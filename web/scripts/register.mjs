/** Compile an allowlist of local module imports. No view value becomes a JS import. */
import {createHash} from 'node:crypto';
import {lstatSync, mkdirSync, readdirSync, readFileSync, writeFileSync} from 'node:fs';
import {basename, dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {format, resolveConfig} from 'prettier';
import ts from 'typescript';

const stat = (path) => lstatSync(path, {throwIfNoEntry: false});

/** Reject links before crossing any directory, including an optional config parent. */
function directory(path, create = false) {
  let current = '/';
  for (const component of resolve(path).split('/').filter(Boolean)) {
    if (['volumes', 'cloudstorage', 'mobile documents'].includes(component.toLowerCase()))
      throw new Error('A local directory is required');
    current = join(current, component);
    if (create && !stat(current)) mkdirSync(current, {mode: 0o700});
    const entry = stat(current);
    if (!entry) return false;
    if (!entry.isDirectory()) throw new Error('Unsafe module directory');
  }
  return true;
}

function plainFile(path, limit) {
  const entry = stat(path);
  if (!entry?.isFile() || entry.nlink !== 1 || entry.size > limit)
    throw new Error('Unsafe or oversized registry input');
  return readFileSync(path, 'utf8');
}
function manifest(dir, raw = plainFile(join(dir, 'module.json'), 128 * 1024)) {
  const name = basename(dir);
  const meta = JSON.parse(raw);
  if (
    meta.id !== name ||
    name.length > 64 ||
    !/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(name) ||
    meta.entry !== 'index.tsx' ||
    !stat(join(dir, 'index.tsx'))?.isFile()
  )
    throw new Error('Invalid module directory or entry: ' + name);
  if (
    !/^\d+\.\d+\.\d+$/.test(meta.version) ||
    !meta.name ||
    !meta.description ||
    meta.error_handling !== 'panel' ||
    !Array.isArray(meta.dependencies) ||
    !meta.inputs ||
    !meta.optional_inputs ||
    !meta.config_schema ||
    !meta.defaults ||
    !Array.isArray(meta.interactions)
  )
    throw new Error('Incomplete module manifest: ' + name);
  // Keep unrelated user settings out of the generated browser bundle.
  const fields = [
    'id',
    'version',
    'name',
    'description',
    'inputs',
    'optional_inputs',
    'config_schema',
    'defaults',
    'entry',
    'interactions',
    'dependencies',
    'error_handling',
  ];
  return Object.fromEntries(fields.map((key) => [key, meta[key]]));
}

export function discover(root) {
  if (!directory(root)) throw new Error('Missing built-in module directory');
  const modules = [];
  for (const entry of readdirSync(root, {withFileTypes: true}).sort((a, b) =>
    a.name.localeCompare(b.name, 'en'),
  )) {
    if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
    const dir = join(root, entry.name);
    if (!stat(join(dir, 'module.json'))) continue;
    modules.push(manifest(dir));
  }
  return modules;
}

/** Optional renderers must be self-contained. Never bundle arbitrary local files. */
function validateImports(code) {
  const tree = ts.createSourceFile('index.tsx', code, ts.ScriptTarget.Latest, true);
  const visit = (node) => {
    if (
      (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
      node.moduleSpecifier &&
      !['react', '../../module-api.ts'].includes(node.moduleSpecifier.text)
    )
      throw new Error('Unregistered renderer dependency');
    if (
      ts.isImportEqualsDeclaration(node) ||
      node.kind === ts.SyntaxKind.ImportKeyword ||
      (ts.isIdentifier(node) && node.text === 'require')
    )
      throw new Error('Dynamic dependencies are not allowed');
    ts.forEachChild(node, visit);
  };
  visit(tree);
}

/** Read only explicitly trusted, content-pinned local modules. */
function configured(config) {
  if (!directory(dirname(config)) || !stat(config)) return [];
  const data = JSON.parse(plainFile(config, 128 * 1024));
  if (!Array.isArray(data?.modules)) throw new Error('Expected a modules array');
  if (data.schema_version === undefined && data.modules.every((p) => typeof p === 'string')) {
    if (data.modules.length) console.warn('Legacy modules need review with module-register');
    return [];
  }
  if (data.schema_version !== 2) throw new Error('Unsupported module registry');
  return data.modules
    .filter((pin) => pin.enabled === true)
    .map((pin) => {
      if (
        !/^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/.test(pin.id) ||
        !/^[a-f0-9]{64}$/.test(pin.sha256)
      )
        throw new Error('Invalid module pin');
      const dir = join(dirname(config), '..', 'modules', pin.sha256, pin.id);
      if (!directory(dir)) throw new Error('Missing registered module');
      const raw = plainFile(join(dir, 'module.json'), 128 * 1024);
      const code = plainFile(join(dir, 'index.tsx'), 2 * 1024 * 1024);
      const digest = createHash('sha256').update(raw).update('\0').update(code).digest('hex');
      if (pin.sha256 !== digest) throw new Error('Module content changed');
      const meta = manifest(dir, raw);
      if (pin.version !== meta.version) throw new Error('Module version changed');
      validateImports(code);
      return {meta: {...meta, digest}, code};
    });
}

/** Immutable staging keeps source paths out of the registry and preserves template imports. */
export function prepareRegistry(src = 'src', config = '../.local/config/modules.json') {
  const modules = discover(join(src, 'modules'));
  const stage = join(src, '.registered');
  directory(stage);
  const staged = new Map();
  const external = configured(config);
  for (const {meta} of external) {
    if (modules.some((m) => m.id === meta.id))
      throw new Error('Duplicate module id: ' + meta.id);
    modules.push(meta);
  }
  for (const {meta, code} of external) {
    const hash = createHash('sha256').update(code).digest('hex');
    const name = meta.id + '-' + hash;
    const target = join(stage, name);
    directory(target, true);
    const file = join(target, 'index.tsx');
    if (!stat(file)) writeFileSync(file, code, {flag: 'wx', mode: 0o600});
    else if (plainFile(file, 2 * 1024 * 1024) !== code)
      throw new Error('Unexpected staged module contents');
    staged.set(meta.id, name);
  }
  return source(modules, staged);
}

export function source(modules, staged = new Map()) {
  return [
    '// Generated by scripts/register.mjs. Edit module.json and index.tsx instead.',
    'import type {Registration} from "./module-api.ts";',
    'export const registry = new Map<string,Registration>([',
    ...modules.map((meta) => {
      const folder = staged.has(meta.id)
        ? '.registered/' + staged.get(meta.id)
        : 'modules/' + meta.id;
      return (
        '[' +
        JSON.stringify(meta.id) +
        ',{manifest:' +
        JSON.stringify(meta) +
        ',load:()=>import(' +
        JSON.stringify('./' + folder + '/index.tsx') +
        ')}],'
      );
    }),
    ']);',
  ].join('\n');
}
if (fileURLToPath(import.meta.url) === process.argv[1]) {
  if (directory('dist')) {
    for (const name of ['index.html', 'mark.svg', 'app.js', 'app.css']) {
      const entry = stat(join('dist', name));
      if (entry && (!entry.isFile() || entry.nlink !== 1))
        throw new Error('Unsafe build output file');
    }
  }
  const destination = 'src/registry.generated.ts';
  const generated = await format(prepareRegistry(), {
    ...(await resolveConfig(destination)),
    parser: 'typescript',
  });
  const existing = stat(destination);
  if (existing && (!existing.isFile() || existing.nlink !== 1))
    throw new Error('Unsafe generated registry path');
  if (!existing || readFileSync(destination, 'utf8') !== generated)
    writeFileSync(destination, generated, {flag: existing ? 'w' : 'wx', mode: 0o600});
}
