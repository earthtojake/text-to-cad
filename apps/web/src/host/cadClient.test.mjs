import assert from 'node:assert/strict';
import test from 'node:test';
import { createWebEngine } from './cadClient.js';

test('the page asks its engine at the root, whichever document path it is at: its description, then its documents and its home', async () => {
  const calls = [];
  const engine = createWebEngine({ document: { visibilityState: 'visible' }, WebSocket: null,
    fetch: async url => { calls.push(String(url)); return Response.json(String(url).startsWith('/api/server')
      ? { instance: 'a', features: { computer: { pick: true } } } : { place: 'recents', rows: [], recent: [], projects: [], revision: 'r' }); },
  });
  assert.equal(engine.client.origin, '');
  const server = await engine.workspace.engine.read();
  assert.equal(server.features.computer.pick, true);
  assert.equal(typeof engine.workspace.computer.pick, 'function', 'the workspace is what the engine said it is');
  await engine.workspace.home('recents');
  assert.deepEqual(calls, ['/api/server', '/api/home?place=recents']);
  engine.dispose();
});

test("a document the page shows is followed through the tab's one socket, closed while the page is hidden and opened again with its cursor when it is shown", async () => {
  const listeners = new Set();
  const page = { visibilityState: 'visible', addEventListener: (_name, listener) => listeners.add(listener),
    removeEventListener: (_name, listener) => listeners.delete(listener) };
  const sockets = [];
  class Socket {
    constructor(url) { this.url = url; this.closed = false; this.readyState = 0; this.sent = []; sockets.push(this); }
    send(text) { this.sent.push(JSON.parse(text)); }
    close() { this.closed = true; this.readyState = 3; }
  }
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const { client, dispose } = createWebEngine({ document: page, WebSocket: Socket, fetch: async () => Response.json({ id, kind: 'step', name: 'a.step',
    version: 'd1', files: [{ name: 'a.step', size: 1, version: 'f1' }], exports: [], local: { path: '/m/a.step', project: null } }) });
  const document = await client.documents.open(id);
  const heard = [];
  const stop = document.watch(change => heard.push(change));
  const settle = () => new Promise(resolve => setImmediate(resolve));
  await settle();
  assert.equal(sockets.length, 1);
  assert.match(sockets[0].url, /^ws:\/\/[^/]+\/api\/events$/u);
  sockets[0].readyState = 1;
  sockets[0].onopen();
  assert.deepEqual(sockets[0].sent, [{ watch: { documents: [id], places: [] }, cursor: null }]);
  sockets[0].onmessage({ data: JSON.stringify({ events: [{ event: 'document', data: { id, version: 'd2', files: [] } }], cursor: 'c1' }) });
  assert.deepEqual(heard, [{ type: 'version', version: 'd2', files: [] }]);
  page.visibilityState = 'hidden';
  for (const listener of listeners) listener();
  await settle();
  assert.equal(sockets[0].closed, true, 'a hidden page holds no connection');
  page.visibilityState = 'visible';
  for (const listener of listeners) listener();
  await settle();
  assert.deepEqual([sockets.length, sockets[1].closed], [2, false], 'shown again: a socket');
  sockets[1].readyState = 1;
  sockets[1].onopen();
  assert.deepEqual(sockets[1].sent, [{ watch: { documents: [id], places: [] }, cursor: 'c1' }], 'told what changed since');
  stop();
  dispose();
  assert.equal(listeners.size, 0);
});
