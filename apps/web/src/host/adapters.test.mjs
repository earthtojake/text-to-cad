import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { build } from 'esbuild';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const temporary = await mkdtemp(join(tmpdir(), 'web-host-adapters-'));
const output = join(temporary, 'adapters.mjs');
await build({
  stdin: { contents: `export {createWebPromptContext} from './promptContext.ts';export {browserClipboard} from './clipboard.ts';export {referenceLinks} from './referenceLinks.ts';`, resolveDir: fileURLToPath(new URL('.', import.meta.url)) },
  bundle: true, platform: 'node', format: 'esm', outfile: output,
});
const { createWebPromptContext, browserClipboard, referenceLinks } = await import(pathToFileURL(output).href);
after(() => rm(temporary, { recursive: true, force: true }));
const reference = { id: 'ref', kind: 'reference', reference: { resource: { kind: 'workspace-file', path: '/Car project/folder/part.step', revision: 'r4' }, target: { kind: 'cad-selector', selectors: ['bracket/f:bracket.extrude1.3'] } } };
const context = (operationId, parts) => ({ schemaVersion: 1, operationId, parts });
function replaceGlobal(name, value) {
  const descriptor = Object.getOwnPropertyDescriptor(globalThis, name);
  Object.defineProperty(globalThis, name, { configurable: true, value });
  return () => descriptor ? Object.defineProperty(globalThis, name, descriptor) : delete globalThis[name];
}

test('web references name the file by its absolute path, in ordered plain text, with duplicate delivery suppressed', async () => {
  const writes = [];
  const clipboard = { writeText: async text => writes.push(text) };
  const port = createWebPromptContext(clipboard);
  const bundle = context('text', [{ id: 'intro', kind: 'text', text: 'Inspect this face' }, reference]);
  const result = await port.deliver(bundle);
  assert.deepEqual(result, { status: 'copied', partIds: ['intro', 'ref'] });
  assert.deepEqual(await port.deliver(bundle), result);
  assert.deepEqual(writes, ['Inspect this face\n"/Car project/folder/part.step"#bracket/f:bracket.extrude1.3']);
});

test('browser mixed copy starts within the gesture and reports separate representations truthfully', async () => {
  const events = [];
  let resolve;
  const image = new Promise(done => { resolve = done; });
  class Item { constructor(content) { this.content = content; events.push('item'); } }
  const restoreItem = replaceGlobal('ClipboardItem', Item);
  const restoreNavigator = replaceGlobal('navigator', { clipboard: { write: async items => {
    events.push('write');
    assert.equal(await items[0].content['text/plain'].text(), '"/Car project/folder/part.step"#bracket/f:bracket.extrude1.3');
    assert.equal(typeof items[0].content['image/png'].then, 'function');
    await items[0].content['image/png'];
    events.push('encoded');
  } } });
  try {
    const port = createWebPromptContext(browserClipboard);
    const delivered = port.deliver(context('mixed', [reference, { id: 'png', kind: 'attachment', name: 'view.png', mimeType: 'image/png', content: image, about: ['ref'] }]));
    assert.deepEqual(events, ['item', 'write']);
    resolve(new Blob(['encoded'], { type: 'image/png' }));
    const result = await delivered;
    assert.equal(result.status, 'partial');
    assert.deepEqual(result.partIds, ['ref', 'png']);
    assert.match(result.message, /Some apps paste only one/);
    assert.deepEqual(events, ['item', 'write', 'encoded']);
  } finally { restoreNavigator(); restoreItem(); }
});

test('unsupported mixed clipboard and arbitrary attachments fail without silently copying a subset', async () => {
  const writes = [];
  const clipboard = { writeText: async text => writes.push(text), writeImage: async image => writes.push(image) };
  const port = createWebPromptContext(clipboard);
  const attachment = { id: 'png', kind: 'attachment', name: 'view.png', mimeType: 'image/png', content: new Blob(['png'], { type: 'image/png' }) };
  assert.equal((await port.deliver(context('mixed-unsupported', [reference, attachment]))).status, 'failed');
  assert.equal((await port.deliver(context('binary', [reference, { ...attachment, mimeType: 'application/zip' }]))).status, 'failed');
  assert.deepEqual(writes, []);
});

test('permission or encoder failure returns failed rather than copied', async () => {
  let attempts = 0;
  const port = createWebPromptContext({ writeText: async () => { if (!attempts++) throw new Error('Permission denied'); } });
  assert.deepEqual(await port.deliver(context('denied', [reference])), { status: 'failed', message: 'Permission denied' });
  assert.deepEqual(await port.deliver(context('denied', [reference])), { status: 'copied', partIds: ['ref'] });
  assert.equal(attempts, 2);
});


test('viewport PNG copy uses the guarded local endpoint without browser clipboard permission', async () => {
  const calls = [];
  const restore = replaceGlobal('fetch', async (...args) => { calls.push(args); return {ok:true}; });
  try {
    const png = new Blob(['png'], {type:'image/png'});
    await browserClipboard.writeImage(Promise.resolve(png));
    assert.equal(calls[0][0], '/api/v1/local/clipboard');
    assert.equal(calls[0][1].headers['x-cad-viewer'], '1');
    assert.equal(calls[0][1].body, png);
  } finally { restore(); }
});


test('model links share one signed base per document, encode selectors once, and do not look up unrelated files', async () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const another = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ac';
  const modelRef = (path, selectors) => ({ ...reference, reference: { resource: { kind: 'cad-model', path }, target: { kind: 'cad-selector', selectors } } });
  const calls = [];
  const restoreFetch = replaceGlobal('fetch', async (url, options) => {
    calls.push([url, options]);
    return { ok: true, json: async () => ({ link: 'signed+token' }) };
  });
  const restoreWindow = replaceGlobal('window', { location: { origin: 'http://127.0.0.1:3245' } });
  try {
    assert.deepEqual(await referenceLinks(context('none', [reference])), []);
    assert.equal(calls.length, 0);
    const refs = ['Upper plate (Ø40)', 'inlet/"M3/M4 screw".2'];
    const rows = await referenceLinks(context('links', [modelRef(id, refs), modelRef(id, [refs[0]]), modelRef(another, ['spring']), reference]));
    assert.deepEqual(calls, [['/api/v1/local/link', { cache: 'no-store' }]]);
    assert.deepEqual(rows, [
      'view: http://127.0.0.1:3245/' + id + '?token=signed%2Btoken',
      refs[0] + ' -> #select=Upper%20plate%20%28%C3%9840%29',
      refs[1] + ' -> #select=inlet%2F%22M3%2FM4%20screw%22.2',
      'view: http://127.0.0.1:3245/' + another + '?token=signed%2Btoken',
      'spring -> #select=spring'
    ]);
  } finally { restoreWindow(); restoreFetch(); }
});
