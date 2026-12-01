import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash, webcrypto } from 'node:crypto';
import test from 'node:test';
import { gzipSync } from 'node:zlib';
import { deriveShareBits, isShareSecret, openShare, openShareFiles, readShareAddress,
  SHARE_DAMAGED, SHARE_FORMAT, SHARE_TOO_LARGE, SHARE_PREFETCH, SHARE_UNAVAILABLE, SHARE_UNSUPPORTED } from './share.js';

const encode = value => new TextEncoder().encode(typeof value === 'string' ? value : JSON.stringify(value));
const hex = bytes => Buffer.from(bytes).toString('hex');
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
/** A fresh ArrayBuffer of `bytes` alone, as a response's body is. */
const body = bytes => new Uint8Array(bytes).buffer;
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

// The vectors every piece of sharing is checked against (computed with Web Crypto, the HKDF half checked with
// Python's hmac).
const VECTORS = {
  id: '0sHbv5_DYsmyh0xEOGyhAw',
  key: '6d39f047564187118e4cb0838ce946303d5027eaec09e71060380c97c9f21082',
  name: '00091f9da8c6e57504c8a4a91420b8ee17fe3028b663a0ae11d71c12902f15da',
  manifest: '{"format":"cad-share/3","files":{}}',
  manifestSealed: '000000000000000000000000924b5be7d13e642d69bc417c5febb557d7502ded4cb17aa260387042a964e26d4bafac9cc8c29375dadc82eedd60f29608bbe3',
  pack: 'pack bytes',
  packId: 'd61037e21c7e5fc5318069739439f61ccea49f6b11a1dad1ecf15cb0d831e680',
  packSealed: '00000000000000000000000099085ee383317c2d2ef57891e079f10e8de1130d86dc046f143a',
};

/** The key a share's service seals it with: HKDF-SHA256 of its id, made here as the service makes it. */
async function sealingKey(id) {
  const input = await webcrypto.subtle.importKey('raw', encode(id), 'HKDF', false, ['deriveBits']);
  const raw = await webcrypto.subtle.deriveBits({ name: 'HKDF', hash: 'SHA-256', salt: encode(SHARE_FORMAT), info: encode('key') }, input, 256);
  return webcrypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt']);
}
/** `plain` sealed as the service seals an object of share `id`: `IV || AES-256-GCM(key, IV, plain, aad)`. */
async function seal(id, plain, aad, iv = webcrypto.getRandomValues(new Uint8Array(12))) {
  const sealed = await webcrypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: encode(aad) }, await sealingKey(id), plain);
  return Buffer.concat([iv, new Uint8Array(sealed)]);
}

/**
 * A share of a document's files (`files`, path to bytes, the document's own first) and the source that made it
 * (`source`, after them) as the command packs one and the service seals it: each file's gzip member back to back in
 * packs closed at `packBytes` (a member that does not fit the room left goes on into the next pack), or in a pack of its
 * own each (`each`), a file whose SHA-256 is one already placed given that one's ranges; each pack named by its
 * SHA-256; the manifest naming the document (`document`, by default an STL's, the first of the files) and every file's
 * ranges.
 */
async function makeShare(files, { source = null, name = 'part.stl', document = null, packBytes = 4 << 20, each = false, id = newId() } = {}) {
  const packs = [];
  let open = [];
  let used = 0;
  const close = () => { if (used) packs.push(Buffer.concat(open)); open = []; used = 0; };
  const members = new Map();
  const place = map => Object.fromEntries(Object.entries(map).map(([path, bytes]) => {
    if (members.has(sha256(bytes))) return [path, { sha256: sha256(bytes), bytes: bytes.length, at: members.get(sha256(bytes)) }];
    const member = gzipSync(bytes);
    const at = [];
    for (let offset = 0; offset < member.length;) {
      if (used === packBytes) close();
      const length = Math.min(packBytes - used, member.length - offset);
      at.push([packs.length, used, length]);
      open.push(member.subarray(offset, offset + length));
      used += length;
      offset += length;
    }
    if (each) close();
    members.set(sha256(bytes), at);
    return [path, { sha256: sha256(bytes), bytes: bytes.length, at }];
  }));
  const placed = { files: place(files), ...(source ? { source: place(source) } : {}) };
  close();
  const ids = packs.map(sha256);
  const named = new Map([...members.values()].map(at => [at, at.map(([index, offset, length]) => [ids[index], offset, length])]));
  for (const file of [...Object.values(placed.files), ...Object.values(placed.source ?? {})]) file.at = named.get(file.at);
  const first = Object.keys(files)[0];
  // Only a model has a source: a share made with one is a model's.
  const manifest = { format: SHARE_FORMAT, name, document: document ?? { kind: source ? 'xbf' : 'stl', name: first.split('/').pop(), file: first }, ...placed };
  const sealed = new Map();
  for (const [index, pack] of packs.entries()) sealed.set(ids[index], await seal(id, pack, `${SHARE_FORMAT} pack ${ids[index]}`));
  return { id, manifest, packs: ids, sealed, sealedManifest: await seal(id, encode(manifest), `${SHARE_FORMAT} manifest`) };
}
/** The packs a manifest's map of files (`files`, `source`) names. */
const packsOf = map => new Set(Object.values(map).flatMap(file => file.at.map(([pack]) => pack)));

/**
 * A stand-in for the share service's reads of `share`: what it was asked, by pack id in order, and how many at most
 * at once. With `hold`, a pack is answered only once `release(id)` lets it go.
 */
function serve(share, { hold = false } = {}) {
  const asked = [];
  const released = new Map();
  const waiters = [];
  const signals = new Map();
  let fetching = 0;
  let most = 0;
  const gate = id => {
    let entry = released.get(id);
    if (!entry) { let open; entry = { promise: new Promise(resolve => { open = resolve; }), open }; released.set(id, entry); }
    return entry;
  };
  const service = {
    manifest: async () => body(share.sealedManifest),
    async pack(id, { signal } = {}) {
      asked.push(id);
      signals.set(id, signal);
      for (const waiter of waiters.filter(waiter => asked.length >= waiter.count)) waiter.resolve();
      fetching += 1;
      most = Math.max(most, fetching);
      try {
        if (hold) {
          await new Promise((resolve, reject) => {
            gate(id).promise.then(resolve);
            signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')), { once: true });
          });
        }
        const sealed = share.sealed.get(id);
        if (!sealed) throw Object.assign(new Error('The share service answered 404 to a pack of the shared model\'s request.'), { status: 404 });
        return body(sealed);
      } finally {
        fetching -= 1;
      }
    },
  };
  return {
    service, asked, signals,
    most: () => most,
    release: id => gate(id).open(),
    /** Once `count` packs have been asked for. */
    asks: count => (asked.length >= count ? Promise.resolve() : new Promise(resolve => waiters.push({ count, resolve }))),
  };
}
/** Every macrotask and microtask before it done: what was started has asked what it will. */
const settled = () => new Promise(resolve => setImmediate(resolve));

const refusedAs = (code, pattern) => error => error?.code === code && (!pattern || pattern.test(error.message));
const readAll = async (shared, paths) => Promise.all(paths.map(path => shared.read(path)));

test("a share's key and name are its id's, and its objects are sealed, as the contract's vectors say", async () => {
  assert.equal(hex(await deriveShareBits(VECTORS.id, 'key')), VECTORS.key);
  assert.equal(hex(await deriveShareBits(VECTORS.id, 'name')), VECTORS.name);
  // This file seals as the service does: with a zero IV, the vectors' own bytes.
  const zero = new Uint8Array(12);
  assert.equal(hex(await seal(VECTORS.id, encode(VECTORS.manifest), `${SHARE_FORMAT} manifest`, zero)), VECTORS.manifestSealed);
  assert.equal(sha256(encode(VECTORS.pack)), VECTORS.packId);
  assert.equal(hex(await seal(VECTORS.id, encode(VECTORS.pack), `${SHARE_FORMAT} pack ${VECTORS.packId}`, zero)), VECTORS.packSealed);

  // The page opens the vector's manifest, and refuses it for what it holds (files, and no name or document), not as
  // bytes that do not open.
  const vector = Buffer.from(VECTORS.manifestSealed, 'hex');
  const unasked = async () => { throw new Error('no pack is asked for'); };
  await assert.rejects(openShare(VECTORS.id, { manifest: async () => body(vector), pack: unasked }),
    refusedAs(SHARE_DAMAGED, /names its document nothing/));
  // Under another id's key, sealed for a pack, or a byte changed, it does not open.
  await assert.rejects(openShare(newId(), { manifest: async () => body(vector), pack: unasked }), refusedAs(SHARE_DAMAGED, /manifest does not open/));
  const asPack = await seal(VECTORS.id, encode(VECTORS.manifest), `${SHARE_FORMAT} pack ${VECTORS.packId}`);
  await assert.rejects(openShare(VECTORS.id, { manifest: async () => body(asPack), pack: unasked }), refusedAs(SHARE_DAMAGED, /manifest does not open/));
  for (const at of [0, 11, 12, vector.length - 1]) {
    const changed = Buffer.from(vector);
    changed[at] ^= 1;
    await assert.rejects(openShare(VECTORS.id, { manifest: async () => body(changed), pack: unasked }),
      refusedAs(SHARE_DAMAGED, /manifest does not open/), `byte ${at}`);
  }
  // The vector's pack opens under its id: what it holds is then read as a file's gzip member, which it is not.
  const naming = { format: SHARE_FORMAT, name: 'part.stl', document: { kind: 'stl', name: 'part.stl', file: 'part.stl' },
    files: { 'part.stl': { sha256: sha256(encode(VECTORS.pack)), bytes: 10, at: [[VECTORS.packId, 0, 10]] } } };
  const manifest = await seal(VECTORS.id, encode(naming), `${SHARE_FORMAT} manifest`);
  const pack = async id => (id === VECTORS.packId ? body(Buffer.from(VECTORS.packSealed, 'hex')) : unasked());
  const client = await openShare(VECTORS.id, { manifest: async () => body(manifest), pack });
  await assert.rejects(client.resources.readBytes(client.document.file), refusedAs(SHARE_DAMAGED, /part\.stl is no whole gzip member/));
  client.dispose();
});

test("a share opens as the files in hand do: its document named by the share, each file's version its SHA-256", async () => {
  const stl = encode('solid part\nendsolid part\n');
  const share = await makeShare({ 'meshes/part.stl': stl });
  const { service, asked } = serve(share);
  const client = await openShare(share.id, service);
  assert.deepEqual([client.document.kind, client.document.name, client.document.file, client.file], ['stl', 'part.stl', 'meshes/part.stl', '/part.stl']);
  assert.deepEqual(client.document.files, [{ name: 'meshes/part.stl', size: stl.byteLength, version: sha256(stl) }]);
  // Its id is the share's for it: the same in every commit of the share, and of no path.
  const again = await openShare(share.id, serve(await makeShare({ 'meshes/part.stl': encode('solid other\nendsolid other\n') }, { id: share.id })).service);
  assert.equal(again.document.id, client.document.id);
  assert.notEqual(again.document.version, client.document.version);
  again.dispose();
  const entry = await client.resolveEntry('/part.stl');
  assert.deepEqual([entry.kind, entry.url, entry.bytes, entry.hash], ['stl', 'meshes/part.stl', stl.byteLength, client.document.version]);
  assert.deepEqual(new Uint8Array(await client.resources.readBytes(entry.url)), stl);
  assert.deepEqual(asked, share.packs, 'each pack once');
  // A worker is handed its own copy: what it detaches is never the next read's.
  const ticket = await client.resources.workerTicket(entry.url);
  structuredClone(ticket.bytes, { transfer: [ticket.bytes] });
  assert.deepEqual(new Uint8Array(await client.resources.readBytes(entry.url)), stl);
  client.dispose();
});

test("a share's files are read from the packs that hold them, one split over two, each pack fetched once", async () => {
  const files = { 'part.stl': noise(700, 1), 'parts/a.glb': noise(300, 2), 'meshes/b.stl': noise(900, 3), 'parts/empty.bin': new Uint8Array(0),
    'measure.json': encode({ version: 4 }) };
  const share = await makeShare(files, { packBytes: 512 });
  const split = Object.values(share.manifest.files).filter(entry => new Set(entry.at.map(([id]) => id)).size > 1);
  assert.ok(share.packs.length > 3 && split.length, `${share.packs.length} packs, ${split.length} files split`);
  const { service, asked } = serve(share);
  const shared = await openShareFiles(share.id, service);
  assert.deepEqual([shared.name, shared.document], ['part.stl', share.manifest.document]);
  assert.deepEqual([...shared.files], Object.entries(share.manifest.files).map(([path, file]) => [path, { bytes: file.bytes, sha256: file.sha256 }]));
  assert.deepEqual(await readAll(shared, Object.keys(files)), Object.values(files));
  assert.deepEqual([...asked].sort(), [...share.packs].sort(), 'each pack once');
  // Read again, every file comes from the packs held; a path that is none of the files is none.
  assert.deepEqual(await readAll(shared, Object.keys(files)), Object.values(files));
  assert.equal(asked.length, share.packs.length);
  assert.equal(await shared.read('parts/unlisted.glb'), null);
  shared.dispose();
});

test("a share's source travels beside its files: the page fetches no pack only the source names", async () => {
  // The document's files, then the source that made it in the same packs after them, as the command packs a model: the
  // last pack of the files goes on with the first of the source, and the rest of the source has packs of its own.
  const files = { 'part.stl': noise(700, 50), 'parts/a.glb': noise(300, 51) };
  const source = { 'part.py': noise(600, 53), 'lib/head.py': noise(900, 52), 'inputs/same.stl': files['part.stl'] };
  const share = await makeShare(files, { source, name: 'part', packBytes: 512 });
  // Two files of the same bytes, one among the files and one in the source: the same ranges.
  assert.deepEqual(share.manifest.source['inputs/same.stl'].at, share.manifest.files['part.stl'].at);
  const theirs = packsOf(share.manifest.files);
  const only = [...packsOf(share.manifest.source)].filter(pack => !theirs.has(pack));
  assert.ok(only.length >= 2 && [...packsOf(share.manifest.source)].some(pack => theirs.has(pack)), 'a pack of both, and packs of the source alone');
  const { service, asked } = serve(share);
  const shared = await openShareFiles(share.id, service);
  assert.deepEqual(await readAll(shared, Object.keys(files)), Object.values(files));
  // Asked for a file of the source, the share has no such file among its files, and fetches nothing for it.
  assert.equal(await shared.read('lib/head.py'), null);
  await settled();
  assert.deepEqual([...asked].sort(), [...theirs].sort(), 'every pack of the files once, and none of the source alone');
  shared.dispose();
  const client = await openShare(share.id, serve(share).service);
  await assert.rejects(client.resources.readBytes('lib/head.py'), error => error.status === 404);
  client.dispose();
});

test("the packs of the document's own file are fetched ahead, six at a time, and a read takes its pack ahead of the rest", async () => {
  const own = noise(6000, 9);
  const others = Object.fromEntries(Array.from({ length: 3 }, (_, index) => [`parts/${index}.glb`, noise(200 + index, 10 + index)]));
  const share = await makeShare({ 'part.stl': own, ...others }, { packBytes: 512 });
  const ownPacks = [...new Set(share.manifest.files['part.stl'].at.map(([id]) => id))];
  assert.ok(ownPacks.length > SHARE_PREFETCH + 2, `${ownPacks.length} packs of its own file`);
  const { service, asked, release, asks, most } = serve(share, { hold: true });
  const shared = await openShareFiles(share.id, service);
  await asks(SHARE_PREFETCH);
  await settled();
  // As soon as the manifest is read, six of its own file's packs at once, in order; none of another file's.
  assert.deepEqual(asked, ownPacks.slice(0, SHARE_PREFETCH));
  // A read of another file: its pack goes next, and the read waits for it alone.
  const last = Object.keys(others).at(-1);
  const lastPack = share.manifest.files[last].at.at(-1)[0];
  let read = null;
  const reading = shared.read(last).then(bytes => { read = bytes; });
  await settled();
  assert.equal(asked.length, SHARE_PREFETCH, 'no seventh pack at once');
  release(ownPacks[0]);
  await asks(SHARE_PREFETCH + 1);
  assert.ok(share.manifest.files[last].at.some(([id]) => id === asked.at(-1)), 'the read\'s pack next');
  for (const id of share.manifest.files[last].at.map(([pack]) => pack)) release(id);
  await reading;
  assert.deepEqual(read, others[last]);
  // The rest come in their turn, each once, never more than six at a time.
  for (const id of share.packs) release(id);
  assert.deepEqual(await shared.read('part.stl'), own);
  await settled();
  assert.ok(asked.includes(lastPack));
  assert.equal(new Set(asked).size, asked.length, 'each pack once');
  assert.ok(ownPacks.every(id => asked.includes(id)));
  assert.ok(most() <= SHARE_PREFETCH, `${most()} at once`);
  shared.dispose();
});

test('a share closed stops what it fetches ahead and what its reads wait for', async () => {
  const share = await makeShare({ 'part.stl': noise(4000, 30), 'parts/a.glb': noise(300, 31) }, { packBytes: 256 });
  const closed = serve(share, { hold: true });
  const shared = await openShareFiles(share.id, closed.service);
  await closed.asks(SHARE_PREFETCH);
  const waiting = shared.read('parts/a.glb');
  shared.dispose();
  await assert.rejects(waiting, error => error.name === 'AbortError');
  assert.ok(closed.asked.every(id => closed.signals.get(id)?.aborted));
  await assert.rejects(shared.read('part.stl'), error => error.name === 'AbortError');
  // Stopped as it opens: the manifest's read is stopped, and nothing is fetched.
  const controller = new AbortController();
  controller.abort();
  const stopped = serve(share, { hold: true });
  await assert.rejects(openShare(share.id, stopped.service, { signal: controller.signal }), error => error.name === 'AbortError');
  assert.deepEqual(stopped.asked, []);
});

test('a manifest that does not open or is not one, and a file not as it says, are a damaged link', async () => {
  const files = { 'part.stl': noise(400, 4), 'parts/a.glb': noise(300, 5) };
  const share = await makeShare(files, { packBytes: 256, source: { 'part.py': noise(100, 6) } });
  const sealedAs = async manifest => body(await seal(share.id, encode(manifest), `${SHARE_FORMAT} manifest`));
  const opening = (manifest, pack = serve(share).service.pack) => openShareFiles(share.id, { manifest: async () => manifest, pack });
  // Not JSON, and not a share's manifest, each saying what.
  await assert.rejects(opening(await sealedAs('{"format":')), refusedAs(SHARE_DAMAGED, /not JSON/));
  const entry = share.manifest.files['part.stl'];
  const withFile = (path, value) => ({ ...share.manifest, files: { ...share.manifest.files, [path]: value } });
  const withSource = (path, value) => ({ ...share.manifest, source: { ...share.manifest.source, [path]: value } });
  const withDocument = change => ({ ...share.manifest, document: { ...share.manifest.document, ...change } });
  const without = member => Object.fromEntries(Object.entries(share.manifest).filter(([name]) => name !== member));
  const shapes = {
    'an array': [[], /not an object/],
    'another format': [{ ...share.manifest, format: 'cad-share/2' }, /"cad-share\/2", not cad-share\/3/],
    // What an earlier layout held: a view of its own, a script and what built it.
    ...Object.fromEntries(['view', 'entry', 'made', 'key'].map(member => [`a member ${member}`,
      [{ ...share.manifest, [member]: {} }, new RegExp(`holds "${member}", which a share's manifest does not`)]])),
    'no files': [without('files'), /lists no files/],
    'files that are a list': [{ ...share.manifest, files: [] }, /lists no files/],
    'a source that is a list': [{ ...share.manifest, source: [] }, /lists its source as no map of files/],
    'no name': [without('name'), /names its document nothing, not 1 to 200 characters/],
    'an empty name': [{ ...share.manifest, name: '' }, /names its document "", not 1 to 200 characters/],
    'a name too long': [{ ...share.manifest, name: 'x'.repeat(201) }, /not 1 to 200 characters/],
    'a name with a control character': [{ ...share.manifest, name: 'part\n.stl' }, /not 1 to 200 characters of text/],
    'a name of no text': [{ ...share.manifest, name: 'part\ud800' }, /not 1 to 200 characters of text/],
    'no document': [without('document'), /names no document among its files/],
    'a document of no kind': [withDocument({ kind: 'STL' }), /names no document among its files/],
    'a document with no name': [withDocument({ name: '' }), /names no document among its files/],
    'a document whose file is none of its files': [withDocument({ file: 'gone.stl' }), /names no document among its files/],
    'a document whose file is of the source alone': [withDocument({ file: 'part.py' }), /names no document among its files/],
    'a document with an id': [withDocument({ id: 'x' }), /names no document among its files/],
    'a robot whose urdf is none of its files': [withDocument({ urdf: 'gone.urdf' }), /says of its robot what no robot's files are/],
    'a robot whose packages are no paths': [withDocument({ packages: { arm: 1 } }), /says of its robot/],
    'a robot whose references are a list': [withDocument({ references: [] }), /says of its robot/],
    'a robot whose left out files are no list': [withDocument({ leftOut: {} }), /says of its robot/],
    'a robot whose left out file says no reason': [withDocument({ leftOut: [{ name: 'a.stl' }] }), /says of its robot/],
    // 200,000 files at most, counted over both maps (each refused for its count before its shape is read).
    'too many files over both maps': [{ ...share.manifest,
      files: { ...share.manifest.files, ...Object.fromEntries(Array.from({ length: 100_000 }, (_, index) => [`v${index}`, 0])) },
      source: Object.fromEntries(Array.from({ length: 100_000 }, (_, index) => [`f${index}`, 0])) }, /lists 200002 files, more than 200000/],
    'a path with ..': [withFile('parts/../x', entry), /in its files, which is no path inside a folder/],
    'an absolute path': [withFile('/etc/passwd', entry), /no path inside a folder/],
    'an empty segment': [withFile('parts//x', entry), /no path inside a folder/],
    'a path too long': [withFile(`parts/${'x'.repeat(1020)}`, entry), /no path inside a folder/],
    'no digest': [withFile('x', { ...entry, sha256: 'ABC' }), /gives "x" in its files no SHA-256, size and ranges/],
    'a size below zero': [withFile('x', { ...entry, bytes: -1 }), /no SHA-256, size and ranges/],
    'no ranges': [withFile('x', { ...entry, at: [] }), /no SHA-256, size and ranges/],
    'a range of no pack': [withFile('x', { ...entry, at: [['pack', 0, 1]] }), /no SHA-256, size and ranges/],
    'a range at no whole offset': [withFile('x', { ...entry, at: [[entry.at[0][0], 0.5, 1]] }), /no SHA-256, size and ranges/],
    // The source keeps the files' rules, though the page reads none of it; and no path is of both.
    'a source file outside its folder': [withSource('../part.py', entry), /in its source, which is no path inside a folder/],
    'an absolute source file': [withSource('C:/part.py', entry), /in its source, which is no path inside a folder/],
    'a source file with no ranges': [withSource('lib/head.py', { ...entry, at: [] }), /gives "lib\/head\.py" in its source no SHA-256/],
    'a path of both': [withSource('part.stl', entry), /names "part\.stl" in its files and in its source/],
    // The names `cad share`, the service and `cad import` hold a path to, the page too: no stream's ":", nothing that
    // does not print, no version control's folder, no repository's bare form.
    ...Object.fromEntries(['lib/a:b.stl', 'a\u0007.stl', 'a\u2028.stl', 'a\u00a0.stl', 'a\u200b.stl', '.git/config', 'x/.GIT./HEAD',
      'GIT~1/config', '.hg/hgrc'].map(path => [`a path ${JSON.stringify(path)}`, [withFile(path, entry), /no path inside a folder/]])),
    'a repository\'s bare form': [{ ...share.manifest, source: { ...share.manifest.source, HEAD: entry, 'objects/a': entry, 'refs/b': entry } },
      /names "HEAD" beside objects and refs/],
    // What a source never holds: a hidden file, compiled code, what Python runs at start-up or an agent reads as its
    // instructions, a name Windows cannot hold.
    ...Object.fromEntries(['.env', 'lib/.cache/a.py', 'CLAUDE.md', 'claude.local.md', 'AGENTS.override.md', 'WARP.md',
      '__pycache__/a.cpython-312.pyc', 'a.pyc', 'x.pth', 'sitecustomize.py', 'aux.py', 'lib/nul.txt', 'a.', 'b '].map(path =>
      [`a source file ${JSON.stringify(path)}`, [withSource(path, entry), /in its source, which no source holds/]])),
    'a source beside no model': [{ ...withSource('lib/head.py', entry), document: { kind: 'stl', name: 'part.stl', file: 'part.stl' } },
      /lists a source beside no model/],
  };
  for (const [what, [manifest, said]] of Object.entries(shapes)) await assert.rejects(opening(await sealedAs(manifest)), refusedAs(SHARE_DAMAGED, said), what);
  // Each path judged as `cad share`, `cad import` and the service judge it: one table, which their tests read too.
  const { names, collisions } = JSON.parse(readFileSync(new URL('../../../../apps/share/src/share-names.json', import.meta.url), 'utf8'));
  for (const [path, taken, source] of names) {
    for (const [manifest, held, where] of [[withFile(`x/${path}`, entry), taken, 'files'], [withSource(path, entry), source, 'source']]) {
      const opened = opening(await sealedAs(manifest));
      if (held) (await opened).dispose();
      else await assert.rejects(opened, refusedAs(SHARE_DAMAGED, /./), `${JSON.stringify(path)} in its ${where}`);
    }
  }
  // Two paths one file where a system compares names without their case: the table's pairs, and across the maps.
  for (const [first, second, collide] of collisions) {
    const opened = opening(await sealedAs({ ...share.manifest, files: { ...share.manifest.files, [`c/${first}`]: entry, [`c/${second}`]: entry } }));
    if (collide) await assert.rejects(opened, refusedAs(SHARE_DAMAGED, /one file where a system compares names without their case/), `${first} ${second}`);
    else (await opened).dispose();
  }
  await assert.rejects(opening(await sealedAs(withSource('Part.stl', entry))), refusedAs(SHARE_DAMAGED, /one file where a system compares names without their case/));
  // At its limits it is a share: a name of 200 characters (each one code point, however many UTF-16 units it takes), a
  // robot's document with all it may say, and no source.
  const robot = { kind: 'urdf', name: '🧩'.repeat(200), file: 'part.stl', urdf: 'parts/a.glb', packages: { arm: '..' },
    references: { '/opt/a.glb': 'parts/a.glb' }, leftOut: [{ name: '../tip.stl', reason: 'outside', said: 'left out, outside the project' }] };
  const limits = { ...without('source'), name: '🧩'.repeat(200), document: robot };
  const opened = await opening(await sealedAs(limits));
  assert.deepEqual(opened.document, robot);
  opened.dispose();

  // A file whose bytes are not the manifest's: another digest, another size, a range past its pack, a pack that does
  // not open, ranges that are no gzip member. Its read refuses it.
  const pack = entry.at[0][0];
  const lying = {
    'another digest': [listed => ({ ...listed, sha256: sha256(encode('other')) }), /SHA-256 differs/],
    'more bytes than it says': [listed => ({ ...listed, bytes: listed.bytes - 1 }), /holds more than the \d+ bytes/],
    'fewer bytes than it says': [listed => ({ ...listed, bytes: listed.bytes + 1 }), /is \d+ bytes; the share's manifest says \d+/],
    'a range past its pack': [listed => ({ ...listed, at: [[pack, 1 << 20, 10]] }), /past the end of the pack/],
    'no gzip member': [listed => ({ ...listed, at: [[pack, 1, 40]] }), /no whole gzip member/],
    // A size no packed bytes inflate to (gigabytes from a few dozen bytes): refused before anything is allocated.
    'gigabytes from its few bytes': [listed => ({ ...listed, bytes: 2 ** 33 }), /more than its \d+ packed bytes can hold/],
    'a size just past what deflate reaches': [listed => ({ ...listed, bytes: listed.at.reduce((sum, [, , length]) => sum + length, 0) * 1032 + 1025 }),
      /more than its \d+ packed bytes can hold/],
  };
  for (const [what, [lie, said]] of Object.entries(lying)) {
    const shared = await opening(await sealedAs(withFile('part.stl', lie(entry))));
    await assert.rejects(shared.read('part.stl'), refusedAs(SHARE_DAMAGED, said), what);
    shared.dispose();
  }
  // A file the packs can hold but this device cannot read: refused as too large, before anything is inflated.
  const shared = await opening(await sealedAs(share.manifest));
  Object.assign(globalThis, { __cadgenPerf: true, __cadViewCoreBudget: Math.max(1, entry.bytes - 1) });
  try {
    await assert.rejects(shared.read('part.stl'), refusedAs(SHARE_TOO_LARGE, /more than this device lets the page read/));
    shared.dispose();
  } finally {
    delete globalThis.__cadgenPerf;
    delete globalThis.__cadViewCoreBudget;
  }
  const resealed = new Map(share.sealed);
  resealed.set(pack, await seal(share.id, new Uint8Array(64), `${SHARE_FORMAT} pack ${share.packs.at(-1)}`));
  const elsewhere = await opening(body(share.sealedManifest), serve({ ...share, sealed: resealed }).service.pack);
  await assert.rejects(elsewhere.read('part.stl'), refusedAs(SHARE_DAMAGED, new RegExp(`pack ${pack} does not open`)));
  elsewhere.dispose();
  // An address that is no share's opens nothing.
  await assert.rejects(openShare('not-a-share', serve(share).service), refusedAs(SHARE_DAMAGED, /names no share/));
});

test("the service's answer is said as it is, a pack it did not give is asked for again, and a document this viewer does not open says so", async () => {
  const files = { 'part.stl': noise(300, 6), 'parts/a.glb': noise(300, 7) };
  const share = await makeShare(files, { each: true });
  // The host's read of the manifest says why it has none (a share the service has none of, a refusal, no network).
  const gone = Object.assign(new Error('This shared model has expired or was deleted.'), { code: 'share-gone', status: 404 });
  const asked = [];
  await assert.rejects(openShare(share.id, { manifest: async () => { throw gone; }, pack: async id => { asked.push(id); } }), error => error === gone);
  assert.deepEqual(asked, []);

  // A pack it did not give: the share is not damaged, and the next read asks again.
  const later = new Map(share.sealed);
  const glb = share.manifest.files['parts/a.glb'].at[0][0];
  later.delete(glb);
  const { service, asked: fetched } = serve({ ...share, sealed: later });
  const shared = await openShareFiles(share.id, service);
  const failure = await shared.read('parts/a.glb').catch(error => error);
  assert.ok(refusedAs(SHARE_UNAVAILABLE, /parts\/a\.glb could not be fetched: .*404/)(failure), String(failure));
  assert.equal(failure.cause.status, 404);
  later.set(glb, share.sealed.get(glb));
  assert.deepEqual(await shared.read('parts/a.glb'), files['parts/a.glb']);
  assert.ok(fetched.filter(id => id === glb).length >= 2, 'asked again');
  shared.dispose();

  // A document of a kind this viewer has no reader for, or whose files its reader refuses, opens nothing, saying why.
  const pdf = await makeShare({ 'part.pdf': encode('%PDF') }, { document: { kind: 'pdf', name: 'part.pdf', file: 'part.pdf' } });
  await assert.rejects(openShare(pdf.id, serve(pdf).service), refusedAs(SHARE_UNSUPPORTED, /opens no pdf/));
  const glbNaming = (() => {
    const json = JSON.stringify({ asset: { version: '2.0' }, buffers: [{ uri: 'gone.bin', byteLength: 4 }] }).padEnd(76, ' ');
    const bytes = new Uint8Array(20 + json.length);
    const view = new DataView(bytes.buffer);
    view.setUint32(0, 0x46546C67, true); view.setUint32(4, 2, true); view.setUint32(8, bytes.byteLength, true);
    view.setUint32(12, json.length, true); view.setUint32(16, 0x4E4F534A, true);
    bytes.set(encode(json), 20);
    return bytes;
  })();
  const naming = await makeShare({ 'hand.glb': glbNaming }, { document: { kind: 'glb', name: 'hand.glb', file: 'hand.glb' } });
  await assert.rejects(openShare(naming.id, serve(naming).service), refusedAs(SHARE_UNSUPPORTED, /names gone\.bin, and no file is at gone\.bin/));
});

test("a share's address is its id alone as the path; a delete secret after the # makes it the delete page", () => {
  const id = 'AbCdEfGhIjKlMnOpQrSt_-';
  const secret = Buffer.from(new Uint8Array(32).fill(7)).toString('base64url');
  assert.deepEqual(readShareAddress(`https://cad.example/${id}`), { id });
  assert.deepEqual(readShareAddress(`http://127.0.0.1:8080/${id}#delete=${secret}`), { id, deleteSecret: secret });
  assert.deepEqual(readShareAddress(`https://cad.example/${id}#delete=`), { id, deleteSecret: '' });
  // Whatever else follows the id is passed over: a key a link once carried, a fragment cut short.
  for (const href of [`https://cad.example/${id}#key=${secret}`, `https://cad.example/${id}#`, `https://cad.example/${id}#k=1`,
    `https://cad.example/${id}?from=mail`]) assert.deepEqual(readShareAddress(href), { id }, href);
  for (const href of [
    `https://cad.example/${id}/`, `https://cad.example/x/${id}`, `https://cad.example/${id}x`, `https://cad.example/${id.slice(1)}`,
    `https://cad.example/${id.replace('_', '.')}`, 'https://cad.example/', 'https://cad.example/1024a2f2-2b65-5151-8299-282973f2a9fc',
    `https://cad.example/?share=${id}#delete=${secret}`,
  ]) assert.equal(readShareAddress(href), null, href);
  assert.equal(isShareSecret(secret), true);
  for (const value of ['', secret.slice(1), `${secret}=`, `${secret.slice(0, 42)}/`, null]) assert.equal(isShareSecret(value), false, String(value));
});
