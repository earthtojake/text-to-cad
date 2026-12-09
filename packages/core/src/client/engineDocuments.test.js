// A local engine's documents: one read per document by its id or its path, its files' bytes by their listed names
// through the page's memory of them, its changes from the host's events port, its preview and its exports -- against a
// stand-in engine (a fetch) and a stand-in events port.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createEngineDocuments, DOCUMENT_MISSING, DOCUMENT_MOVED, READ_TIMEOUT_MS } from './engineDocuments.js';
import { createFileCache } from './fileCache.js';

const ID = '6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab';
const READ = Object.freeze({ id: ID, kind: 'xbf', name: 'bracket.xbf', version: 'doc-1',
  files: [{ name: 'bracket.xbf', size: 3, version: 'f-1' }], exports: ['step', 'stl', 'original'],
  local: { path: '/m/bracket.xbf', project: null } });

/** An engine at `http://one.test`: each request noted, each answered by `answer(url, options)`. */
function engine(answer) {
  const asked = [];
  const fetch = async (url, options = {}) => {
    const address = new URL(url);
    asked.push([options.method || 'GET', address.pathname + address.search, options.body ? JSON.parse(options.body) : null, options.headers?.['x-cad-viewer'] ?? null]);
    return answer(address, options);
  };
  return { asked, fetch };
}

/** An events port a test speaks through: what is subscribed, and `say(event)` to every subscriber. */
function port() {
  const subscriptions = new Set();
  return {
    subscriptions,
    subscribe(watched, onEvent) { const entry = { watched, onEvent }; subscriptions.add(entry); return () => subscriptions.delete(entry); },
    say(event, data) { for (const { onEvent } of [...subscriptions]) onEvent({ event, data }); },
  };
}

test('a document is opened by one read, by its id or its absolute path, and is its read: files, version and what the engine knows', async () => {
  const { asked, fetch } = engine(() => Response.json({ ...READ, build: { state: 'idle', progress: null, failure: null } }));
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch });
  const byId = await documents.open(ID);
  const byPath = await documents.open('C:\\models\\bracket.xbf');
  assert.deepEqual(asked.map(([method, path]) => [method, path]), [['GET', `/api/documents/${ID}`], ['GET', '/api/documents?path=C%3A%2Fmodels%2Fbracket.xbf']],
    'one read each, by the id or the path (`/`-separated) as the engine takes them');
  for (const document of [byId, byPath]) {
    assert.deepEqual([document.id, document.kind, document.name, document.version], [ID, 'xbf', 'bracket.xbf', 'doc-1']);
    assert.deepEqual(document.files, [{ name: 'bracket.xbf', size: 3, version: 'f-1' }]);
    assert.equal('build' in document, false, 'what a read says of a build is no part of the document');
    assert.deepEqual([...document.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf', 'original'], 'its exports the engine\'s');
    assert.equal(document.local.path, '/m/bracket.xbf');
    assert.equal(document.parameters, undefined, 'no live worker holds its build: no rows, no preview');
    assert.equal(document.watch, undefined, 'no events port: nothing is heard');
  }
  await assert.rejects(documents.open(''), TypeError);
});

test('a document that is not there is refused as missing, with the file it was; a silent engine fails after its 10 s', async (t) => {
  const { fetch } = engine(address => (address.searchParams.get('path')
    ? Response.json({ error: 'no CAD file at /m/gone.step', hint: 'name a file that exists' }, { status: 404 })
    : Response.json({ error: `no document ${ID} is here`, hint: 'open the file from where it is now', path: '/m/was.xbf' }, { status: 404 })));
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch });
  await assert.rejects(documents.open(ID), error => error.status === 404 && error.code === DOCUMENT_MISSING && error.path === '/m/was.xbf'
    && /is here/.test(error.message));
  await assert.rejects(documents.open('/m/gone.step'), error => error.code === DOCUMENT_MISSING && error.path === '/m/gone.step');
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const wedged = createEngineDocuments({ fetch: (_url, { signal }) => new Promise((_resolve, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  }) });
  const failed = assert.rejects(wedged.open(ID), error => error.failure?.kind === 'timeout' && /within 10 seconds/.test(error.failure.detail));
  await new Promise(resolve => setImmediate(resolve));
  t.mock.timers.tick(10_000);
  await failed;
});

test('a file is read by its listed name at its listed version, once through the cache; one that moved meanwhile is refused', async () => {
  let sent = 'f-1';
  const progress = [];
  const { asked, fetch } = engine(address => (address.pathname.endsWith('/file')
    ? new Response(new Uint8Array([1, 2, 3]), { headers: { 'x-cad-version': sent, 'content-length': '3', etag: `"${sent}"` } })
    : Response.json(READ)));
  const cache = createFileCache();
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch, cache });
  const document = await documents.open(ID);
  const bytes = await document.read('bracket.xbf', { onProgress: (done, total) => progress.push([done, total]) });
  assert.deepEqual([...bytes], [1, 2, 3]);
  assert.deepEqual(progress.at(-1), [3, 3], 'the bytes as they came, of all there are');
  assert.deepEqual(asked.at(-1).slice(0, 2), ['GET', `/api/documents/${ID}/file?name=bracket.xbf`]);
  const reads = asked.length;
  assert.deepEqual([...await document.read('bracket.xbf')], [1, 2, 3]);
  assert.equal(asked.length, reads, 'the same version again is the page\'s memory of it');
  assert.equal(await document.read('bracket.xbf'), await document.read('bracket.xbf'), 'lent: the same bytes to every reader');
  await assert.rejects(document.read('other.bin'), error => error.code === DOCUMENT_MISSING);
  // The file written again between the read and its bytes: refused, never kept under the version it is not.
  cache.clear();
  sent = 'f-2';
  await assert.rejects(document.read('bracket.xbf'), error => error.code === DOCUMENT_MOVED);
  assert.equal(cache.bytes, 0, 'nothing kept of it');
});

test("a file's refusals keep what the engine said; one gone from the listing is the document moved; a broken connection is the network's", async () => {
  let status = 403;
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch: async (url) => {
    if (!new URL(url).pathname.endsWith('/file')) return Response.json(READ);
    if (status === 0) throw new TypeError('Failed to fetch');
    return Response.json({ error: 'another program holds bracket.xbf', hint: 'close it', code: 'unreadable' }, { status });
  } });
  const document = await documents.open(ID);
  await assert.rejects(document.read('bracket.xbf'), error => error.failure.status === 403 && error.failure.payload.code === 'unreadable'
    && error.failure.operation === 'engine-document');
  status = 404;
  await assert.rejects(document.read('bracket.xbf'), error => error.code === DOCUMENT_MOVED);
  status = 0;
  await assert.rejects(document.read('bracket.xbf'), error => error.failure.kind === 'network');
});

test('a document is watched through the events port: its new versions, its going and coming back, the engine away and back, and never a build', async () => {
  const events = port();
  const documents = createEngineDocuments({ fetch: async () => Response.json(READ), events });
  const document = await documents.open(ID);
  const heard = [];
  const stop = document.watch(change => heard.push(change));
  assert.deepEqual([...events.subscriptions][0].watched, { documents: [ID] });
  events.say('document', { id: ID, version: 'doc-1', files: READ.files });
  events.say('document', { id: 'another', version: 'x' });
  events.say('document', { id: ID, version: 'doc-2', files: READ.files });
  events.say('build', { id: ID, state: 'building', progress: { kind: 'build', stage: 'run' }, failure: null });
  events.say('document', { id: ID, gone: true });
  events.say('document', { id: ID, gone: true });
  events.say('refused', { kind: 'document', name: 'another', error: 'no document another is here' });
  events.say('refused', { kind: 'document', name: ID, error: 'no document is here by that id' });
  events.say('connection', { connected: false });
  events.say('connection', { connected: true });
  events.say('document', { id: ID, version: 'doc-2', files: READ.files });
  assert.deepEqual(heard, [
    { type: 'version', version: 'doc-2', files: READ.files },
    { type: 'gone' },
    { type: 'refused', error: 'no document is here by that id' },
    { type: 'connection', connected: false },
    { type: 'connection', connected: true },
    { type: 'version', version: 'doc-2', files: READ.files },
  ], 'the version it was read at is no news, another document none of its, a build none; back at the same version after it went is');
  stop();
  assert.equal(events.subscriptions.size, 0);
});

test("a share read by an account that is not its owner has no watch: an account's service watches only its owner's", async () => {
  const { local: _local, ...shared } = READ;
  const owned = { ...shared, location: 'bracket.xbf', shared: true, link: `https://cad.example/p/${ID}` };
  let answer = owned;
  const events = port();
  const documents = createEngineDocuments({ fetch: async () => Response.json(answer), events });
  assert.equal(typeof (await documents.open(ID)).watch, 'function', "its owner's read, which carries its link: watched");
  answer = shared;
  const visited = await documents.open(ID);
  assert.equal(visited.watch, undefined, "a visitor's read, with neither its link nor a computer's knowledge of it: read once");
  assert.equal(events.subscriptions.size, 0, 'nothing asked of the events port');
});

test("a model's preview is one guarded POST of the values and the page's token, answered with a document of its own id", async () => {
  const held = `${ID}~preview-0123456789abcdef`;
  let answer = { preview: { id: held, kind: 'xbf', name: 'bracket.xbf', version: 'p-1', files: [{ name: 'bracket.xbf', size: 3, version: 'p-1' }], exports: [],
    values: { wall: 3 }, basis: 'doc-1', seconds: 0.2, memo: null } };
  let refusal = null;
  const rows = [{ name: 'wall', value: 2, kind: 'float', min: 1, max: 5, step: 0.5, unit: 'mm', writable: true, reason: null, source: 'bracket.py' }];
  const { asked, fetch } = engine((address, options) => {
    if (options.method === 'POST') return refusal ? Response.json(refusal, { status: 409 }) : Response.json(answer);
    if (address.pathname.endsWith('/file')) return new Response(new Uint8Array([9]), { headers: { 'x-cad-version': 'p-1' } });
    return Response.json({ ...READ, parameters: rows });
  });
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch, events: port() });
  const document = await documents.open(ID);
  assert.deepEqual(document.parameters.rows, rows);
  const shown = await document.parameters.preview({ wall: 3 });
  const [method, path, body, guard] = asked.at(-1);
  assert.deepEqual([method, path, Object.keys(body), body.values, guard], ['POST', `/api/documents/${ID}/preview`, ['values', 'page'], { wall: 3 }, '1']);
  assert.match(body.page, /^page-[A-Za-z0-9_-]+$/);
  assert.deepEqual([shown.document.id, shown.document.version, shown.document.watch, shown.document.parameters],
    [held, 'p-1', undefined, undefined], 'a preview never changes, and has no preview of its own');
  assert.equal(typeof shown.document.exports?.create, 'function', "its downloads are the engine's, as a document's are");
  assert.deepEqual([...await shown.document.read('bracket.xbf')], [9]);
  assert.equal(asked.at(-1)[1], `/api/documents/${encodeURIComponent(held)}/file?name=bracket.xbf`, 'its file read as a document\'s, by its own id');
  // The document's own values let the page's previews go; one a newer request replaced is said so.
  answer = { preview: null };
  assert.deepEqual(await document.parameters.preview({}), { document: null });
  answer = { superseded: true };
  assert.deepEqual(await document.parameters.preview({ wall: 4 }), { superseded: true });
  refusal = { error: 'bracket does not build at these values', hint: 'try other values', code: 'build_failed', detail: 'Traceback ...' };
  const failed = await document.parameters.preview({ wall: 4.8 }).catch(error => error);
  assert.deepEqual([failed.code, failed.hint, failed.detail], ['build_failed', 'try other values', 'Traceback ...']);
  refusal = { error: 'Internal server error' };
  const broken = await document.parameters.preview({ wall: 3 }).catch(error => error);
  assert.deepEqual([broken.name, broken.code, broken.failure.status], ['ViewerRequestError', undefined, 409]);
  const sent = asked.length;
  await assert.rejects(document.parameters.preview({ wall: '3' }), /finite number/);
  assert.equal(asked.length, sent);
});

test("a document's exports are the engine's, of the version of its file the page read: the page writes none", async () => {
  const { asked, fetch } = engine((address) => {
    if (address.pathname.endsWith('/export')) {
      const version = address.searchParams.get('version');
      return new Response(new TextEncoder().encode(address.searchParams.get('format')), { headers: { 'x-cad-version': version } });
    }
    if (address.search === '?path=mesh') {
      return Response.json({ ...READ, id: 'mesh', kind: 'glb', name: 'bracket.glb', files: [{ name: 'bracket.glb', size: 3, version: 'g-1' }] });
    }
    if (address.search === '?path=step') {
      return Response.json({ ...READ, id: 'step', kind: 'step', name: 'Bracket.step', files: [{ name: 'Bracket.step', size: 2, version: 's-1' }] });
    }
    if (address.search === '?path=plan') {
      return Response.json({ ...READ, id: 'plan', kind: 'dxf', name: 'plan.dxf', files: [{ name: 'plan.dxf', size: 2, version: 'd-1' }] });
    }
    return Response.json(READ);
  });
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch });
  const document = await documents.open(ID);
  assert.deepEqual([...document.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf', 'original']);
  const job = await document.exports.create({ requestId: 'r1', source: { doc: ID, revision: 'doc-1' }, format: 'step' });
  assert.deepEqual([job.filename, job.bytes], ['export.step', 'step'.length]);
  // An .xbf's own file is its xbf, written by the engine as any other.
  const own = await document.exports.create({ requestId: 'r2', source: { doc: ID, revision: 'doc-1' }, format: 'original' });
  assert.deepEqual([own.filename, own.bytes], ['export.xbf', 'xbf'.length]);
  assert.deepEqual(new TextDecoder().decode(await document.exports.bytes('glb')), 'glb');
  const exported = asked.filter(([, path]) => path.includes('/export'));
  assert.deepEqual(exported.map(([method, path, , guard]) => [method, path, guard]), [
    ['GET', `/api/documents/${ID}/export?format=step&version=f-1`, '1'],
    ['GET', `/api/documents/${ID}/export?format=xbf&version=f-1`, '1'],
    ['GET', `/api/documents/${ID}/export?format=glb&version=f-1`, '1'],
  ], "asked of the engine with the viewer's header, of the version of its own file the page read");
  assert.ok(!asked.some(([, path]) => path.includes('/file')), 'its file is not read for it');
  document.exports.dispose();
  const step = await documents.open('step');
  assert.deepEqual([...step.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf']);
  // A mesh file's: the other two mesh kinds alone.
  const mesh = await documents.open('mesh');
  assert.deepEqual([...mesh.exports.formats], ['stl', 'threemf']);
  const converted = await mesh.exports.create({ requestId: 'r3', source: { doc: 'mesh', revision: 'g-1' }, format: 'threemf' });
  assert.deepEqual([converted.filename, converted.bytes], ['export.3mf', 'threemf'.length]);
  await assert.rejects(mesh.exports.create({ requestId: 'r4', source: { doc: 'mesh', revision: 'g-1' }, format: 'glb' }),
    error => error.status === 400 && /not written as glb/.test(error.message), 'a mesh file is not written as its own kind');
  // None for another kind.
  assert.equal((await documents.open('plan')).exports, undefined);
});

test("an export the engine refuses is its answer, in the engine's words; one of another version than the page's says it changed", async () => {
  let answer = () => Response.json({ error: 'empty.stl holds no triangles', hint: 'fix the file' }, { status: 422 });
  const { fetch } = engine((address) => {
    if (address.pathname.endsWith('/export')) return answer(address);
    return Response.json({ ...READ, id: 'mesh', kind: 'stl', name: 'empty.stl', files: [{ name: 'empty.stl', size: 3, version: 'g-1' }] });
  });
  const mesh = await createEngineDocuments({ origin: 'http://one.test', fetch }).open('mesh');
  const refused = await mesh.exports.create({ requestId: 'r', source: { doc: 'mesh', revision: 'g-1' }, format: 'glb' })
    .catch(error => error);
  assert.deepEqual([refused.name, refused.status, refused.message], ['ExportRequestError', 422, 'empty.stl holds no triangles']);
  answer = () => Response.json({ error: 'empty.stl changed: it is no longer the version asked of', hint: 'export it again', code: 'moved', version: 'g-2' }, { status: 409 });
  const moved = await mesh.exports.create({ requestId: 'r2', source: { doc: 'mesh', revision: 'g-1' }, format: 'glb' }).catch(error => error);
  assert.deepEqual([moved.status, moved.message], [409, 'empty.stl changed: it is no longer the version asked of']);
  answer = () => new Response(Uint8Array.of(1), { headers: { 'x-cad-version': 'g-2' } });
  const other = await mesh.exports.create({ requestId: 'r3', source: { doc: 'mesh', revision: 'g-1' }, format: 'glb' }).catch(error => error);
  assert.deepEqual([other.status, /changed/.test(other.message)], [409, true], 'bytes of another version are not the export');
});

test('a read its host holds already (a launch carried it) is taken by the first open of its document, the engine not asked', async () => {
  const { asked, fetch } = engine(() => Response.json({ ...READ, version: 'doc-2' }));
  const held = new Map([[ID, READ]]);
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch, given: { take: ref => { const read = held.get(ref) ?? null; held.delete(ref); return read; } } });
  assert.equal((await documents.open(ID)).version, 'doc-1');
  assert.equal(asked.length, 0, 'its first request is for its bytes');
  assert.equal((await documents.open(ID)).version, 'doc-2', 'taken once: the next open asks the engine');
  assert.equal(asked.length, 1);
});

test('a read kept for the next open of its document answers that open alone: a document a view found is opened by one read', async () => {
  const { asked, fetch } = engine(() => Response.json(READ));
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch });
  // Found by its path (a file a chooser gave), kept: the view's open of it by its id, and its renderer's, ask nothing more.
  const found = await documents.open('/m/bracket.xbf', { keep: true });
  const viewed = await documents.open(found.id, { keep: true });
  const drawn = await documents.open(found.id);
  assert.deepEqual([viewed.version, drawn.version], ['doc-1', 'doc-1']);
  assert.equal(asked.length, 1, 'one read for the three opens');
  // Taken once: an open after it (a new version heard) reads again.
  await documents.open(found.id);
  assert.equal(asked.length, 2);
  // A read is kept by the path it was found by too, its own (`local.path`).
  await documents.open(ID, { keep: true });
  await documents.open('/m/bracket.xbf');
  assert.equal(asked.length, 3);
});

test('the read kept is ONE: the next keep replaces it, an open of another document drops it, and it is served only within a read\'s timeout', async (t) => {
  const OTHER = '6f1c2a4e-1b2c-5d3e-8f4a-0000000000ff';
  let version = 'doc-1';
  const { asked, fetch } = engine(address => Response.json({ ...READ, id: address.pathname.endsWith(OTHER) ? OTHER : ID, version }));
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch });
  await documents.open(ID, { keep: true });
  await documents.open(OTHER, { keep: true });
  await documents.open(ID);
  assert.equal(asked.length, 3, 'replaced by the next keep');
  await documents.open(ID, { keep: true });
  await documents.open(OTHER);
  await documents.open(ID);
  assert.equal(asked.length, 6, 'dropped by an open of another document');
  // Kept, then no view takes it in time: the document rebuilt meanwhile is read again, and nothing stale circulates.
  t.mock.timers.enable({ apis: ['Date'], now: 1_000_000 });
  await documents.open(ID, { keep: true });
  version = 'doc-2';
  t.mock.timers.tick(READ_TIMEOUT_MS + 1);
  assert.equal((await documents.open(ID, { keep: true })).version, 'doc-2');
  assert.equal((await documents.open(ID)).version, 'doc-2');
  assert.equal(asked.length, 8);
});

test("a kernel document carries the host's store of what pages draw of it, of its version where the store makes them, a preview's too; any other kind carries none", async () => {
  const derived = { name: 'disk', read: async () => [] };
  const held = `${ID}~preview-0123456789abcdef`;
  const reads = {
    [`/api/documents/${ID}`]: { ...READ, parameters: [{ name: 'wall', value: 2, writable: true, reason: null, source: 'bracket.py' }] },
    '/api/documents?path=%2Fm%2Fgear.step': { ...READ, id: ID.replace('6f', '7a'), kind: 'step', name: 'gear.step', files: [{ name: 'gear.step', size: 3, version: 's-1' }] },
    '/api/documents?path=%2Fm%2Fboard.kicad_pcb': { ...READ, id: ID.replace('6f', '7b'), kind: 'kicad_pcb', name: 'board.kicad_pcb', files: [{ name: 'board.kicad_pcb', size: 3, version: 'b-1' }] },
    '/api/documents?path=%2Fm%2Fplan.dxf': { ...READ, id: ID.replace('6f', '7c'), kind: 'dxf', name: 'plan.dxf', files: [{ name: 'plan.dxf', size: 3, version: 'd-1' }] },
  };
  const { fetch } = engine((address, options) => (options.method === 'POST'
    ? Response.json({ preview: { id: held, kind: 'xbf', name: 'bracket.xbf', version: 'p-1', files: [{ name: 'bracket.xbf', size: 3, version: 'p-1' }] } })
    : Response.json(reads[address.pathname + address.search])));
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch, derived });
  const model = await documents.open(ID);
  assert.equal(model.derived, derived, 'an .xbf: the store its host gave');
  assert.equal((await documents.open('/m/gear.step')).derived, derived, 'a STEP too');
  assert.equal((await documents.open('/m/plan.dxf')).derived, derived, 'and a DXF, whose drawing it is');
  assert.equal('derived' in await documents.open('/m/board.kicad_pcb'), false, 'a board has nothing made of it');
  const { document: preview } = await model.parameters.preview({ wall: 3 });
  assert.equal(preview.id, held);
  assert.equal(preview.derived, derived, "a preview's pieces are the engine's to make, as a document's are");
  // A host that gives none: the page derives what it draws.
  assert.equal('derived' in await createEngineDocuments({ origin: 'http://one.test', fetch }).open(ID), false);
  // A store that makes what it lacks is asked of the document's version: the one its file is at.
  const asked = [];
  const making = { name: 'disk', makes: true, read: async () => [], of: (id, version) => (asked.push([id, version]), { name: 'disk', makes: true, read: async () => [] }) };
  const made = await createEngineDocuments({ origin: 'http://one.test', fetch, derived: making }).open(ID);
  assert.equal(made.derived.makes, true);
  assert.deepEqual(asked, [[ID, READ.files[0].version]]);
});

test("a GSL model's field is its engine's: asked again while it compiles, 304 for the key held, refused in gsl's words; a texture by its name", async () => {
  const GSL = { ...READ, kind: 'gsl', name: 'ball.gsl', files: [{ name: 'ball.gsl', size: 40, version: 'f-1' }], exports: [] };
  const answers = [Response.json({ state: 'compiling', retryMs: 1 }, { status: 202 }), Response.json({ schema: 1, key: 'k1', sliders: [] })];
  const { asked, fetch } = engine((address, options) => {
    if (address.pathname.endsWith('/field/textures/grain')) return new Response(new Uint8Array([1, 2]), { status: 200 });
    if (address.pathname.endsWith('/field/textures/gone')) return Response.json({ error: 'the field has no texture' }, { status: 404 });
    if (address.pathname.endsWith('/field')) {
      if (options.headers?.['if-none-match'] === '"k1"') return new Response(null, { status: 304 });
      return answers.shift() || Response.json({ error: '3:8: undefined identifier: r', hint: 'fix the model as gsl says' }, { status: 400 });
    }
    return Response.json(GSL);
  });
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch });
  const document = await documents.open(ID);
  assert.deepEqual(await document.field.payload(), { schema: 1, key: 'k1', sliders: [] }, 'compiled once it is, asked again meanwhile');
  assert.deepEqual(await document.field.payload({ etag: 'k1' }), { unchanged: true }, 'the field held, unchanged');
  await assert.rejects(document.field.payload(), error => error.failure.status === 400 && /undefined identifier/.test(error.message)
    && error.failure.payload.hint === 'fix the model as gsl says');
  assert.deepEqual([...new Uint8Array(await document.field.texture('grain'))], [1, 2]);
  await assert.rejects(document.field.texture('gone'), error => error.code === DOCUMENT_MOVED, 'a texture the field no longer names: read again');
  assert.deepEqual(asked.filter(([, path]) => path.includes('/field')).map(([, path]) => path),
    [...Array(4).fill(`/api/documents/${ID}/field`), `/api/documents/${ID}/field/textures/grain`, `/api/documents/${ID}/field/textures/gone`]);
  // A field is gsl's on the computer that holds the model: a read with no computer's word on it (a service's) has none.
  const { fetch: hosted } = engine(() => Response.json({ ...GSL, local: undefined, link: 'https://example.test/s/1' }));
  assert.equal((await createEngineDocuments({ origin: 'http://one.test', fetch: hosted }).open(ID)).field, undefined);
  // And no other kind has one.
  const { fetch: other } = engine(() => Response.json(READ));
  assert.equal((await createEngineDocuments({ origin: 'http://one.test', fetch: other }).open(ID)).field, undefined);
});
