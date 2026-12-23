// Run from apps/studio. Inspect the real production graph in memory, leaving the installed assets alone.
import assert from 'node:assert/strict';
import { build } from 'vite';

const built = await build({build: {write: false, manifest: true}, logLevel: 'error'});
const files = new Map([built].flat().flatMap(result => result.output).map(item => [item.fileName, item]));
const manifest = JSON.parse(files.get('.vite/manifest.json').source);
const initial = new Set();
function include(file) {
  if (initial.has(file)) return;
  const output = files.get(file);
  assert.ok(output, 'Missing startup file ' + file);
  initial.add(file);
  if (output.type === 'chunk') {
    for (const dependency of output.imports) include(dependency);
    for (const style of output.viteMetadata.importedCss) include(style);
  }
}
for (const match of files.get('index.html').source.matchAll(/(?:src|href)="\/(assets\/[^"]+\.(?:js|css))"/g)) {
  include(match[1]);
}
// main is awaited during shell initialization, even though Vite classifies it as dynamic.
include(manifest['src/main.ts'].file);
const size = {js: 0, css: 0};
const deferred = /\/(?:node_modules\/react-dom|src\/(?:modelspage|scientific-document|study-view|workflow-capabilities|datatable-view|project-folder|project-library)\.tsx?$)/;
for (const name of initial) {
  const item = files.get(name);
  if (item.type === 'chunk') {
    size.js += Buffer.byteLength(item.code);
    for (const module of item.moduleIds) assert.doesNotMatch(module, deferred, 'Eager module ' + module);
  } else if (name.endsWith('.css')) size.css += Buffer.byteLength(item.source);
}
console.log('Initial Studio bytes', size);
assert.ok(size.js > 0 && size.js <= 1_870_000, 'Check Studio startup JavaScript and eager imports');
assert.ok(size.css > 0 && size.css <= 770_000, 'Check the initial Studio stylesheet cascade');
