// A local engine's documents: one read per document by its id or its path, its files' bytes by their listed names
// through the page's memory of them, its changes from the host's events port, its preview and its exports -- against a
// stand-in engine (a fetch) and a stand-in events port.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createEngineDocuments, DOCUMENT_MISSING, DOCUMENT_MOVED, meshConversion, READ_TIMEOUT_MS } from './engineDocuments.js';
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
    assert.equal(document.exports, undefined, 'no view core given: the page writes no export');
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
  assert.deepEqual([shown.document.id, shown.document.version, shown.document.watch, shown.document.parameters, shown.document.exports],
    [held, 'p-1', undefined, undefined, undefined], 'a preview never changes, and has no preview or export of its own');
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

test("a document's exports are the page's own: a kernel document's written by the view core from its file, a mesh file's the other mesh kinds", async () => {
  const { asked, fetch } = engine((address) => {
    if (address.pathname.endsWith('/file')) {
      return new Response(new Uint8Array([1, 2, 3]), { headers: { 'x-cad-version': address.search.includes('glb') ? 'g-1' : 'f-1' } });
    }
    if (address.search === '?path=mesh') {
      return Response.json({ ...READ, id: 'mesh', kind: 'glb', name: 'bracket.glb', files: [{ name: 'bracket.glb', size: 3, version: 'g-1' }] });
    }
    return Response.json(READ);
  });
  const written = [];
  const viewCore = () => ({ async open(bytes, options) {
    written.push([[...bytes], options.format, options.stem]);
    return { async exportBytes(format, release) { written.push(['export', format, release]); return new TextEncoder().encode(format); }, release() {} };
  } });
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch, viewCore });
  const document = await documents.open(ID);
  assert.deepEqual([...document.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf', 'original']);
  const job = await document.exports.create({ requestId: 'r1', source: { doc: ID, revision: 'doc-1' }, format: 'step' });
  assert.deepEqual([job.filename, job.bytes], ['export.step', 'step'.length]);
  assert.deepEqual(written, [[[1, 2, 3], 'xbf', 'bracket'], ['export', 'step', undefined]]);
  assert.ok(!asked.some(([method, path]) => method === 'POST' || path.includes('/exports')), 'no export is asked of the engine');
  document.exports.dispose();
  // A mesh file's: the other two mesh kinds, each converted from its file by the core, read under its whole name.
  written.length = 0;
  const mesh = await documents.open('mesh');
  assert.deepEqual([...mesh.exports.formats], ['stl', 'threemf']);
  const converted = await mesh.exports.create({ requestId: 'r2', source: { doc: 'mesh', revision: 'g-1' }, format: 'threemf' });
  assert.deepEqual([converted.filename, converted.bytes], ['export.3mf', 'threemf'.length]);
  assert.deepEqual(written, [[[1, 2, 3], 'glb', 'bracket.glb'], ['export', 'threemf', undefined]]);
  await assert.rejects(mesh.exports.create({ requestId: 'r3', source: { doc: 'mesh', revision: 'g-1' }, format: 'glb' }),
    error => error.status === 400 && /writes no glb/.test(error.message), 'a mesh file is not written as its own kind');
  mesh.exports.dispose();
  // None for another kind, nor with no view core to write them.
  assert.equal(meshConversion('dxf', 'plan.dxf', 'plan.dxf', async () => new Uint8Array(), viewCore), null);
  assert.equal(meshConversion('glb', 'bracket.glb', 'bracket.glb', async () => new Uint8Array(), null), null);
  assert.equal((await createEngineDocuments({ origin: 'http://one.test', fetch }).open('mesh')).exports, undefined);
});

test("a mesh file the core refuses to convert is the export's answer, in the core's line, not asked again", async () => {
  const { fetch } = engine((address) => {
    if (address.pathname.endsWith('/file')) return new Response(new Uint8Array([1, 2, 3]), { headers: { 'x-cad-version': 'g-1' } });
    return Response.json({ ...READ, id: 'mesh', kind: 'stl', name: 'empty.stl', files: [{ name: 'empty.stl', size: 3, version: 'g-1' }] });
  });
  const viewCore = () => ({ async open() {
    return { async exportBytes() { throw Object.assign(new Error('empty.stl holds no triangles'), { refused: true }); }, release() {} };
  } });
  const mesh = await createEngineDocuments({ origin: 'http://one.test', fetch, viewCore }).open('mesh');
  const refused = await mesh.exports.create({ requestId: 'r', source: { doc: 'mesh', revision: 'g-1' }, format: 'glb' })
    .catch(error => error);
  assert.deepEqual([refused.name, refused.status, refused.message], ['ExportRequestError', 422, 'empty.stl holds no triangles']);
});

test("a STEP's XBF is written by the core from its file, naming the page's release as its writer; an .xbf's is its file as it is", async () => {
  const { fetch } = engine((address) => {
    if (address.pathname.endsWith('/file')) {
      return new Response(new Uint8Array([4, 5]), { headers: { 'x-cad-version': address.search.includes('step') ? 's-1' : 'f-1' } });
    }
    if (address.search === '?path=step') {
      return Response.json({ ...READ, id: 'step', kind: 'step', name: 'Bracket.step', files: [{ name: 'Bracket.step', size: 2, version: 's-1' }] });
    }
    return Response.json({ ...READ, files: [{ name: 'bracket.xbf', size: 2, version: 'f-1' }] });
  });
  const written = [];
  const viewCore = () => ({ async open(bytes, options) {
    written.push([options.format, options.stem]);
    return { async exportBytes(format, release) { written.push(['export', format, release]); return Uint8Array.of(9, 9, 9); }, release() {} };
  } });
  const documents = createEngineDocuments({ origin: 'http://one.test', fetch, viewCore, release: '0.11.22' });
  const step = await documents.open('step');
  assert.deepEqual([...step.exports.formats], ['step', 'stl', 'threemf', 'glb', 'xbf']);
  const job = await step.exports.create({ requestId: 'r', source: { doc: 'step', revision: 's-1' }, format: 'xbf' });
  assert.deepEqual([job.filename, job.bytes], ['export.xbf', 3]);
  assert.deepEqual(written, [['step', 'Bracket'], ['export', 'xbf', '0.11.22']]);
  // A release the writer record cannot hold is none: the core names its writer `0+unknown`, the export still made.
  written.length = 0;
  const loose = await createEngineDocuments({ origin: 'http://one.test', fetch, viewCore, release: '0.11 beta' }).open('step');
  await loose.exports.create({ requestId: 'r3', source: { doc: 'step', revision: 's-1' }, format: 'xbf' });
  assert.deepEqual(written, [['step', 'Bracket'], ['export', 'xbf', '']]);
  written.length = 0;
  const own = await documents.open(ID);
  const copied = await own.exports.create({ requestId: 'r2', source: { doc: ID, revision: 'doc-1' }, format: 'xbf' });
  assert.deepEqual([copied.filename, copied.bytes, written], ['export.xbf', 2, []], "an .xbf's XBF is its own file: no core asked");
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

test("a kernel document carries the host's store of what pages draw of it, of its version where the store makes them; a preview and any other kind carry none", async () => {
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
  assert.equal('derived' in await documents.open('/m/board.kicad_pcb'), false, 'a board derives nothing with the view core');
  const { document: preview } = await model.parameters.preview({ wall: 3 });
  assert.equal(preview.id, held);
  assert.equal('derived' in preview, false, "a preview's pieces are this page's alone, and go with it");
  // A host that gives none: the page derives what it draws.
  assert.equal('derived' in await createEngineDocuments({ origin: 'http://one.test', fetch }).open(ID), false);
  // A store that makes what it lacks is asked of the document's version: the one its file is at.
  const asked = [];
  const making = { name: 'disk', makes: true, read: async () => [], of: (id, version) => (asked.push([id, version]), { name: 'disk', makes: true, read: async () => [] }) };
  const made = await createEngineDocuments({ origin: 'http://one.test', fetch, derived: making }).open(ID);
  assert.equal(made.derived.makes, true);
  assert.deepEqual(asked, [[ID, READ.files[0].version]]);
});
