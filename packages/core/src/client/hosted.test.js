// A hosted service's pages (`share.js`'s `openHosted`): a document or a share (each at `/p/<id>`) read from a
// revision's manifest (`cad-file/1`, plain JSON) and the packs it names, stored as they are; a document's page following
// its revisions. Every manifest here is a fixture packed as `cad push` packs one.
import assert from 'node:assert/strict';
import { createHash, webcrypto } from 'node:crypto';
import test from 'node:test';
import { gzipSync } from 'node:zlib';
import { FILE_FORMAT, HOSTED_POLL_MS, openHosted, readHostedAddress, SHARE_DAMAGED, SHARE_UNSUPPORTED } from './share.js';
import { createFileCache } from './fileCache.js';

const encode = value => new TextEncoder().encode(typeof value === 'string' ? value : JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const newId = () => Buffer.from(webcrypto.getRandomValues(new Uint8Array(16))).toString('base64url');
/** Bytes no compression shrinks, the same each run: `length` of them from `seed`. */
function noise(length, seed) {
  const bytes = new Uint8Array(length);
  let state = seed * 2654435761 >>> 0 || 1;
  for (let index = 0; index < length; index += 1) {
    state ^= state << 13; state ^= state >>> 17; state ^= state << 5; state >>>= 0;
    bytes[index] = state & 0xff;
  }
  return bytes;
}

/** A GLB whose one buffer is a file beside it, at `uri`. */
function glbNaming(uri, length) {
  let json = JSON.stringify({ asset: { version: '2.0' }, buffers: [{ uri, byteLength: length }] });
  json += ' '.repeat((4 - (json.length % 4)) % 4);
  const bytes = new Uint8Array(20 + json.length);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, 0x46546C67, true); view.setUint32(4, 2, true); view.setUint32(8, bytes.byteLength, true);
  view.setUint32(12, json.length, true); view.setUint32(16, 0x4E4F534A, true);
  bytes.set(encode(json), 20);
  return bytes;
}

/**
 * A revision as the command packs one: each file's gzip member in a pack of its own, named by its SHA-256; the
 * manifest (`cad-file/1`, or `format`) naming the document (`document`, by default an STL's, the first of the files)
 * and every file's ranges, and the source after them. `packs`: each pack's bytes by its id.
 */
function revision(files, { source = null, document = null, name = null, format = FILE_FORMAT } = {}) {
  const packs = new Map();
  const place = map => Object.fromEntries(Object.entries(map).map(([path, bytes]) => {
    const member = gzipSync(bytes);
    const id = sha256(member);
    packs.set(id, member);
    return [path, { sha256: sha256(bytes), bytes: bytes.length, at: [[id, 0, member.length]] }];
  }));
  const first = Object.keys(files)[0];
  const manifest = { format, name: name ?? first.split('/').pop(), document: document ?? { kind: 'stl', name: first.split('/').pop(), file: first },
    files: place(files), ...(source ? { source: place(source) } : {}) };
  return { manifest, packs };
}

/** A model's revision: its `.xbf` alone, whose version is its SHA-256. */
const model = bytes => revision({ 'part.xbf': bytes }, { document: { kind: 'xbf', name: 'part.xbf', file: 'part.xbf' } });

/**
 * A stand-in for the hosted service's reads of one document: its revisions (`revisions`, the current last), what it
 * was asked (`manifests`: the revision each manifest read held; `packs`: each pack id), a refusal it answers instead
 * (`fail`, an error, until cleared) and its being gone (`gone`). A manifest read naming the current revision is null
 * (a 304). Each manifest read is told to `asked` (a test awaits the read it expects).
 */
function hostedService(...revisions) {
  const state = { revisions: [...revisions], manifests: [], packs: [], fail: null, gone: false, waiters: [] };
  state.service = {
    async manifest({ revision } = {}) {
      state.manifests.push(revision ?? null);
      for (const waiter of state.waiters.filter(each => state.manifests.length >= each.count)) waiter.resolve();
      if (state.fail) throw state.fail;
      if (state.gone) throw Object.assign(new Error('You have no document of this id.'), { status: 404 });
      const current = state.revisions.length;
      if (revision === String(current)) return null;
      return { revision: String(current), manifest: encode(state.revisions.at(-1).manifest).buffer };
    },
    async pack(id) {
      state.packs.push(id);
      for (const each of [...state.revisions].reverse()) if (each.packs.has(id)) return new Uint8Array(each.packs.get(id)).buffer;
      throw Object.assign(new Error('This account holds no pack of this id.'), { status: 404 });
    },
  };
  /** Once `count` manifests have been asked for in all. */
  state.asks = count => (state.manifests.length >= count ? Promise.resolve()
    : new Promise(resolve => state.waiters.push({ count, resolve })));
  state.push = next => { state.revisions.push(next); };
  return state;
}

/** A page whose visibility the test sets. */
function seen(visible = true) {
  const listeners = new Set();
  return {
    visible: () => visible,
    onChange: listener => { listeners.add(listener); return () => listeners.delete(listener); },
    set(value) { visible = value; for (const listener of listeners) listener(); },
    get listening() { return listeners.size; },
  };
}

/** The changes a watch hears, each awaitable: `next()` resolves with the next one heard. */
function heard(document) {
  const changes = [];
  const waiting = [];
  const stop = document.watch(change => {
    changes.push(change);
    waiting.splice(0).forEach(resolve => resolve());
  });
  let read = 0;
  return {
    changes, stop,
    async next() {
      while (read >= changes.length) await new Promise(resolve => waiting.push(resolve));
      return changes[read++];
    },
  };
}

test("a hosted page is /p/<id>, an account's own document or a share as the service says, never by its address", () => {
  const id = 'AbCdEfGhIjKlMnOpQrSt_-';
  assert.deepEqual(readHostedAddress(`https://cad.example/p/${id}`, 'document'), { kind: 'document', id });
  assert.deepEqual(readHostedAddress(`http://127.0.0.1:8787/p/${id}?from=mail#x`, 'share'), { kind: 'share', id });
  for (const kind of [undefined, null, 'home', 'p']) assert.equal(readHostedAddress(`https://cad.example/p/${id}`, kind), null);
  for (const href of [`https://cad.example/${id}`, `https://cad.example/d/${id}`, `https://cad.example/p/${id}/`,
    `https://cad.example/x/${id}`, `https://cad.example/p/${id.slice(1)}`, `https://cad.example/p/${id}.zip`,
    `https://cad.example/p/p/${id}`, `https://cad.example/P/${id}`]) assert.equal(readHostedAddress(href, 'share'), null, href);
});

test("a share's revision opens from its plain manifest and packs, as files in hand do, and never asks again", async () => {
  const files = { 'part.stl': noise(400, 1) };
  const shared = revision(files);
  const { service, packs, manifests } = hostedService(shared);
  const client = await openHosted({ kind: 'share', id: newId() }, service, { visibility: seen() });
  const { document } = client;
  assert.deepEqual([document.kind, document.name, document.file, client.file, client.revision], ['stl', 'part.stl', 'part.stl', '/part.stl', '1']);
  assert.deepEqual(document.files, [{ name: 'part.stl', size: 400, version: sha256(files['part.stl']) }]);
  assert.deepEqual([...await document.read('part.stl')], [...files['part.stl']]);
  // Its documents are that one, by any name the page has for it; a share's pins its revision: no watch, no more asks.
  for (const ref of ['/part.stl', document.id, 'part.stl']) assert.equal(await client.documents.open(ref), document);
  await assert.rejects(client.documents.open('/other.stl'), error => error.status === 404 && error.code === 'cad-file-missing');
  assert.equal(document.watch, undefined);
  assert.deepEqual(manifests, [null]);
  assert.equal(packs.length, 1);
  client.dispose();
  // A model's revision: its source travels with its files, and the page fetches no pack only the source names.
  const pinned = revision({ 'part.xbf': noise(400, 1) }, { source: { 'part.py': noise(90, 2) },
    document: { kind: 'xbf', name: 'part.xbf', file: 'part.xbf' } });
  const model = hostedService(pinned);
  const opened = await openHosted({ kind: 'share', id: newId() }, model.service, { visibility: seen() });
  await opened.document.read('part.xbf');
  assert.deepEqual(model.packs, [pinned.manifest.files['part.xbf'].at[0][0]]);
  opened.dispose();
});

test("the page's id for a hosted document is its kind's and id's alone, the same in every revision", async () => {
  const id = newId();
  const ids = [];
  for (const [kind, seed] of [['document', 1], ['document', 2], ['share', 1]]) {
    const client = await openHosted({ kind, id }, hostedService(revision({ 'part.stl': noise(50, seed) })).service, { visibility: seen() });
    ids.push(client.document.id);
    client.dispose();
  }
  assert.match(ids[0], /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/);
  assert.equal(ids[0], ids[1], 'another revision, the same document');
  assert.notEqual(ids[0], ids[2], 'a share is not its document');
});

test("a 3MF's revision opens: its manifest names the type's id, the page's reader its suffix", async () => {
  const files = { 'plate.3mf': noise(64, 3) };
  const document = { kind: 'threemf', name: 'plate.3mf', file: 'plate.3mf' };
  const client = await openHosted({ kind: 'share', id: newId() }, hostedService(revision(files, { document })).service, { visibility: seen() });
  assert.equal(client.document.kind, '3mf');
  client.dispose();
});

test('a manifest that is not a revision, and a file not as it says, are a damaged link; a document not read says so', async () => {
  const files = { 'part.stl': noise(200, 4) };
  const good = revision(files);
  const opening = manifest => openHosted({ kind: 'document', id: newId() }, {
    manifest: async () => ({ revision: '1', manifest: encode(manifest) }),
    pack: async id => new Uint8Array(good.packs.get(id)).buffer,
  }, { visibility: seen() });
  await assert.rejects(opening('{"format":'), error => error.code === SHARE_DAMAGED && /the document's manifest is not JSON/.test(error.message));
  await assert.rejects(opening({ ...good.manifest, format: 'cad-share/3' }),
    error => error.code === SHARE_DAMAGED && /the document's manifest is "cad-share\/3", not cad-file\/1/.test(error.message));
  await assert.rejects(opening({ ...good.manifest, made: {} }),
    error => error.code === SHARE_DAMAGED && /holds "made", which a document's manifest does not/.test(error.message));
  await assert.rejects(opening({ ...good.manifest, files: { ...good.manifest.files, '../x.stl': good.manifest.files['part.stl'] } }),
    error => error.code === SHARE_DAMAGED && /no path inside a folder/.test(error.message));
  // A file whose bytes are not the manifest's: its read refuses it.
  const lying = await opening({ ...good.manifest, files: { 'part.stl': { ...good.manifest.files['part.stl'], sha256: sha256(encode('other')) } } });
  await assert.rejects(lying.document.read('part.stl'),
    error => error.code === SHARE_DAMAGED && /not the file the document's manifest names: its SHA-256 differs/.test(error.message));
  lying.dispose();
  // A module, a kind no page reads, is no document of this viewer.
  await assert.rejects(opening(revision({ 'part.py': encode('x = 1') }, { document: { kind: 'py', name: 'part.py', file: 'part.py' } }).manifest),
    error => error.code === SHARE_UNSUPPORTED && /This file holds no document this viewer opens: this viewer opens no py/.test(error.message));
  // An address that names nothing opens nothing, and asks nothing.
  await assert.rejects(openHosted({ kind: 'document', id: 'short' }, { manifest: () => assert.fail('asked') }), error => error.code === SHARE_DAMAGED);
  // The service's own refusal of the first read is the page's, as it is.
  const gone = Object.assign(new Error('You have no document of this id.'), { status: 404 });
  await assert.rejects(openHosted({ kind: 'document', id: newId() }, { manifest: async () => { throw gone; } }), error => error === gone);
});

test("a document's page follows its revisions: asked every few seconds with the one it holds, each new one said once open", async () => {
  assert.equal(HOSTED_POLL_MS, 3000);
  const first = model(noise(300, 5));
  const remote = hostedService(first);
  const page = seen();
  const client = await openHosted({ kind: 'document', id: newId() }, remote.service, { every: 1, visibility: page });
  const one = client.document;
  assert.equal(page.listening, 0, 'nothing is asked until something watches');
  const watching = heard(one);
  // Asked with the revision it holds: still current, nothing said.
  await remote.asks(3);
  assert.deepEqual(remote.manifests.slice(0, 3), [null, '1', '1']);
  assert.deepEqual(watching.changes, []);
  // A new revision: opened behind the one on screen, its file's packs fetched at once, then said; the next open is it.
  const second = model(noise(300, 6));
  remote.push(second);
  const change = await watching.next();
  assert.deepEqual(change, { type: 'version', version: sha256(noise(300, 6)),
    files: [{ name: 'part.xbf', size: 300, version: sha256(noise(300, 6)) }] });
  const two = await client.documents.open('/part.xbf');
  assert.notEqual(two, one);
  assert.deepEqual([two.version, client.revision, two.id], [change.version, '2', one.id]);
  assert.ok(remote.packs.includes(second.manifest.files['part.xbf'].at[0][0]), 'fetched ahead');
  assert.deepEqual([...await two.read('part.xbf')], [...noise(300, 6)]);
  // The revision before stays readable while the viewer still holds it.
  assert.deepEqual([...await one.read('part.xbf')], [...noise(300, 5)]);
  // A watch of the revision before hears at once that it moved on.
  const late = heard(one);
  assert.equal((await late.next()).version, change.version);
  late.stop();
  // A revision whose bytes are the same (a rebuild that made the same file) says nothing.
  const asked = remote.manifests.length;
  remote.push(model(noise(300, 6)));
  await remote.asks(asked + 3);
  assert.equal(watching.changes.length, 1);
  assert.equal(client.revision, '3');
  watching.stop();
  client.dispose();
});

test("an .xbf's revision reads what the service keeps of it from that revision's store, and no other kind does", async () => {
  const stores = [];
  const withPieces = (state) => {
    state.service.derived = revision => {
      const store = { name: 'service', revision, read: async () => [] };
      stores.push(store);
      return store;
    };
    return state;
  };
  // A document's page: each revision's .xbf its own revision's store, read-only (no write).
  const remote = withPieces(hostedService(model(noise(300, 7))));
  const client = await openHosted({ kind: 'document', id: newId() }, remote.service, { every: 1, visibility: seen() });
  const one = client.document;
  assert.equal(one.derived, stores[0]);
  assert.deepEqual(stores.map(store => store.revision), ['1']);
  const watching = heard(one);
  remote.push(model(noise(300, 8)));
  await watching.next();
  const two = await client.documents.open('/part.xbf');
  assert.equal(two.derived.revision, '2');
  assert.equal(one.derived.revision, '1');
  watching.stop();
  client.dispose();
  // A share's, pinned: its revision's store, and no watch.
  const shared = await openHosted({ kind: 'share', id: newId() }, withPieces(hostedService(model(noise(300, 9)))).service,
    { visibility: seen() });
  assert.deepEqual([shared.document.derived?.revision, shared.document.watch], ['1', undefined]);
  shared.dispose();
  // An STL's has none, nor a service that keeps none.
  const mesh = await openHosted({ kind: 'share', id: newId() }, withPieces(hostedService(revision({ 'part.stl': noise(50, 3) }))).service,
    { visibility: seen() });
  assert.equal(mesh.document.derived, undefined);
  mesh.dispose();
  const plain = await openHosted({ kind: 'share', id: newId() }, hostedService(model(noise(300, 9))).service, { visibility: seen() });
  assert.equal(plain.document.derived, undefined);
  plain.dispose();
});

test('a file a later revision names unchanged is read from the page\'s memory, never fetched again', async () => {
  const bin = noise(500, 7);
  const files = rev => ({ 'hand.glb': glbNaming('hand.bin', bin.length), 'hand.bin': bin, ...(rev ? { 'notes.stl': noise(10, rev) } : {}) });
  const glb = { kind: 'glb', name: 'hand.glb', file: 'hand.glb' };
  // The GLB and its buffer are the same in both revisions; only a file beside them changed.
  const remote = hostedService(revision(files(0), { document: glb }));
  const cache = createFileCache();
  const client = await openHosted({ kind: 'document', id: newId() }, remote.service, { every: 1, visibility: seen(), cache });
  await client.document.read('hand.bin');
  const fetched = remote.packs.length;
  assert.equal(fetched, 2, 'the GLB and its buffer');
  const watching = heard(client.document);
  remote.push(revision(files(9), { document: glb }));
  // A GLB's version is of every file it reads: the same files, so no news; its revision moved all the same.
  while (client.revision !== '2') await remote.asks(remote.manifests.length + 1);
  const next = await client.documents.open('/hand.glb');
  assert.deepEqual([...await next.read('hand.bin')], [...bin]);
  assert.equal(remote.packs.length, fetched, 'nothing fetched again');
  assert.ok(cache.has(next.id, 'hand.bin', sha256(bin)));
  watching.stop();
  client.dispose();
  assert.ok(cache.bytes > 0, 'a memory the host gave is the host\'s to let go');
});

test('a revision that does not open is said once; a document deleted is gone; the service away and back is said', async () => {
  const remote = hostedService(model(noise(100, 8)));
  const client = await openHosted({ kind: 'document', id: newId() }, remote.service, { every: 1, visibility: seen() });
  const watching = heard(client.document);
  // A revision whose manifest is no revision's: refused once, and asked after as the one held from then on.
  remote.push({ manifest: { format: FILE_FORMAT, name: 'part.xbf' }, packs: new Map() });
  const refused = await watching.next();
  assert.equal(refused.type, 'refused');
  assert.match(refused.error, /^Revision 2 of part\.xbf did not open: This link is damaged: the document's manifest lists no files\./);
  const asked = remote.manifests.length;
  await remote.asks(asked + 2);
  assert.deepEqual(remote.manifests.slice(asked), ['2', '2']);
  assert.equal(client.revision, '1');
  // The service away: said once, and its coming back.
  remote.fail = new TypeError('Failed to fetch');
  assert.deepEqual(await watching.next(), { type: 'connection', connected: false });
  await remote.asks(remote.manifests.length + 2);
  remote.fail = null;
  assert.deepEqual(await watching.next(), { type: 'connection', connected: true });
  // Deleted: gone, once; the viewer's open of it says it is missing.
  remote.gone = true;
  assert.deepEqual(await watching.next(), { type: 'gone' });
  await assert.rejects(client.documents.open('/part.xbf'), error => error.status === 404 && error.code === 'cad-file-missing');
  await remote.asks(remote.manifests.length + 2);
  assert.equal(watching.changes.filter(change => change.type === 'gone').length, 1);
  // Back (a later revision): said, and opened.
  remote.gone = false;
  remote.push(model(noise(100, 9)));
  const back = await watching.next();
  assert.deepEqual([back.type, back.version], ['version', sha256(noise(100, 9))]);
  assert.equal((await client.documents.open('/part.xbf')).version, back.version);
  watching.stop();
  client.dispose();
});

test('a page not seen asks nothing; seen again, it asks at once; unwatched or closed, it stops', async () => {
  const remote = hostedService(revision({ 'part.stl': noise(100, 10) }));
  const page = seen(false);
  // A long interval: every ask after the first here is the page being seen again, never the timer.
  const client = await openHosted({ kind: 'document', id: newId() }, remote.service, { every: 60_000, visibility: page });
  const watching = heard(client.document);
  assert.equal(page.listening, 1);
  assert.deepEqual(remote.manifests, [null]);
  page.set(true);
  await remote.asks(2);
  assert.deepEqual(remote.manifests, [null, '1']);
  page.set(false);
  page.set(true);
  await remote.asks(3);
  watching.stop();
  assert.equal(page.listening, 0, 'unwatched: it no longer listens');
  page.set(true);
  const again = heard(client.document);
  client.dispose();
  page.set(true);
  assert.equal(page.listening, 0, 'closed: it no longer listens');
  assert.deepEqual(remote.manifests, [null, '1', '1']);
  again.stop();
});
