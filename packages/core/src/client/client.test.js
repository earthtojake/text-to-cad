import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { createCadClient, isMissingFileError } from './client.js';

function json(value) { return { ok: true, json: async () => value }; }
// A file's envelope as `GET /api/v1/documents?path=` answers it (the API's), its catalog row inside.
function docs(entries) { return json({ documents: entries.map(entry => ({ id: entry.id, entry, revision: entry.hash ?? '' })) }); }
// A document the engine does not hold, as `GET /api/v1/documents/<id>` refuses it.
function missing(error) {
  return { ok: false, status: 404, statusText: 'Not Found', json: async () => ({ error, hint: 'run the model\'s script again, or open the file from where it is now' }) };
}
function deferred() { let resolve; const promise = new Promise((r) => { resolve = r; }); return { promise, resolve }; }

test('Background saves rapid choices in order and a fresh viewer reads the last choice', async (t) => {
  const firstWrite = deferred();
  const saved = deferred();
  const writes = [];
  let mode = 'light';
  const fetch = async (_url, options) => {
    if (options.method === 'PUT') {
      const next = JSON.parse(options.body).background.mode;
      writes.push(next);
      if (next === 'dark') await firstWrite.promise;
      mode = next;
      if (next === 'light') saved.resolve();
    }
    return json({ background: { mode } });
  };
  const open = () => {
    const client = createCadClient({ fetch });
    t.after(() => client.dispose());
    return client.background;
  };
  const tab = open();
  assert.equal(tab.getSnapshot(), 'system', 'System, the default, until the server answers');
  tab.update('dark');
  tab.update('light');
  assert.equal(tab.getSnapshot(), 'light');
  firstWrite.resolve();
  await saved.promise;
  assert.deepEqual(writes, ['dark', 'light']);
  const reopened = open();
  const loaded = deferred();
  const stop = reopened.subscribe(() => loaded.resolve(reopened.getSnapshot()));
  t.after(stop);
  assert.equal(await loaded.promise, 'light');
});

test('Background and Navigation are read together: one request as a page opens, one more as the person comes back to it', async (t) => {
  const calls = [];
  let kept = { background: { mode: 'dark' }, navigation: { gizmo: 'cube' } };
  const focus = new EventTarget();
  const page = globalThis.window;
  globalThis.window = focus;
  t.after(() => { globalThis.window = page; });
  const client = createCadClient({ fetch: async (_url, options = {}) => {
    calls.push(options.method || 'GET');
    return json(kept);
  } });
  t.after(() => client.dispose());
  const seen = (setting, want) => new Promise((resolve) => {
    if (setting.getSnapshot() === want) return resolve();
    const stop = setting.subscribe(() => { if (setting.getSnapshot() === want) { stop(); resolve(); } });
  });
  t.after(client.background.subscribe(() => {}));
  t.after(client.navigation.subscribe(() => {}));
  await Promise.all([seen(client.background, 'dark'), seen(client.navigation, 'cube')]);
  assert.deepEqual(calls, ['GET'], 'one read for both');
  // Another view changed both; this page hears of it when the person comes back to it, in one read again.
  kept = { background: { mode: 'system' }, navigation: { gizmo: 'axes' } };
  focus.dispatchEvent(new Event('focus'));
  await Promise.all([seen(client.background, 'system'), seen(client.navigation, 'axes')]);
  assert.deepEqual(calls, ['GET', 'GET']);
});

test('construction is inert; subscribers share one catalog request and explicit disposal aborts it', async () => {
  const response = deferred();
  const calls = [];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: (url, options) => {
    calls.push({ url, options }); return response.promise;
  } });
  assert.equal(calls.length, 0);
  let notifications = 0;
  const stopOne = client.subscribe(() => notifications++);
  const stopTwo = client.subscribe(() => notifications++);
  assert.equal(calls.length, 1);
  stopOne();
  assert.equal(calls[0].options.signal.aborted, false);
  client.dispose();
  assert.equal(calls[0].options.signal.aborted, true);
  const atDispose = notifications;
  response.resolve(docs([{ file: 'late.step' }]));
  await new Promise((r) => setImmediate(r));
  assert.equal(notifications, atDispose);
  assert.deepEqual(client.getSnapshot().entries, []);
  stopTwo();
});

test('two clients keep catalog data, cancellation and absolute assets separate', async () => {
  const calls = [];
  const fetch = async (url) => {
    calls.push(url);
    return docs([{ file: '/root/part.step', url: '/api/v1/local/files?path=/root/part.step' }]);
  };
  const a = createCadClient({ origin: 'http://one.test', fetch, pollIntervalMs: 0 });
  const b = createCadClient({ origin: 'http://two.test', fetch, pollIntervalMs: 0 });
  const [first, second] = await Promise.all([a.resolveEntry('/root/part.step'), b.resolveEntry('/root/part.step')]);
  assert.equal(first.url, 'http://one.test/api/v1/local/files?path=/root/part.step');
  assert.equal(second.url, 'http://two.test/api/v1/local/files?path=/root/part.step');
  assert.equal(new URL(calls[0]).pathname, '/api/v1/documents');
  assert.equal(new URL(calls[0]).searchParams.get('path'), '/root/part.step', 'a file is asked for by its absolute path');
  a.dispose();
  await b.refresh();
  assert.equal(calls.length, 3);
  b.dispose();
});

test('fresh server reads observe restarts and transport errors while cached consumers remain inert', async () => {
  let calls = 0;
  let identityToken = 'before-restart';
  let unavailable = false;
  const client = createCadClient({ origin: 'http://one.test', fetch: async () => {
    calls += 1;
    if (unavailable) throw new TypeError('Backend is restarting');
    return json({ identityToken, autoReload: true });
  } });
  try {
    assert.equal((await client.serverInfo()).identityToken, 'before-restart');
    identityToken = 'after-restart';
    assert.equal((await client.serverInfo()).identityToken, 'before-restart');
    assert.equal(calls, 1, 'ordinary server metadata consumers retain their cache');
    assert.equal((await client.serverInfo({ fresh: true })).identityToken, 'after-restart');
    unavailable = true;
    await assert.rejects(client.serverInfo({ fresh: true }), (error) => {
      assert.equal(error.failure.kind, 'network');
      assert.equal(error.failure.operation, 'server');
      assert.equal(error.failure.url, 'http://one.test/api/v1/server');
      return true;
    });
    assert.equal((await client.serverInfo()).identityToken, 'after-restart');
    assert.equal(calls, 3, 'a failed poll never replaces the last successful cached response');
  } finally {
    client.dispose();
  }
});

test('file-specific requests use independent AbortSignals and late replies cannot replace a newer catalog', async () => {
  const pending = [];
  const client = createCadClient({ pollIntervalMs: 0, fetch: (url, options) => {
    const work = deferred(); pending.push({ ...work, url, options }); return work.promise;
  } });
  const firstAbort = new AbortController();
  const first = client.resolveEntry('one.step', { signal: firstAbort.signal });
  const second = client.resolveEntry('two.step');
  firstAbort.abort();
  assert.equal(pending[0].options.signal.aborted, true);
  assert.equal(pending[1].options.signal.aborted, false);
  pending[1].resolve(docs([{ file: 'two.step' }]));
  assert.equal((await second).file, 'two.step');
  pending[0].resolve(docs([{ file: 'one.step' }]));
  await assert.rejects(first, { name: 'AbortError' });
  assert.equal(client.getSnapshot().entries[0].file, 'two.step');
  client.dispose();
});

test('concurrent views resolving one file both receive the newest accepted catalog entry', async () => {
  const pending = [];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: () => {
    const response = deferred(); pending.push(response); return response.promise;
  } });
  try {
    const earlier = client.resolveEntry('part.step', { signal: new AbortController().signal });
    const later = client.resolveEntry('part.step', { signal: new AbortController().signal });
    assert.equal(pending.length, 2, 'each view owns its request cancellation');
    pending[1].resolve(docs([{ file: 'part.step', hash: 'new', url: '/new-geometry' }]));
    const current = await later;
    assert.equal(current.hash, 'new');
    pending[0].resolve(docs([{ file: 'part.step', hash: 'old', url: '/old-geometry' }]));
    assert.equal(await earlier, current, 'a rejected stale response cannot escape to its waiting viewer');
    assert.equal(client.getSnapshot().entries[0], current);
    assert.equal(current.url, 'http://one.test/new-geometry');
  } finally {
    client.dispose();
  }
});

test('a file the server does not have is a missing file, said so', async (t) => {
  const client = createCadClient({ pollIntervalMs: 0, fetch: async () => docs([]) });
  t.after(() => client.dispose());
  await assert.rejects(client.resolveEntry('/gone/part.step'), (error) => {
    assert.equal(isMissingFileError(error), true);
    assert.match(error.message, /File does not exist: \/gone\/part.step/);
    return true;
  });
  assert.equal(isMissingFileError(new Error('offline')), false);
});

test('projects are read, opened by a folder and removed', async (t) => {
  const calls = [];
  const project = { id: 'p1', name: 'tag', root: '/m/tag', created: 1, opened: 2, missing: false };
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const path = new URL(url).pathname;
    calls.push([path, options.method || 'GET', options.headers?.['x-cad-viewer'] ?? null, options.body ? JSON.parse(options.body) : null]);
    if (path === '/api/v1/projects' && options.method === 'POST') return json({ project, made: false });
    if (path === '/api/v1/projects/p1' && options.method === 'DELETE') return json({ projects: [] });
    return json({ projects: [project] });
  } });
  t.after(() => client.dispose());
  assert.deepEqual(await client.projects(), [project]);
  assert.deepEqual(await client.openProject('/m/tag/sub'), { project, made: false });
  assert.deepEqual(await client.removeProject('p1'), []);
  assert.deepEqual(calls, [
    ['/api/v1/projects', 'GET', null, null], ['/api/v1/projects', 'POST', '1', { path: '/m/tag/sub' }], ['/api/v1/projects/p1', 'DELETE', '1', null],
  ]);
});

test("a project's folder is asked by its path and its words, and its rows are the library's", async (t) => {
  const listing = JSON.parse(await readFile(new URL('./__fixtures__/projectFolder.json', import.meta.url), 'utf8'));
  const search = JSON.parse(await readFile(new URL('./__fixtures__/projectSearch.json', import.meta.url), 'utf8'));
  const asked = [];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url) => {
    const { pathname, searchParams } = new URL(url);
    asked.push([pathname, Object.fromEntries(searchParams)]);
    return json(searchParams.has('q') ? search : listing);
  } });
  t.after(() => client.dispose());
  const id = listing.project.id;
  const folder = await client.projectFolder(id, { path: 'housing/v3' });
  assert.deepEqual(Object.keys(folder), ['project', 'path', 'folders', 'documents', 'truncated']);
  assert.deepEqual([folder.project, folder.path, folder.folders, folder.truncated], [listing.project, 'housing/v3', listing.folders, false]);
  // A row as the library reads it: the record's kind as `kind`, the document's as `documentKind`; the rest as answered.
  assert.deepEqual(folder.documents, listing.documents.map((row) => ({ ...row, kind: 'file', documentKind: row.kind })));
  assert.deepEqual(folder.documents.map((row) => [row.documentKind, row.opened, row.thumbnail]), [['xbf', 1764000100.0, '1764000100500'], ['step', null, null]]);
  const found = await client.projectFolder(id, { path: 'housing', q: '  plan ' });
  assert.deepEqual([found.folders, found.documents.map((row) => row.path)], [[], search.documents.map((row) => row.path)]);
  // The root, with nothing typed: neither is sent.
  await client.projectFolder(id, { path: '', q: '   ' });
  await client.projectFolder(id);
  const route = `/api/v1/projects/${id}`;
  assert.deepEqual(asked, [[route, { path: 'housing/v3' }], [route, { path: 'housing', q: 'plan' }], [route, {}], [route, {}]]);
});

test('polling reads the files on screen again, and only those', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const calls = [];
  let version = 1;
  const client = createCadClient({ fetch: async (url) => {
    const selected = new URL(url, 'http://test').searchParams.get('path');
    calls.push(selected);
    return docs(selected ? [{ file: selected, hash: `${selected}-${version}` }] : []);
  } });
  t.after(() => client.dispose());
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  const release = client.subscribe(() => {});
  await settle();
  await client.resolveEntry('/m/one.step');
  const one = client.createRenderSession({ file: '/m/one.step' });
  const two = client.createRenderSession({ file: '/m/two.step' });
  calls.length = 0;
  version = 2;
  t.mock.timers.tick(2000);
  await settle();
  assert.deepEqual(calls, ['/m/one.step', '/m/two.step']);
  assert.deepEqual(client.getSnapshot().entries.map(({ hash }) => hash), ['/m/one.step-2', '/m/two.step-2']);
  two.dispose();
  calls.length = 0;
  t.mock.timers.tick(2000);
  await settle();
  assert.deepEqual(calls, ['/m/one.step']);
  one.dispose();
  release();
});

test('catalog timeout retains the existing error and external cancellation stays separate', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const client = createCadClient({ pollIntervalMs: 0, fetch: (_url, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
  }) });
  const pending = client.refresh();
  const timeout = assert.rejects(pending, /Timed out loading CAD catalog after 10s/);
  t.mock.timers.tick(10_000);
  await timeout;
  assert.equal(client.getSnapshot().error, 'Timed out loading CAD catalog after 10s');
  const controller = new AbortController();
  const cancelled = client.refresh({ signal: controller.signal });
  controller.abort();
  await assert.rejects(cancelled, { name: 'AbortError' });
  client.dispose();
});

test('polling keeps its two-second cadence, obeys host visibility and stops with its last subscriber', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  let visible = false, count = 0;
  const client = createCadClient({ shouldPoll: () => visible, fetch: async () => { count++; return docs([]); } });
  const settle = () => new Promise((resolve) => setImmediate(resolve));
  const releaseOne = client.subscribe(() => {});
  const releaseTwo = client.subscribe(() => {});
  await settle();
  assert.equal(count, 1);
  t.mock.timers.tick(2000);
  await settle();
  assert.equal(count, 1);
  visible = true;
  releaseOne();
  t.mock.timers.tick(2000);
  await settle();
  assert.equal(count, 2);
  releaseTwo();
  t.mock.timers.tick(2000);
  await settle();
  assert.equal(count, 2);
  client.dispose();
});

// `POST /api/v1/documents` opening a file, as the server answers it: its id, its kind and where its reads are.
const opened = (kind, id = 'd1') => Response.json({ id, kind, api: `/api/v1/documents/${kind}/${id}` }, { status: 201 });

test('a drawing is its document opened once, then one plain GET of its drawing', async () => {
  const calls = [];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options) => {
    calls.push({ url, options });
    if (options.method === 'POST') return opened('dxf');
    return json({ schemaVersion: 1, bounds: [0, 0, 10, 10], layers: [], primitives: [] });
  } });
  const payload = await client.drawing('/drawings/plate.dxf');
  assert.equal(payload.schemaVersion, 1);
  assert.equal(new URL(calls[0].url).pathname, '/api/v1/documents');
  assert.deepEqual([calls[0].options.method, calls[0].options.headers['x-cad-viewer'], JSON.parse(calls[0].options.body)],
    ['POST', '1', { path: '/drawings/plate.dxf' }], 'the file opened by its path, a guarded change');
  assert.equal(new URL(calls[1].url).pathname, '/api/v1/documents/dxf/d1/drawing');
  assert.equal(calls[1].options.method, 'GET');
  // A GET carries no cross-site guard: this route reads and nothing else.
  assert.equal(calls[1].options.headers['x-cad-viewer'], undefined);
  // Opened once: the next read of it reads its drawing alone.
  await client.drawing('/drawings/plate.dxf');
  assert.deepEqual(calls.slice(2).map(({ url }) => new URL(url).pathname), ['/api/v1/documents/dxf/d1/drawing']);
  await assert.rejects(client.drawing(''), /Missing file/);
  client.dispose();
});

test('a plot is its board opened once, then one plain GET of its plot, and a refusal is the server’s own sentence', async () => {
  const calls = [];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options) => {
    calls.push({ url, options });
    if (options.method === 'POST') return opened('kicad_pcb');
    if (calls.length > 2) {
      return { ok: false, status: 400, statusText: 'Bad Request', json: async () => ({ error: 'broken.kicad_pcb is not a KiCad board' }) };
    }
    return json({ schemaVersion: 3, kind: 'board', unrouted: 0, sheets: [] });
  } });
  const payload = await client.plotPayload('/boards/blinky.kicad_pcb');
  assert.equal(payload.kind, 'board');
  assert.deepEqual([new URL(calls[0].url).pathname, JSON.parse(calls[0].options.body)], ['/api/v1/documents', { path: '/boards/blinky.kicad_pcb' }]);
  assert.equal(new URL(calls[1].url).pathname, '/api/v1/documents/kicad_pcb/d1/plot');
  assert.equal(calls[1].options.method, 'GET');
  assert.equal(calls[1].options.headers['x-cad-viewer'], undefined);
  await assert.rejects(client.plotPayload('/boards/blinky.kicad_pcb'), (error) => {
    assert.equal(error.failure.kind, 'http');
    assert.equal(error.failure.status, 400);
    assert.equal(error.failure.operation, 'plotting');
    assert.equal(error.failure.detail, 'broken.kicad_pcb is not a KiCad board');
    return true;
  });
  await assert.rejects(client.plotPayload(''), /Missing file/);
  client.dispose();
});

test('a drawing still rendering is asked for again after the server\'s retryMs, until its payload comes back', async () => {
  const replies = [{ state: 'drawing', retryMs: 0 }, { state: 'drawing', retryMs: 0 }, { schemaVersion: 2, primitives: [] }];
  let asked = 0;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (_url, options) => {
    if (options.method === 'POST') return opened('dxf');
    asked += 1;
    return Response.json(replies.shift(), { status: asked < 3 ? 202 : 200 });
  } });
  assert.deepEqual(await client.drawing('/m/sheet.dxf'), { schemaVersion: 2, primitives: [] });
  assert.equal(asked, 3);
  // The wait for the next ask ends with its owner.
  const controller = new AbortController();
  const waiting = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (_url, options) => {
    if (options.method === 'POST') return opened('dxf');
    queueMicrotask(() => controller.abort());
    return Response.json({ state: 'drawing', retryMs: 60_000 }, { status: 202 });
  } });
  await assert.rejects(waiting.drawing('/m/sheet.dxf', { signal: controller.signal }), { name: 'AbortError' });
  client.dispose();
  waiting.dispose();
});

test('a board KiCad is still refilling and plotting is asked for again after the server\'s retryMs', async () => {
  const replies = [{ state: 'plotting', retryMs: 0 }, { schemaVersion: 4, kind: 'board', pours: { refilled: true } }];
  let asked = 0;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (_url, options) => {
    if (options.method === 'POST') return opened('kicad_pcb');
    asked += 1;
    return Response.json(replies.shift(), { status: asked < 2 ? 202 : 200 });
  } });
  assert.deepEqual(await client.plotPayload('/b/blinky.kicad_pcb'), { schemaVersion: 4, kind: 'board', pours: { refilled: true } });
  assert.equal(asked, 2);
  client.dispose();
});

test('an engine document is read through this server, with the client\'s fetch, once the engine holds it, its import heard meanwhile', async () => {
  // The engine's progress event of the import (`cad/engine/progress.py`), handed on as it came.
  const importing = { kind: 'import', stage: 'collect', job: 'a.step', outputs: [], detail: '', done: 120, total: 628, elapsedMs: 3100 };
  const api = '/api/v1/documents/step/abc123';
  const replies = [{ id: 'abc123', kind: 'step', api, state: 'reading', retryMs: 0 },
    { id: 'abc123', kind: 'step', api, state: 'reading', retryMs: 0, building: importing }, { id: 'abc123', kind: 'step', api }];
  const asked = [];
  const fetch = async (url, options = {}) => {
    const address = new URL(url);
    if (address.pathname === '/viewcore/manifest.json') {
      return Response.json({ modules: { lean: { wasm: 'viewcore.wasm', sha256: 'ab'.repeat(32) }, step: { wasm: 'viewcore-step.wasm', sha256: 'cd'.repeat(32) } } });
    }
    if (address.pathname.startsWith('/viewcore/')) return new Response(`module ${address.pathname}`);
    asked.push([address.pathname, options.method || 'GET', options.body ? JSON.parse(options.body) : null]);
    const path = address.searchParams.get('path');
    return path ? Response.json({ documents: [{ id: 'x', held: path === '/m/a.step' }] })
      : Response.json(replies.shift(), { status: replies.length ? 202 : 201 });
  };
  const client = createCadClient({ origin: 'http://cad.invalid', pollIntervalMs: 0, fetch });
  const heard = [];
  const served = await client.engineDocument('/m/a.step', { onProgress: frame => heard.push(frame) });
  // Read under the client's origin and with its fetch: the CAD app's travels over its tunnel. Its `.xbf` is read
  // by the client's view core, whose module is beside the page under the same origin.
  const { core, read, next, ...where } = served;
  assert.deepEqual(where, { doc: 'abc123', kind: 'step', name: 'a' });
  assert.deepEqual([typeof read, typeof next], ['function', 'function'], 'its bytes and its next version, the engine\'s');
  // Named by the bytes it fetched (never by what the manifest says of them): the step module's, by the client's fetch.
  const stepModule = Buffer.from(await crypto.subtle.digest('SHA-256', new TextEncoder().encode('module /viewcore/viewcore-step.wasm'))).toString('hex');
  assert.equal(await core.id(), stepModule, "a STEP's core is the step module's, its manifest read with the client's fetch under its origin");
  assert.deepEqual(asked, Array(3).fill(['/api/v1/documents', 'POST', { path: '/m/a.step' }]), 'asked again while the engine reads it');
  replies.push({ id: 'abc123', kind: 'step', api, name: 'a.b' });
  const named = await client.engineDocument('/m/a.step');
  assert.equal(named.core, core, 'one core for every document of a client');
  assert.equal(named.name, 'a.b', "the engine's name for it, where its open answer says one");
  asked.length = 0;
  // Each 202 that carries the import's frame hands it on; one with none says nothing.
  assert.deepEqual(heard, [importing]);
  assert.equal(await client.engineHolds('/m/a.step'), true);
  assert.equal(await client.engineHolds('/m/b.step'), false);
  await assert.rejects(client.engineDocument(''), /Missing file/);
  client.dispose();
});

test('an open the server stays silent on fails after its 10 s, as every read does', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  // A wedged engine: the open is sent and never answered, until the client gives up on it.
  const wedged = (_url, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  });
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: wedged });
  t.after(() => client.dispose());
  for (const open of [() => client.engineDocument('/m/a.step'), () => client.drawing('/m/sheet.dxf')]) {
    const failed = assert.rejects(open(), (error) => {
      assert.equal(error.failure.kind, 'timeout');
      assert.equal(error.failure.method, 'POST');
      assert.match(error.failure.detail, /did not respond within 10 seconds/);
      return true;
    });
    await new Promise((resolve) => setImmediate(resolve));
    t.mock.timers.tick(10_000);
    await failed;
  }
});

test('a drawing refused by the server raises the classified failure an alert is built from', async () => {
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (_url, options) => (options.method === 'POST'
    ? opened('dxf') : { ok: false, status: 400, statusText: 'Bad Request',
      json: async () => ({ error: 'plate.dxf is not a readable DXF document.', hint: 'fix the request as the error says' }) }) });
  await assert.rejects(client.drawing('/m/plate.dxf'), (error) => {
    assert.equal(error.name, 'ViewerRequestError');
    assert.equal(error.failure.kind, 'http');
    assert.equal(error.failure.status, 400);
    assert.equal(error.failure.operation, 'drawing');
    assert.equal(error.failure.detail, 'plate.dxf is not a readable DXF document.');
    return true;
  });
  client.dispose();
});

test('a change to a document the engine holds no more is the library as it now is, never a failure; any other refusal is told', async (t) => {
  const calls = [];
  const row = { id: 'd2', path: '/models/kept.step', kind: 'step', record: 'file' };
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const body = options.body ? JSON.parse(options.body) : null;
    calls.push([options.method || 'GET', body?.action ?? null]);
    if (options.method !== 'PATCH') return Response.json({ documents: [row] });
    // The file is gone: the engine holds no document by that name.
    if (body.path === '/models/gone.step') return Response.json({ error: 'no document 4f0c is held' }, { status: 400 });
    return Response.json({ error: 'unknown action' }, { status: 400 });
  } });
  t.after(() => client.dispose());
  const listed = [{ ...row, kind: 'file', documentKind: 'step' }];
  for (const action of ['pin', 'open', 'thumbnail']) assert.deepEqual(await client.changeRecents({ action, path: '/models/gone.step' }), listed, action);
  assert.deepEqual(calls, [['PATCH', 'pin'], ['GET', null], ['PATCH', 'open'], ['GET', null], ['PATCH', 'thumbnail'], ['GET', null]]);
  await assert.rejects(client.changeRecents({ action: 'spin', path: '/models/kept.step' }), /unknown action/);
});

test('Open in reads a document\'s files and their apps by its id, and opens one with the guarded POST', async (t) => {
  const calls = [];
  const answer = { targets: [{ target: 'source', kind: 'script', name: 'bracket.py', present: true, apps: [{ id: 'vscode', name: 'Visual Studio Code' }] }], fileManager: 'finder' };
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const parsed = new URL(url);
    calls.push([parsed.pathname + parsed.search, options.method || 'GET', options.headers?.['x-cad-viewer'] ?? null, options.body ? JSON.parse(options.body) : null]);
    if (parsed.pathname === '/api/v1/local/open-in') return Response.json(answer);
    if (options.body?.includes('refused')) return Response.json({ error: 'cad does not open .sh files.', hint: 'Show it in the file manager instead.' }, { status: 400 });
    if (options.body?.includes('unstarted')) return Response.json({ error: 'the app could not be started: xdg-open is not installed', hint: 'open the file from the file manager instead' }, { status: 500 });
    return options.body?.includes('gone') ? Response.json({ error: 'That file is not there.' }, { status: 404 }) : new Response(null, { status: 204 });
  } });
  t.after(() => client.dispose());
  assert.deepEqual(await client.openInApps('d1'), answer);
  await client.openIn('d1', 'source', 'vscode');
  await client.openIn('d1', 'export:step', 'default');
  await assert.rejects(client.openIn('gone', 'source', 'default'), /not there/);
  // A refusal says what the server says, and what it says to do about it.
  await assert.rejects(client.openIn('refused', 'source', 'default'), { message: 'cad does not open .sh files. Show it in the file manager instead.' });
  await assert.rejects(client.openIn('unstarted', 'source', 'default'), { message: 'the app could not be started: xdg-open is not installed; open the file from the file manager instead' });
  assert.deepEqual(calls, [
    ['/api/v1/local/open-in?id=d1', 'GET', null, null],
    ['/api/v1/local/open', 'POST', '1', { id: 'd1', target: 'source', app: 'vscode' }],
    ['/api/v1/local/open', 'POST', '1', { id: 'd1', target: 'export:step', app: 'default' }],
    ['/api/v1/local/open', 'POST', '1', { id: 'gone', target: 'source', app: 'default' }],
    ['/api/v1/local/open', 'POST', '1', { id: 'refused', target: 'source', app: 'default' }],
    ['/api/v1/local/open', 'POST', '1', { id: 'unstarted', target: 'source', app: 'default' }],
  ]);
});

test('the person\'s settings are read once by all that read them, until one changes or the person comes back to the page', async (t) => {
  const page = new EventTarget();
  const before = globalThis.window;
  globalThis.window = page;
  t.after(() => { if (before === undefined) delete globalThis.window; else globalThis.window = before; });
  const reads = [];
  let fails = false;
  let telemetry = { share: true };
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    if (fails) return Response.json({ error: 'no' }, { status: 500 });
    reads.push(options.method || 'GET');
    if (options.body) telemetry = JSON.parse(options.body).telemetry;
    return Response.json({ language: { locale: 'fr' }, telemetry, whats_new: { seen: [], release: '0.11' } });
  } });
  t.after(() => client.dispose());
  const everyReader = () => Promise.all([client.language(), client.consent(), client.whatsNew()]);
  // A page's load: every reader at once, and one that reads after the answer (the page's first paint read the language).
  assert.deepEqual((await everyReader()).map((answer) => Object.keys(answer)[0]), ['locale', 'share', 'seen']);
  await client.language();
  assert.deepEqual(reads, ['GET']);
  // The person comes back: the readers read again, and share the one read.
  page.dispatchEvent(new Event('focus'));
  await everyReader();
  assert.deepEqual(reads, ['GET', 'GET']);
  // A change: what comes after reads what it wrote.
  await client.consent(false);
  assert.deepEqual(await client.consent(), { share: false });
  assert.deepEqual(reads, ['GET', 'GET', 'PUT', 'GET']);
  // A read that failed is not kept.
  page.dispatchEvent(new Event('focus'));
  fails = true;
  await assert.rejects(client.language());
  fails = false;
  assert.deepEqual(await client.language(), { locale: 'fr' });
  assert.deepEqual(reads, ['GET', 'GET', 'PUT', 'GET', 'GET']);
  client.dispose();
  page.dispatchEvent(new Event('focus'));
});

test('the library, Open, Reveal and the person\'s settings are guarded requests to the viewer\'s routes, as any host reaches them', async (t) => {
  const calls = [];
  const thumbnail = new Uint8Array([0x89, 0x50, 0x4e, 0x47]);
  // The one chooser of either's answers, in turn: a folder, a cancel, a file.
  const either = [{ path: '/models/arm', folder: true }, { cancelled: true }, { path: '/models/picked.step', folder: false }];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const path = new URL(url).pathname;
    calls.push([path, options.method || 'GET', options.headers?.['x-cad-viewer'] ?? null, options.body ? JSON.parse(options.body) : null]);
    if (path.endsWith('/thumbnail')) return new Response(path.includes('/d1/') ? thumbnail : null, { status: path.includes('/d1/') ? 200 : 404 });
    if (path === '/api/v1/local/reveal') return options.body.includes('gone') ? Response.json({ error: 'That file is no longer there.' }, { status: 404 }) : new Response(null, { status: 204 });
    if (path === '/api/v1/local/pick') return Response.json(JSON.parse(options.body).any ? either.shift() : { path: '/models/picked.step' });
    if (path === '/api/v1/local/link') return Response.json({ link: '1700000000.mac', expires: 1700000000 });
    if (path === '/api/v1/documents') return Response.json({ documents: [{ id: 'd1', path: '/models/a.step', kind: 'step', record: 'file', size: 2048 }] });
    if (path === '/api/v1/settings') return Response.json({ language: { locale: null }, telemetry: { share: true } });
    return Response.json({ path });
  } });
  t.after(() => client.dispose());
  // A row as the library reads it: its record's kind is the library's, its document's beside it, its size on disk kept.
  const row = { id: 'd1', path: '/models/a.step', kind: 'file', record: 'file', documentKind: 'step', size: 2048 };
  assert.deepEqual(await client.recents(), [row]);
  assert.deepEqual(await client.changeRecents({ action: 'open', path: '/models/a.step' }), [row]);
  await client.keepThumbnail(new Blob([thumbnail], { type: 'image/png' }), '/models/a.step');
  // A picture, by its document's id, versioned by the picture's name: its one picture, in either theme.
  assert.equal(client.thumbnailUrl({ id: 'd1', thumbnail: 'a.png' }), 'http://one.test/api/v1/documents/d1/thumbnail?v=a.png');
  assert.equal(await client.thumbnail({ id: 'd1', thumbnail: 'a.png' }), 'data:image/png;base64,iVBORw==');
  assert.equal(await client.thumbnail({ id: 'd2', thumbnail: 'none.png' }), null);
  assert.equal(await client.pick(), '/models/picked.step');
  assert.equal(await client.pick({ folder: true, start: '/models' }), '/models/picked.step');
  // The one chooser of a file or a folder (a Mac's): whichever was chosen, and whether it is a folder; null for a cancel.
  assert.deepEqual([await client.pick({ any: true }), await client.pick({ any: true }), await client.pick({ any: true })],
    [{ path: '/models/arm', folder: true }, null, { path: '/models/picked.step', folder: false }]);
  await client.reveal('/models/a.step');
  await assert.rejects(client.reveal('/models/gone.step'), /no longer there/);
  assert.deepEqual(await client.consent(), { share: true }, 'the settings\' telemetry');
  await client.consent(true);
  await client.consent(false);
  assert.equal(client.features, undefined);
  assert.deepEqual(await client.language(), { locale: null }, 'the settings\' language');
  await client.language('zh-CN');
  await client.language(null);
  t.after(client.navigation.subscribe(() => {}));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(client.navigation.getSnapshot(), 'axes', 'a server that keeps no navigation: the axis balls');
  client.navigation.update('cube');
  assert.equal(client.navigation.getSnapshot(), 'cube', 'a choice shows at once');
  await new Promise((resolve) => setImmediate(resolve));
  t.after(client.grid.subscribe(() => {}));
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(client.grid.getSnapshot(), true, 'a server that keeps no grid: the grid shown');
  client.grid.update(false);
  assert.equal(client.grid.getSnapshot(), false, 'a choice shows at once');
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(await client.link(), { link: '1700000000.mac', expires: 1700000000 }, 'a fresh link for the address');
  client.reportActivity({ touched: true });
  await new Promise((resolve) => setImmediate(resolve));
  // Every change carries the header no page from another site can send; a read sends none.
  assert.deepEqual(calls, [
    ['/api/v1/documents', 'GET', null, null],
    ['/api/v1/documents', 'PATCH', '1', { action: 'open', path: '/models/a.step' }],
    ['/api/v1/documents', 'PATCH', '1', { action: 'thumbnail', path: '/models/a.step', png: 'iVBORw==' }],
    ['/api/v1/documents/d1/thumbnail', 'GET', null, null], ['/api/v1/documents/d2/thumbnail', 'GET', null, null],
    ['/api/v1/local/pick', 'POST', '1', {}], ['/api/v1/local/pick', 'POST', '1', { folder: true, start: '/models' }],
    ...[0, 1, 2].map(() => ['/api/v1/local/pick', 'POST', '1', { any: true }]),
    ['/api/v1/local/reveal', 'POST', '1', { path: '/models/a.step' }], ['/api/v1/local/reveal', 'POST', '1', { path: '/models/gone.step' }],
    ['/api/v1/settings', 'GET', null, null],
    ['/api/v1/settings', 'PUT', '1', { telemetry: { share: true } }], ['/api/v1/settings', 'PUT', '1', { telemetry: { share: false } }],
    ['/api/v1/settings', 'GET', null, null],
    ['/api/v1/settings', 'PUT', '1', { language: { locale: 'zh-CN' } }], ['/api/v1/settings', 'PUT', '1', { language: { locale: null } }],
    ['/api/v1/settings', 'GET', null, null], ['/api/v1/settings', 'PUT', '1', { navigation: { gizmo: 'cube' } }],
    ['/api/v1/settings', 'GET', null, null], ['/api/v1/settings', 'PUT', '1', { grid: { show: false } }],
    ['/api/v1/local/link', 'GET', null, null],
    ['/api/v1/local/activity', 'POST', '1', { touched: true }],
  ]);
});

test('rows join by their document id: a symlinked file asked for by both its paths is one row', async () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const calls = [];
  // The server answers either spelling with the one document: its id, and the path it read.
  const fetch = async (url) => {
    calls.push(String(url));
    const params = new URL(String(url)).searchParams;
    const entry = { id, file: params.get('path') || '/real/a.step', hash: 'one' };
    return params.has('path') ? docs([entry]) : json({ id, entry, revision: 'one' });
  };
  const client = createCadClient({ origin: 'http://one.test', fetch, pollIntervalMs: 0 });
  const viaLink = await client.resolveEntry('/link/a.step');
  const viaTarget = await client.resolveEntry('/real/a.step');
  const viaId = await client.resolveEntry(id);
  assert.equal(client.getSnapshot().entries.length, 1, 'one document, one row');
  assert.deepEqual([viaLink.id, viaTarget.id, viaId.id], [id, id, id]);
  assert.equal(client.entryOf('/link/a.step')?.id, id);
  assert.equal(new URL(calls.at(-1)).pathname, '/api/v1/documents', 'a row the catalog has is not asked for again by its id');
  client.dispose();
});

test('an id the engine does not hold is missing, in the engine\'s words', async () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const calls = [];
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url) => {
    calls.push(String(url));
    return missing(`no document ${id} is held`);
  } });
  const failure = await client.resolveEntry(id).catch((error) => error);
  assert.equal(isMissingFileError(failure), true);
  assert.equal(failure.message, `no document ${id} is held`);
  assert.equal(new URL(calls[0]).pathname, `/api/v1/documents/${id}`, 'a document id is asked for by id: its envelope');
  client.dispose();
});

test("a model's row carries the script that builds it and whether it is on disk now; a file's row, its own presence", async () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  let present = true;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url) => (String(url).includes(id)
    ? json({ id, kind: 'xbf', source: { type: 'script', path: '/m/parts.py', function: 'cube', present }, entry: { id, file: id, name: 'cube', sourcePath: null }, revision: 'r1' })
    : json({ documents: [{ id: 'f', kind: 'step', source: { type: 'file', path: '/m/a.step', present: true }, entry: { id: 'f', file: '/m/a.step' }, revision: 'r2' }] })) });
  const model = await client.resolveEntry(id);
  assert.deepEqual([model.script, model.sourcePresent], ['/m/parts.py', true]);
  const file = await client.resolveEntry('/m/a.step');
  assert.deepEqual([file.script, file.sourcePresent], [undefined, true]);
  present = false;  // a script moved or deleted since, or never on disk: still named, and said to be gone
  await client.refresh({ file: id });
  assert.deepEqual([client.entryOf(id).script, client.entryOf(id).sourcePresent], ['/m/parts.py', false]);
  client.dispose();
});

test('an id deleted while it is on screen leaves the catalog: asked again, it is missing', async () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  let held = true;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async () => (held
    ? json({ id, kind: 'xbf', entry: { id, file: id, name: 'cube', sourcePath: null }, revision: 'r1' })
    : missing(`no document ${id} is held`)) });
  assert.equal((await client.resolveEntry(id)).id, id);
  held = false;  // its file deleted
  await client.refresh({ file: id });
  assert.equal(client.entryOf(id), null, 'its row is gone');
  const failure = await client.resolveEntry(id).catch((error) => error);
  assert.deepEqual([isMissingFileError(failure), failure.message], [true, `no document ${id} is held`]);
  client.dispose();
});

test('a file deleted or moved while it is on screen leaves the catalog, asked by its path or its id, and is missing by its path', async () => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ac';
  let there = true;
  const entry = { id, file: '/m/part.stl', name: 'part.stl' };
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url) => {
    const asked = new URL(url);
    if (asked.searchParams.has('path')) return json({ documents: there ? [{ id, kind: 'stl', entry, revision: 'r1' }] : [] });
    // The server names the file an id was, where it knows it.
    return there ? json({ id, kind: 'stl', entry, revision: 'r1' }) : Response.json({ error: `no document ${id} is held`, hint: '', path: '/m/part.stl' }, { status: 404 });
  } });
  assert.equal((await client.resolveEntry(id)).id, id);
  await client.refresh({ file: '/m/part.stl' });
  there = false;
  // Read again by its path, as a view reading a file is: no document there, so its row goes.
  await client.refresh({ file: '/m/part.stl' });
  assert.deepEqual([client.entryOf(id), client.entryOf('/m/part.stl')], [null, null], 'its row is gone');
  const byPath = await client.resolveEntry('/m/part.stl').catch((error) => error);
  assert.deepEqual([isMissingFileError(byPath), byPath.path], [true, '/m/part.stl']);
  const byId = await client.resolveEntry(id).catch((error) => error);
  assert.deepEqual([isMissingFileError(byId), byId.path], [true, '/m/part.stl']);
  // An id nothing named: missing, with no path.
  const unknown = await createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async () => missing('no document is held') })
    .resolveEntry('6f1c2a4e-1b2c-5d3e-8f4a-0123456789ad').catch((error) => error);
  assert.deepEqual([isMissingFileError(unknown), unknown.path], [true, '']);
  // Back where it was: its row again.
  there = true;
  await client.refresh({ file: id });
  assert.equal(client.entryOf(id)?.id, id);
  client.dispose();
});

test("a model's parameters are saved by one guarded POST of names and numbers, and a refusal carries the engine's code", async (t) => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const calls = [];
  const saved = { id, written: [{ name: 'wall', from: 2, to: 2.5, file: '/m/bracket.py', line: 7 }], rebuilt: [id] };
  let refusal = null;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const parsed = new URL(url);
    calls.push([parsed.pathname + parsed.search, options.method || 'GET', options.headers?.['x-cad-viewer'] ?? null, options.headers?.['content-type'] ?? null,
      options.body ? JSON.parse(options.body) : null]);
    return refusal ? Response.json(refusal, { status: 409 }) : Response.json(saved);
  } });
  t.after(() => client.dispose());
  assert.deepEqual(await client.setModelParameters(id, { wall: 2.5, holes: 8 }), saved);
  assert.deepEqual(calls, [[`/api/v1/documents/xbf/${id}/parameters`, 'POST', '1', 'application/json', { values: { wall: 2.5, holes: 8 } }]]);
  // A refusal is the engine's own sentence, with its code, its hint and (a parameter that cannot be written) its reason.
  refusal = { error: 'bracket.py changed since it last ran', hint: 'run the script first', code: 'script_changed' };
  const changed = await client.setModelParameters(id, { wall: 3 }).catch(error => error);
  assert.deepEqual([changed.message, changed.code, changed.hint, 'reason' in changed], ['bracket.py changed since it last ran', 'script_changed', 'run the script first', false]);
  refusal = { error: 'pitch is declared in lib/spec.py', hint: 'change it there', code: 'not_writable', reason: 'shared' };
  assert.equal((await client.setModelParameters(id, { pitch: 45 }).catch(error => error)).reason, 'shared');
  // A failure that is no refusal of the engine's (no code) is raised as every request's is.
  refusal = { error: 'Internal server error' };
  const failed = await client.setModelParameters(id, { wall: 3 }).catch(error => error);
  assert.deepEqual([failed.name, failed.code, failed.failure.status], ['ViewerRequestError', undefined, 409]);
  // Never a path, never text, never nothing: refused here, and no request is made.
  const sent = calls.length;
  await assert.rejects(client.setModelParameters('/m/bracket.py', { wall: 3 }), /document id/);
  for (const values of [{ wall: '3' }, { wall: NaN }, { wall: null }, {}, null, [3]]) await assert.rejects(client.setModelParameters(id, values), /finite number/);
  assert.equal(calls.length, sent);
});

test("a model's preview is one guarded POST of names, numbers and the page's token, answered with where its geometry is read", async (t) => {
  const id = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
  const held = `${id}~preview-0123456789abcdef`;
  const calls = [];
  let answer = { id, preview: { id: held, version: '0123456789abcdef', basis: 'v1', values: { wall: 3 }, seconds: 0.2, memo: { hits: 4, misses: 1 } } };
  let refusal = null;
  const client = createCadClient({ origin: 'http://one.test', pollIntervalMs: 0, fetch: async (url, options = {}) => {
    const parsed = new URL(url);
    calls.push([parsed.pathname, options.method || 'GET', options.headers?.['x-cad-viewer'] ?? null, options.body ? JSON.parse(options.body) : null]);
    return refusal ? Response.json(refusal, { status: 409 }) : Response.json(answer);
  } });
  t.after(() => client.dispose());
  const shown = await client.previewModelParameters(id, { wall: 3 }, { page: 'page-1' });
  assert.deepEqual(calls, [[`/api/v1/documents/xbf/${id}/preview`, 'POST', '1', { values: { wall: 3 }, page: 'page-1' }]]);
  assert.equal(shown.preview.version, '0123456789abcdef');
  // Its bytes, read as a document's are, at the preview's own id.
  calls.length = 0;
  await shown.preview.read();
  assert.deepEqual(calls, [[`/api/v1/documents/xbf/${encodeURIComponent(held)}/source`, 'GET', null, null]], 'read as a document is');
  // The document's own values (`{}` too: Reset) let the page's previews go; a request a newer one replaced is said so.
  answer = { id, preview: null };
  assert.deepEqual(await client.previewModelParameters(id, {}, { page: 'page-1' }), { id, preview: null });
  answer = { id, superseded: true };
  assert.deepEqual(await client.previewModelParameters(id, { wall: 4 }, { page: 'page-1' }), { id, superseded: true });
  refusal = { error: 'bracket does not build at these values: ValueError: too thick', hint: 'try other values', code: 'build_failed',
    detail: 'Traceback ...\nValueError: too thick' };
  const failed = await client.previewModelParameters(id, { wall: 4.8 }, { page: 'page-1' }).catch(error => error);
  assert.deepEqual([failed.code, failed.hint, failed.detail], ['build_failed', 'try other values', 'Traceback ...\nValueError: too thick']);
  const sent = calls.length;
  await assert.rejects(client.previewModelParameters(id, { wall: 3 }, {}), /page/);
  await assert.rejects(client.previewModelParameters(id, { wall: 3 }, { page: '../x' }), /page/);
  await assert.rejects(client.previewModelParameters(id, { wall: '3' }, { page: 'p' }), /finite number/);
  await assert.rejects(client.previewModelParameters('/m/bracket.py', { wall: 3 }, { page: 'p' }), /document id/);
  assert.equal(calls.length, sent);
});
