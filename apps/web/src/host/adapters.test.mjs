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
  stdin: { contents: `export {createWebPromptContext} from './promptContext.ts';export {browserClipboard} from './clipboard.ts';`, resolveDir: fileURLToPath(new URL('.', import.meta.url)) },
  bundle: true, platform: 'node', format: 'esm', outfile: output,
});
const { createWebPromptContext, browserClipboard } = await import(pathToFileURL(output).href);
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
    assert.equal(calls[0][0], '/api/local/clipboard');
    assert.equal(calls[0][1].headers['x-cad-viewer'], '1');
    assert.equal(calls[0][1].body, png);
  } finally { restore(); }
});

test('viewport PNG copy goes onto the browser clipboard where the computer has none the viewer can reach', async () => {
  const writes = [];
  class Item { constructor(content) { this.content = content; } }
  const restoreItem = replaceGlobal('ClipboardItem', Item);
  const restoreNavigator = replaceGlobal('navigator', { clipboard: { write: async items => { writes.push(await items[0].content['image/png']); } } });
  const answers = [
    async () => ({ ok: false, status: 501, json: async () => ({ error: 'This computer has no clipboard the viewer can put a picture on.' }) }),
    async () => { throw new TypeError('Failed to fetch'); },
  ];
  try {
    for (const answer of answers) {
      const restoreFetch = replaceGlobal('fetch', answer);
      try {
        const png = new Blob(['png'], { type: 'image/png' });
        await browserClipboard.writeImage(Promise.resolve(png));
        assert.equal(writes.at(-1), png);
      } finally { restoreFetch(); }
    }
    assert.equal(writes.length, 2);
  } finally { restoreNavigator(); restoreItem(); }
});

test('a viewport PNG copy the viewer refuses for another reason says its words', async () => {
  const restoreFetch = replaceGlobal('fetch', async () => ({ ok: false, status: 400, json: async () => ({ error: 'Expected a PNG image of at most 20 MiB' }) }));
  try {
    await assert.rejects(browserClipboard.writeImage(Promise.resolve(new Blob(['png'], { type: 'image/png' }))), /Expected a PNG image/);
  } finally { restoreFetch(); }
});
