// Execute the actual route with a mocked upstream; no network or large allocation.
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const web = path.join(root, 'apps/web');
const localRequire = Module.createRequire(path.join(web, 'package.json'));
const ts = localRequire('typescript');
process.env.GLOWLABS_UPLOAD_MAX_BYTES = '16';
const source = fs.readFileSync(path.join(web, 'src/app/api/[...path]/route.ts'), 'utf8');
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
}).outputText;
const route = new Module(path.join(web, 'review-proxy.cjs'), module);
route.filename = path.join(web, 'review-proxy.cjs');
route.paths = Module._nodeModulePaths(web);
route._compile(compiled, route.filename);
let buffered = false;
global.fetch = async () => new Response('{}', { status: 200 });
const request = {
  method: 'POST',
  headers: new Headers({ 'content-type': 'application/json', 'content-length': '32' }),
  nextUrl: { search: '' },
  body: new ReadableStream({ start(controller) { controller.close(); } }),
  arrayBuffer: async () => { buffered = true; return new ArrayBuffer(32); },
};
(async () => {
  const response = await route.exports.POST(request, {
    params: Promise.resolve({ path: ['v1', 'organizations', 'example', 'assets'] }),
  });
  console.log({ status: response.status, buffered, limit: 16, bodyBytes: 32 });
  assert.equal(response.status, 413, 'Oversized JSON upload must be refused before buffering');
})().catch(error => { console.error(error.message); process.exitCode = 1; });
