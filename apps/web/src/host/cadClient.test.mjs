import assert from 'node:assert/strict';
import test from 'node:test';
import { createWebCadClient } from './cadClient.js';

test('the web catalog poll asks nothing while the page is hidden, and reads the catalog again once it is shown', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const page = { visibilityState: 'visible' };
  let reads = 0;
  let revision = 'r1';
  const client = createWebCadClient({ document: page, fetch: async () => {
    reads += 1;
    return { ok: true, status: 200, json: async () => ({ documents: [{ entry: { file: 'part.step', hash: revision }, revision }] }) };
  } });
  t.after(() => client.dispose());
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  const tick = async (ms) => { for (let at = 0; at < ms; at += 2000) { t.mock.timers.tick(2000); await settle(); } };
  t.after(client.subscribe(() => {}));
  await settle();
  await tick(2000);
  assert.equal(reads, 2, 'a seen page reads its catalog every two seconds');
  page.visibilityState = 'hidden';
  revision = 'r2';
  await tick(10_000);
  assert.equal(reads, 2, 'a hidden page asks nothing');
  page.visibilityState = 'visible';
  await tick(2000);
  assert.equal(reads, 3);
  assert.equal(client.getSnapshot().entries[0].hash, 'r2');
});


test('a document page asks the server at its root, whichever document path it is at', async () => {
  const calls = [];
  const client = createWebCadClient({ document: { visibilityState: 'visible' },
    fetch: async url => { calls.push(String(url)); return new Response(JSON.stringify({ entries: [] })); },
  });
  assert.equal(client.origin, '');
  await client.refresh({ file: '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab' });
  assert.deepEqual(calls, ['/api/v1/documents/6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab']);
  client.dispose();
});

test("a document the page shows is followed through the tab's one stream, closed while the page is hidden and opened again when it is shown", async () => {
  const listeners = new Set();
  const page = { visibilityState: 'visible', addEventListener: (_name, listener) => listeners.add(listener),
    removeEventListener: (_name, listener) => listeners.delete(listener) };
  const streams = [];
  class Stream {
    constructor(url) { this.url = url; this.closed = false; this.listeners = new Map(); streams.push(this); }
    addEventListener(name, listener) { this.listeners.set(name, listener); }
    close() { this.closed = true; this.readyState = 2; }
  }
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const client = createWebCadClient({ document: page, EventSource: Stream, fetch: async () => Response.json({ id, kind: 'step', name: 'a.step',
    version: 'd1', files: [{ name: 'a.step', size: 1, version: 'f1' }], exports: [] }) });
  const document = await client.documents.open(id);
  const heard = [];
  const stop = document.watch(change => heard.push(change));
  const settle = () => new Promise(resolve => setImmediate(resolve));
  await settle();
  assert.deepEqual(streams.map(({ url, closed }) => [url, closed]), [[`/api/events?doc=${id}`, false]]);
  streams[0].listeners.get('document')({ data: JSON.stringify({ id, version: 'd2', files: [] }) });
  assert.deepEqual(heard, [{ type: 'version', version: 'd2' }]);
  page.visibilityState = 'hidden';
  for (const listener of listeners) listener();
  await settle();
  assert.equal(streams[0].closed, true, 'a hidden page holds no connection');
  page.visibilityState = 'visible';
  for (const listener of listeners) listener();
  await settle();
  assert.deepEqual([streams.length, streams[1].closed], [2, false], 'shown again: a stream, whose first events are the state now');
  stop();
  client.dispose();
  assert.equal(listeners.size, 0);
});
