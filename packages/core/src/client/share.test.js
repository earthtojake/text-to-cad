import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash, webcrypto } from 'node:crypto';
import test from 'node:test';
import { gzipSync } from 'node:zlib';
import { FILE_FORMAT, openHosted, SHARE_DAMAGED, SHARE_TOO_LARGE, SHARE_PREFETCH, SHARE_UNAVAILABLE,
  SHARE_UNSUPPORTED } from './share.js';

const encode = value => new TextEncoder().encode(typeof value === 'string' ? value : JSON.stringify(value));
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

/**
 * A share of a document's files (`files`, path to bytes, the document's own first) and the source that made it
 * (`source`, after them) as the command packs one: each file's gzip member back to back in packs closed at
 * `packBytes` (a member that does not fit the room left goes on into the next pack), or in a pack of its own each
 * (`each`), a file whose SHA-256 is one already placed given that one's ranges; each pack named by its SHA-256; the
 * manifest naming the document (`document`, by default an STL's, the first of the files) and every file's ranges.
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
  const manifest = { format: FILE_FORMAT, name, document: document ?? { kind: source ? 'xbf' : 'stl', name: first.split('/').pop(), file: first }, ...placed };
  const stored = new Map(packs.map((pack, index) => [ids[index], pack]));
  return { id, manifest, packs: ids, stored };
}
/** The packs a manifest's map of files (`files`, `source`) names. */
const packsOf = map => new Set(Object.values(map).flatMap(file => file.at.map(([pack]) => pack)));

/**
 * A stand-in for the hosted service's reads of `share` (its one revision): what it was asked, by pack id in order, and
 * how many at most at once. With `hold`, a pack is answered only once `release(id)` lets it go.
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
    manifest: async () => ({ revision: '1', manifest: encode(share.manifest) }),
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
        const stored = share.stored.get(id);
        if (!stored) throw Object.assign(new Error('The service answered 404 to a pack of the shared model\'s request.'), { status: 404 });
        return body(stored);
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
/** Share `share` opened by the page, as `/p/<id>` opens it, over `service`. */
const openShare = (share, service, options = {}) => openHosted({ kind: 'share', id: share.id }, service, options);
const readAll = async (client, paths) => Promise.all(paths.map(path => client.document.read(path)));

test("a share opens as the files in hand do: its document named by the share, each file's version its SHA-256", async () => {
  const stl = encode('solid part\nendsolid part\n');
  const share = await makeShare({ 'meshes/part.stl': stl });
  const { service, asked } = serve(share);
  const client = await openShare(share, service);
  assert.deepEqual([client.document.kind, client.document.name, client.document.file, client.file], ['stl', 'part.stl', 'meshes/part.stl', '/part.stl']);
  assert.deepEqual(client.document.files, [{ name: 'meshes/part.stl', size: stl.byteLength, version: sha256(stl) }]);
  // Its id is the share's for it: the same in every commit of the share, and of no path.
  const again = await openShare(share, serve(await makeShare({ 'meshes/part.stl': encode('solid other\nendsolid other\n') }, { id: share.id })).service);
  assert.equal(again.document.id, client.document.id);
  assert.notEqual(again.document.version, client.document.version);
  again.dispose();
  const opened = await client.documents.open('/part.stl');
  assert.deepEqual([opened, opened.kind, opened.files[0].size], [client.document, 'stl', stl.byteLength]);
  assert.deepEqual(await client.document.read('meshes/part.stl'), stl);
  assert.deepEqual(asked, share.packs, 'each pack once');
  // A read lends the share's own bytes, the same to every reader: one reads them and never detaches them.
  assert.equal(await client.document.read('meshes/part.stl'), await client.document.read('meshes/part.stl'));
  client.dispose();
});

test("a share's file is read from the packs that hold it, split over several, each pack fetched once", async () => {
  const files = { 'part.stl': noise(1500, 1) };
  const share = await makeShare(files, { packBytes: 512 });
  assert.ok(share.packs.length >= 3, `${share.packs.length} packs`);
  const { service, asked } = serve(share);
  const shared = await openShare(share, service);
  assert.deepEqual([shared.document.name, shared.document.file], ['part.stl', 'part.stl']);
  assert.deepEqual(shared.document.files, Object.entries(share.manifest.files).map(([path, file]) => ({ name: path, size: file.bytes, version: file.sha256 })));
  assert.deepEqual(await readAll(shared, Object.keys(files)), Object.values(files));
  assert.deepEqual([...asked].sort(), [...share.packs].sort(), 'each pack once');
  // Read again, the file comes from the packs held; a path that is none of the files is none.
  assert.deepEqual(await readAll(shared, Object.keys(files)), Object.values(files));
  assert.equal(asked.length, share.packs.length);
  await assert.rejects(shared.document.read('parts/unlisted.glb'), error => error.status === 404);
  shared.dispose();
});

test("a share's source travels beside its files: the page fetches no pack only the source names", async () => {
  // The document's files, then the source that made it in the same packs after them, as the command packs a model: the
  // last pack of the files goes on with the first of the source, and the rest of the source has packs of its own.
  const files = { 'part.xbf': noise(1000, 50) };
  const source = { 'part.py': noise(600, 53), 'lib/head.py': noise(900, 52), 'inputs/same.xbf': files['part.xbf'] };
  const share = await makeShare(files, { source, name: 'part', packBytes: 512 });
  // Two files of the same bytes, one among the files and one in the source: the same ranges.
  assert.deepEqual(share.manifest.source['inputs/same.xbf'].at, share.manifest.files['part.xbf'].at);
  const theirs = packsOf(share.manifest.files);
  const only = [...packsOf(share.manifest.source)].filter(pack => !theirs.has(pack));
  assert.ok(only.length >= 2 && [...packsOf(share.manifest.source)].some(pack => theirs.has(pack)), 'a pack of both, and packs of the source alone');
  const { service, asked } = serve(share);
  const shared = await openShare(share, service);
  assert.deepEqual(await readAll(shared, Object.keys(files)), Object.values(files));
  // Asked for a file of the source, the share has no such file among its files, and fetches nothing for it.
  await assert.rejects(shared.document.read('lib/head.py'), error => error.status === 404);
  await settled();
  assert.deepEqual([...asked].sort(), [...theirs].sort(), 'every pack of the files once, and none of the source alone');
  shared.dispose();
});

test("the packs of the document's own file are fetched ahead, six at a time, in order", async () => {
  const own = noise(6000, 9);
  const share = await makeShare({ 'part.stl': own }, { packBytes: 512 });
  const ownPacks = [...new Set(share.manifest.files['part.stl'].at.map(([id]) => id))];
  assert.ok(ownPacks.length > SHARE_PREFETCH + 2, `${ownPacks.length} packs of its own file`);
  const { service, asked, release, asks, most } = serve(share, { hold: true });
  const shared = await openShare(share, service);
  await asks(SHARE_PREFETCH);
  await settled();
  // As soon as the manifest is read, six of its own file's packs at once, in order.
  assert.deepEqual(asked, ownPacks.slice(0, SHARE_PREFETCH));
  // A read of the file waits for them, and no seventh pack is asked for at once.
  const reading = shared.document.read('part.stl');
  await settled();
  assert.equal(asked.length, SHARE_PREFETCH, 'no seventh pack at once');
  release(ownPacks[0]);
  await asks(SHARE_PREFETCH + 1);
  assert.equal(asked.at(-1), ownPacks[SHARE_PREFETCH], 'the next in its turn');
  // The rest come in their turn, each once, never more than six at a time.
  for (const id of share.packs) release(id);
  assert.deepEqual(await reading, own);
  await settled();
  assert.equal(new Set(asked).size, asked.length, 'each pack once');
  assert.ok(ownPacks.every(id => asked.includes(id)));
  assert.ok(most() <= SHARE_PREFETCH, `${most()} at once`);
  shared.dispose();
});

test('a share closed stops what it fetches ahead and what its reads wait for', async () => {
  const share = await makeShare({ 'part.stl': noise(4000, 30) }, { packBytes: 256 });
  const closed = serve(share, { hold: true });
  const shared = await openShare(share, closed.service);
  await closed.asks(SHARE_PREFETCH);
  const waiting = shared.document.read('part.stl');
  shared.dispose();
  await assert.rejects(waiting, error => error.name === 'AbortError');
  assert.ok(closed.asked.every(id => closed.signals.get(id)?.aborted));
  await assert.rejects(shared.document.read('part.stl'), error => error.name === 'AbortError');
  // Stopped as it opens: the manifest's read is stopped, and nothing is fetched.
  const controller = new AbortController();
  controller.abort();
  const stopped = serve(share, { hold: true });
  await assert.rejects(openShare(share, stopped.service, { signal: controller.signal }), error => error.name === 'AbortError');
  assert.deepEqual(stopped.asked, []);
});

test('a manifest that is not one, and a file not as it says, are a damaged link', async () => {
  const files = { 'part.stl': noise(400, 4), 'parts/a.glb': noise(300, 5) };
  const share = await makeShare(files, { packBytes: 256, source: { 'part.py': noise(100, 6) } });
  const opening = (manifest, pack = serve(share).service.pack) => openShare(share, { manifest: async () => ({ revision: '1', manifest: encode(manifest) }), pack });
  // Not JSON, and not a share's manifest, each saying what.
  await assert.rejects(opening('{"format":'), refusedAs(SHARE_DAMAGED, /not JSON/));
  const entry = share.manifest.files['part.stl'];
  const withFile = (path, value) => ({ ...share.manifest, files: { ...share.manifest.files, [path]: value } });
  const withSource = (path, value) => ({ ...share.manifest, source: { ...share.manifest.source, [path]: value } });
  const withDocument = change => ({ ...share.manifest, document: { ...share.manifest.document, ...change } });
  const without = member => Object.fromEntries(Object.entries(share.manifest).filter(([name]) => name !== member));
  const shapes = {
    'an array': [[], /not an object/],
    'another format': [{ ...share.manifest, format: 'cad-share/2' }, /"cad-share\/2", not cad-file\/1/],
    // What an earlier layout held: a view of its own, a script and what built it.
    ...Object.fromEntries(['view', 'entry', 'made', 'key'].map(member => [`a member ${member}`,
      [{ ...share.manifest, [member]: {} }, new RegExp(`holds "${member}", which a document's manifest does not`)]])),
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
    // The names `cad push`, the service and `cad clone` hold a path to, the page too: no stream's ":", nothing that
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
  for (const [what, [manifest, said]] of Object.entries(shapes)) await assert.rejects(opening(manifest), refusedAs(SHARE_DAMAGED, said), what);
  // Each path judged as `cad push`, `cad clone` and the service judge it: one table, which their tests read too.
  const { names, collisions } = JSON.parse(readFileSync(new URL('../../../../apps/share/src/share-names.json', import.meta.url), 'utf8'));
  for (const [path, taken, source] of names) {
    for (const [manifest, held, where] of [[withFile(`x/${path}`, entry), taken, 'files'], [withSource(path, entry), source, 'source']]) {
      const opened = opening(manifest);
      if (held) (await opened).dispose();
      else await assert.rejects(opened, refusedAs(SHARE_DAMAGED, /./), `${JSON.stringify(path)} in its ${where}`);
    }
  }
  // Two paths one file where a system compares names without their case: the table's pairs, and across the maps.
  for (const [first, second, collide] of collisions) {
    const opened = opening({ ...share.manifest, files: { ...share.manifest.files, [`c/${first}`]: entry, [`c/${second}`]: entry } });
    if (collide) await assert.rejects(opened, refusedAs(SHARE_DAMAGED, /one file where a system compares names without their case/), `${first} ${second}`);
    else (await opened).dispose();
  }
  await assert.rejects(opening(withSource('Part.stl', entry)), refusedAs(SHARE_DAMAGED, /one file where a system compares names without their case/));
  // At its limits it is a share: a name of 200 characters (each one code point, however many UTF-16 units it takes), a
  // robot's document with all it may say, and no source.
  const robot = { kind: 'urdf', name: '🧩'.repeat(200), file: 'part.stl', urdf: 'parts/a.glb', packages: { arm: '..' },
    references: { '/opt/a.glb': 'parts/a.glb' }, leftOut: [{ name: '../tip.stl', reason: 'outside', said: 'left out, outside the project' }] };
  const limits = { ...without('source'), name: '🧩'.repeat(200), document: robot };
  const opened = await opening(limits);
  const { kind, file, urdf, packages, references, leftOut } = robot;
  assert.deepEqual([opened.document.kind, opened.document.file, opened.document.facts], [kind, file, { urdf, packages, references, leftOut }]);
  opened.dispose();

  // A file whose bytes are not the manifest's: another digest, another size, a range past its pack, ranges that are no
  // gzip member. Its read refuses it.
  const pack = entry.at[0][0];
  const lying = {
    'another digest': [listed => ({ ...listed, sha256: sha256(encode('other')) }), /SHA-256 differs/],
    'more bytes than it says': [listed => ({ ...listed, bytes: listed.bytes - 1 }), /holds more than the \d+ bytes/],
    'fewer bytes than it says': [listed => ({ ...listed, bytes: listed.bytes + 1 }), /is \d+ bytes; the document's manifest says \d+/],
    'a range past its pack': [listed => ({ ...listed, at: [[pack, 1 << 20, 10]] }), /past the end of the pack/],
    'no gzip member': [listed => ({ ...listed, at: [[pack, 1, 40]] }), /no whole gzip member/],
    // A size no packed bytes inflate to (gigabytes from a few dozen bytes): refused before anything is allocated.
    'gigabytes from its few bytes': [listed => ({ ...listed, bytes: 2 ** 33 }), /more than its \d+ packed bytes can hold/],
    'a size just past what deflate reaches': [listed => ({ ...listed, bytes: listed.at.reduce((sum, [, , length]) => sum + length, 0) * 1032 + 1025 }),
      /more than its \d+ packed bytes can hold/],
  };
  for (const [what, [lie, said]] of Object.entries(lying)) {
    const shared = await opening(withFile('part.stl', lie(entry)));
    await assert.rejects(shared.document.read('part.stl'), refusedAs(SHARE_DAMAGED, said), what);
    shared.dispose();
  }
  // A file the packs can hold but this device cannot read: refused as too large, before anything is inflated.
  const shared = await opening(share.manifest);
  Object.assign(globalThis, { __cadgenPerf: true, __cadViewCoreBudget: Math.max(1, entry.bytes - 1) });
  try {
    await assert.rejects(shared.document.read('part.stl'), refusedAs(SHARE_TOO_LARGE, /more than this device lets the page read/));
    shared.dispose();
  } finally {
    delete globalThis.__cadgenPerf;
    delete globalThis.__cadViewCoreBudget;
  }
  // An address that is no share's opens nothing.
  await assert.rejects(openShare({ id: 'not-a-share' }, serve(share).service), refusedAs(SHARE_DAMAGED, /names no document/));
});

test("the service's answer is said as it is, a pack it did not give is asked for again, and a document this viewer does not open says so", async () => {
  const files = { 'part.stl': noise(300, 6) };
  const share = await makeShare(files, { each: true });
  // The host's read of the manifest says why it has none (a share the service has none of, a refusal, no network).
  const gone = Object.assign(new Error('This shared model has expired or was deleted.'), { code: 'share-gone', status: 404 });
  const asked = [];
  await assert.rejects(openShare(share, { manifest: async () => { throw gone; }, pack: async id => { asked.push(id); } }), error => error === gone);
  assert.deepEqual(asked, []);

  // A pack it did not give: the share is not damaged, and the next read asks again.
  const later = new Map(share.stored);
  const stl = share.manifest.files['part.stl'].at[0][0];
  later.delete(stl);
  const { service, asked: fetched } = serve({ ...share, stored: later });
  const shared = await openShare(share, service);
  const failure = await shared.document.read('part.stl').catch(error => error);
  assert.ok(refusedAs(SHARE_UNAVAILABLE, /part\.stl could not be fetched: .*404/)(failure), String(failure));
  assert.equal(failure.cause.status, 404);
  later.set(stl, share.stored.get(stl));
  assert.deepEqual(await shared.document.read('part.stl'), files['part.stl']);
  assert.ok(fetched.filter(id => id === stl).length >= 2, 'asked again');
  shared.dispose();

  // A document of a kind this viewer has no reader for, or whose files its reader refuses, opens nothing, saying why.
  const pdf = await makeShare({ 'part.pdf': encode('%PDF') }, { document: { kind: 'pdf', name: 'part.pdf', file: 'part.pdf' } });
  await assert.rejects(openShare(pdf, serve(pdf).service), refusedAs(SHARE_UNSUPPORTED, /opens no pdf/));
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
  await assert.rejects(openShare(naming, serve(naming).service), refusedAs(SHARE_UNSUPPORTED, /names gone\.bin, and no file is at gone\.bin/));
});
