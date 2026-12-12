// The one client of a server's pieces of kernel documents (`derivedClient.js`), over a stand-in for a server's route
// (a local viewer's `/api/derived`, answering as `cad/_viewer/derived.py` does): pieces are read many in one GET, in
// the order asked, as many as an address holds, an answer cut short asked on; a store that makes what it lacks is
// asked of one document's version, asked again for what it is making until it is made, and fails a read it refuses;
// any other server that does not answer, or refuses this page's pieces, answers nothing and is not asked again, never
// failing a read; and the names and answers `lib/xbf/derived-wire.json` holds every server to are what this client
// and the page's names read and make.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { DOCUMENT_UNREADABLE } from './unreadable.js';
import { derivedId, xbfStem } from './xbf/xbfDocument.js';
import { ANSWER_MOST, createDerivedClient, createEngineDerived, DERIVED, DERIVED_NOT_OFFERED, readDerivedAnswer, readDerivedStream } from './derivedClient.js';

const WIRE = JSON.parse(readFileSync(new URL('./xbf/derived-wire.json', import.meta.url), 'utf8'));

const NONE = 0xFFFFFFFF;
const LATER = 0xFFFFFFFE;
const bytes = text => new TextEncoder().encode(text).buffer;
const text = buffer => (buffer === undefined ? undefined : new TextDecoder().decode(buffer));

/** An answer as the route frames it: per piece four bytes of its length (or `NONE`, `LATER`), then its bytes. */
function framed(pieces) {
  const parts = [];
  for (const piece of pieces) {
    const head = new DataView(new ArrayBuffer(4));
    head.setUint32(0, piece === undefined ? NONE : piece === LATER ? LATER : piece.byteLength, true);
    parts.push(new Uint8Array(head.buffer));
    if (piece instanceof ArrayBuffer) parts.push(new Uint8Array(piece));
  }
  const out = new Uint8Array(parts.reduce((sum, part) => sum + part.byteLength, 0));
  let at = 0;
  for (const part of parts) { out.set(part, at); at += part.byteLength; }
  return out.buffer;
}

/**
 * A viewer holding `held` (by `producer/kind/id`), at most `most` pieces an answer; `refuse(request)`: a status in
 * place of its answer; `making(request)`: whether a piece it lacks is being made (`LATER`).
 */
function viewer({ held = {}, most = Infinity, refuse = () => 0, making = () => false } = {}) {
  const asked = [];
  const fetch = async (url, init = {}) => {
    const at = new URL(url, 'http://viewer.test');
    const request = { method: init.method, path: at.pathname, query: Object.fromEntries(at.searchParams),
      ids: at.searchParams.getAll('id'), headers: init.headers, init, url, body: init.body };
    asked.push(request);
    const status = refuse(request);
    if (status) return new Response(JSON.stringify({ error: 'refused', hint: '' }), { status });
    if (init.method === 'GET') {
      const { producer = '', kind } = request.query;
      return new Response(framed(request.ids.map((id, index) => (index >= most ? LATER
        : held[`${producer}/${kind}/${id}`] ?? (making(request, id) ? LATER : undefined)))));
    }
    return new Response(JSON.stringify({ error: 'no such method', hint: '' }), { status: 405 });
  };
  return { asked, held, fetch };
}

test('pieces are read in one GET, in the order asked, and one not held is none', async () => {
  const { asked, fetch } = viewer({ held: { 'm1/mesh/a@t': bytes('mesh a'), 'm1/mesh/c@t': bytes(''), 'm1/fact/a@t': bytes('{}') } });
  const store = createEngineDerived({ origin: 'http://viewer.test', fetch });
  assert.equal(store.name, 'disk');
  const found = await store.read('m1', 'mesh', ['a@t', 'b@t', 'c@t']);
  assert.deepEqual(found.map(text), ['mesh a', undefined, '']);
  assert.ok(found[0] instanceof ArrayBuffer && found[0].byteLength === 6, 'each piece a buffer of its own bytes alone');
  assert.equal(asked.length, 1);
  assert.deepEqual([asked[0].method, asked[0].path, asked[0].query.producer, asked[0].query.kind, asked[0].ids],
    ['GET', DERIVED, 'm1', 'mesh', ['a@t', 'b@t', 'c@t']]);
  assert.equal(asked[0].init.cache, 'no-store');
  assert.deepEqual(await store.read('m1', 'mesh', []), []);
  assert.equal(asked.length, 1, 'nothing asked for no piece');
});

test('many pieces are asked for 128 at a time, and what an answer leaves for later is asked for next', async () => {
  const held = Object.fromEntries(Array.from({ length: 300 }, (_, at) => [`m1/mesh/k${at}`, bytes(`mesh ${at}`)]));
  delete held['m1/mesh/k7'];
  const { asked, fetch } = viewer({ held, most: 100 });
  const store = createEngineDerived({ fetch });
  const ids = Array.from({ length: 300 }, (_, at) => `k${at}`);
  const found = await store.read('m1', 'mesh', ids);
  assert.deepEqual(found.map(text), ids.map((id, at) => (at === 7 ? undefined : `mesh ${at}`)));
  assert.deepEqual(asked.map(request => request.ids.length), [128, 128, 100], 'each read: what the last left, then the next of them');
  assert.deepEqual(asked[2].ids.slice(0, 2), ['k200', 'k201']);
  assert.deepEqual(asked[1].ids.slice(0, 2), ['k100', 'k101']);
});

test('a read is asked at an address a proxy takes: as many long names as it holds, one at least', async () => {
  const long = Array.from({ length: 60 }, (_, at) => `${String(at).padStart(3, '0')}${'k'.repeat(300)}`);
  const held = Object.fromEntries(long.map(id => [`m1/mesh/${id}`, bytes(id.slice(0, 3))]));
  const { asked, fetch } = viewer({ held });
  const store = createEngineDerived({ fetch });
  assert.deepEqual((await store.read('m1', 'mesh', long)).map(text), long.map(id => id.slice(0, 3)));
  assert.ok(asked.length > 2, `${asked.length} reads`);
  for (const request of asked) assert.ok(request.url.length <= 8000, `${request.url.length} characters`);
  assert.deepEqual(asked.flatMap(request => request.ids), long, 'every name, in order, each once');
  const huge = 'h'.repeat(9000);
  const lone = viewer({ held: { [`m1/mesh/${huge}`]: bytes('h') } });
  assert.deepEqual((await createEngineDerived({ fetch: lone.fetch }).read('m1', 'mesh', [huge, 'a'])).map(text), ['h', undefined]);
  assert.deepEqual(lone.asked.map(request => request.ids.length), [1, 1]);
});

test('a store a page only reads has no write, and asks with the credentials and the address it was given', async () => {
  const { asked, fetch } = viewer({ held: { 'm1/structure/xbf:1:a': bytes('{}') } });
  const store = createDerivedClient({ url: 'https://cad.test/v1/documents/d1/pieces?revision=3', fetch, name: 'service',
    init: { credentials: 'same-origin', referrerPolicy: 'no-referrer' } });
  assert.equal(store.name, 'service');
  assert.equal(store.write, undefined, 'a page writes nothing there');
  assert.deepEqual((await store.read('m1', 'structure', ['xbf:1:a'])).map(text), ['{}']);
  assert.equal(asked[0].path, '/v1/documents/d1/pieces');
  assert.deepEqual(asked[0].query, { revision: '3', producer: 'm1', kind: 'structure', id: 'xbf:1:a' });
  assert.deepEqual([asked[0].init.method, asked[0].init.credentials, asked[0].init.referrerPolicy], ['GET', 'same-origin', 'no-referrer']);
});

test('a store that makes is asked of one document\'s version, and asked again for what it is making until it is made', async () => {
  const made = new Set();
  let reads = 0;
  const { asked, held, fetch } = viewer({ making: (request, id) => request.query.doc === 'd1' && !made.has(id) });
  const waits = [];
  const engine = createDerivedClient({ url: 'http://viewer.test/api/derived', fetch, makes: true, name: 'disk',
    wait: async (ms) => {
      waits.push(ms);
      // Each wait, the viewer makes one more piece.
      reads += 1;
      const id = ['s@t', 'k1@t', 'k2@t'][reads - 1];
      if (id) { made.add(id); held[`/mesh/${id}`] = bytes(id); }
    } });
  assert.equal(engine.makes, true);
  const store = engine.of('d1', '1-2-3-4');
  assert.equal(store.makes, true);
  const told = [];
  const found = await store.read('', 'mesh', ['s@t', 'k1@t', 'k2@t'], { onFound: (index, piece) => told.push([index, text(piece)]) });
  assert.deepEqual(found.map(text), ['s@t', 'k1@t', 'k2@t']);
  assert.deepEqual(told, [[0, 's@t'], [1, 'k1@t'], [2, 'k2@t']], 'each piece told as it comes');
  assert.deepEqual({ ...asked[0].query, id: undefined }, { kind: 'mesh', doc: 'd1', version: '1-2-3-4', id: undefined }, 'no producer where none is named');
  // Asked again at once after an answer that carried a piece; after one that carried none, a moment later.
  assert.deepEqual(asked.map(request => request.ids), [['s@t', 'k1@t', 'k2@t'], ['s@t', 'k1@t', 'k2@t'], ['k1@t', 'k2@t'],
    ['k1@t', 'k2@t'], ['k2@t'], ['k2@t']]);
  assert.deepEqual(waits, [100, 100, 100], 'the first wait again after an answer that carried a piece');
  // An answer that carries nothing again and again waits longer each time, to a second at most.
  const slow = [];
  let left = 6;
  const idle = createDerivedClient({ url: '/api/derived', makes: true, wait: async ms => { slow.push(ms); left -= 1; },
    fetch: async () => new Response(framed([left > 0 ? LATER : bytes('at last')])) }).of('d2', 'v');
  assert.deepEqual((await idle.read('', 'mesh', ['a'])).map(text), ['at last']);
  assert.deepEqual(slow, [100, 200, 400, 800, 1000, 1000]);
});

test('a store that makes fails a read it refuses, in its words: a document its backend cannot read is unreadable', async () => {
  const refusing = viewer({ refuse: () => 422 });
  const store = createEngineDerived({ fetch: async (url, init) => (new URL(url, 'http://viewer.test').searchParams.get('doc')
    ? new Response(JSON.stringify({ error: 'old.xbf is an xbf/8 file', hint: 'build it again' }), { status: 422 })
    : refusing.fetch(url, init)) }).of('d1', 'v');
  await assert.rejects(store.read('', 'structure', ['xbf:v:old']), error => error.code === DOCUMENT_UNREADABLE
    && error.message === 'old.xbf is an xbf/8 file' && error.hint === 'build it again' && error.status === 422
    && !('refused' in error));
  // A refusal that is not the document's fault carries the backend's own code of it.
  const away = createEngineDerived({ fetch: async () => new Response(JSON.stringify({ error: 'no gsl here', hint: 'install it', code: 'gsl_unavailable', integration: 'omega' }), { status: 422 }) }).of('d1', 'v');
  await assert.rejects(away.read('', 'field', ['v']), error => error.code === DOCUMENT_UNREADABLE && error.refused === 'gsl_unavailable'
    && error.integration === 'omega');
  // A service that makes no pieces at all (a hosted one, for now): nothing of it is drawn there, which is no failure.
  const none = createEngineDerived({ fetch: async () => new Response(JSON.stringify({ error: '/api/derived is not offered by the hosted service' }), { status: 501 }) }).of('d1', 'v');
  await assert.rejects(none.read('', 'structure', ['xbf:v:a']), error => error.code === DERIVED_NOT_OFFERED && error.status === 501);
  const gone = createEngineDerived({ fetch: async () => new Response(JSON.stringify({ error: 'no document d1 is here', hint: '', path: '/m/a.xbf' }), { status: 404 }) }).of('d1', 'v');
  await assert.rejects(gone.read('', 'structure', ['xbf:v:a']), error => error.status === 404 && error.path === '/m/a.xbf' && !error.code);
  const dropped = createEngineDerived({ fetch: async () => { throw new TypeError('Failed to fetch'); } }).of('d1', 'v');
  await assert.rejects(dropped.read('', 'mesh', ['a@t']), TypeError);
  const garbled = createEngineDerived({ fetch: async () => new Response(new ArrayBuffer(3)) }).of('d1', 'v');
  await assert.rejects(garbled.read('', 'mesh', ['a@t']), { code: DOCUMENT_UNREADABLE });
});

test('a viewer that refuses this page\'s pieces is not asked again; one away for a moment is', async () => {
  // Another release's viewer (409), one with no such route or no pieces of this revision (404), one that refuses the
  // page's token (403), a session gone (401), a share taken down (410).
  for (const status of [409, 404, 403, 401, 410]) {
    const { asked, fetch } = viewer({ held: { 'm1/mesh/a@t': bytes('a') }, refuse: () => status });
    const store = createEngineDerived({ fetch });
    assert.deepEqual(await store.read('m1', 'mesh', ['a@t', 'b@t']), [undefined, undefined], `${status}: nothing, and no error`);
    assert.deepEqual(await store.read('m1', 'mesh', ['a@t']), [undefined]);
    assert.equal(asked.length, 1, `${status}: asked once`);
  }
  // A server error or a connection that drops refuses that request alone.
  let failing = 1;
  const flaky = viewer({ held: { 'm1/mesh/a@t': bytes('a') }, refuse: () => (failing-- > 0 ? 500 : 0) });
  const patient = createEngineDerived({ fetch: flaky.fetch });
  assert.deepEqual(await patient.read('m1', 'mesh', ['a@t']), [undefined]);
  assert.deepEqual((await patient.read('m1', 'mesh', ['a@t', 'b@t'])).map(text), ['a', undefined]);
  const dropped = createEngineDerived({ fetch: async () => { throw new TypeError('Failed to fetch'); } });
  assert.deepEqual(await dropped.read('m1', 'mesh', ['a@t']), [undefined]);
});

test('a read given up is the reader\'s own abort; an answer that is not one is nothing', async () => {
  const controller = new AbortController();
  const store = createEngineDerived({ fetch: async (_url, init) => { init.signal.throwIfAborted(); return new Response(new ArrayBuffer(0)); } });
  controller.abort();
  await assert.rejects(store.read('m1', 'mesh', ['a@t'], { signal: controller.signal }), error => error.name === 'AbortError');
  // Cut short, too long, or a length past its end: no pieces at all, rather than some of them misread.
  const whole = framed([bytes('abc'), undefined]);
  assert.deepEqual(readDerivedAnswer(whole, 2).map(text), ['abc', undefined]);
  assert.equal(readDerivedAnswer(whole.slice(0, 6), 2), null);
  assert.equal(readDerivedAnswer(whole, 1), null);
  assert.equal(readDerivedAnswer(whole, 3), null);
  const garbled = createEngineDerived({ fetch: async () => new Response(whole.slice(0, 6)) });
  assert.deepEqual(await garbled.read('m1', 'mesh', ['a@t', 'b@t']), [undefined, undefined]);
  // An answer that leaves every piece for later (which a server that makes nothing never sends) ends the read rather
  // than asking for ever.
  let reads = 0;
  const stuck = createEngineDerived({ fetch: async () => { reads += 1; return new Response(framed([LATER, LATER])); } });
  assert.deepEqual(await stuck.read('m1', 'mesh', ['a@t', 'b@t']), [undefined, undefined]);
  assert.equal(reads, 1);
});

const fromHex = hex => Uint8Array.from(hex.match(/../g) ?? [], pair => parseInt(pair, 16)).buffer;

/** A body that sends `buffer` in chunks of `size` bytes and records whether it was let go before its end. */
function chunked(buffer, size) {
  const all = new Uint8Array(buffer);
  const body = { sent: 0, cancelled: false };
  body.stream = new ReadableStream({
    pull(controller) {
      if (body.sent >= all.byteLength) { controller.close(); return; }
      controller.enqueue(all.slice(body.sent, body.sent + size));
      body.sent += size;
    },
    cancel() { body.cancelled = true; },
  }, { highWaterMark: 0 });
  return body;
}

test('an answer is read as it arrives, in chunks of any length, as a whole one is', async () => {
  const whole = framed([bytes('abc'), undefined, LATER, bytes(''), bytes('a longer piece of a mesh')]);
  for (const size of [1, 3, 5, 7, 64]) {
    const read = await readDerivedStream(chunked(whole, size).stream, 5);
    assert.deepEqual(read.map((piece) => (piece === LATER ? 'later' : text(piece))), ['abc', undefined, 'later', '', 'a longer piece of a mesh'], `${size}`);
  }
  assert.equal(await readDerivedStream(chunked(whole.slice(0, whole.byteLength - 1), 4).stream, 5), null);
  assert.equal(await readDerivedStream(chunked(whole, 4).stream, 4), null);
  assert.equal(await readDerivedStream(chunked(whole, 4).stream, 6), null);
  assert.deepEqual(await readDerivedStream(chunked(new ArrayBuffer(0), 4).stream, 0), []);
});

test('an answer is read no further than its most: a piece past it is none, as is each after, and the rest is let go', async () => {
  // Past what the page reads: none for it and the rest, what came before kept, the body let go unread.
  const head = framed([bytes('kept')]);
  const long = new DataView(new ArrayBuffer(4));
  long.setUint32(0, ANSWER_MOST, true);
  const answer = new Uint8Array(head.byteLength + 4 + 64);
  answer.set(new Uint8Array(head), 0);
  answer.set(new Uint8Array(long.buffer), head.byteLength);
  const body = chunked(answer.buffer, 8);
  assert.deepEqual((await readDerivedStream(body.stream, 3)).map(text), ['kept', undefined, undefined]);
  assert.equal(body.cancelled, true);
  assert.ok(body.sent < answer.byteLength);
  // Each piece within, their lengths among them: the most counts all of them.
  const two = framed([bytes('abcd'), bytes('efgh')]);
  assert.deepEqual((await readDerivedStream(chunked(two, 3).stream, 2, 16)).map(text), ['abcd', 'efgh']);
  assert.deepEqual((await readDerivedStream(chunked(two, 3).stream, 2, 15)).map(text), ['abcd', undefined]);

  // Through a store: a read past the most is not a failed one, and asks again for none of it.
  const asked = [];
  const store = createDerivedClient({ url: 'https://cad.test/pieces', fetch: async (url) => {
    asked.push(url);
    return new Response(chunked(answer.buffer, 8).stream);
  } });
  assert.deepEqual((await store.read('m1', 'mesh', ['a', 'b', 'c'])).map(text), ['kept', undefined, undefined]);
  assert.equal(asked.length, 1);
});

test('the page names its pieces as every server that keeps them does (derived-wire.json)', () => {
  for (const { format, version, file, id } of WIRE.names.structure) assert.equal(derivedId.structure(format, version, xbfStem(file)), id);
  for (const { key, tessellation, id } of WIRE.names.mesh) assert.equal(derivedId.mesh(key, tessellation), id);
  for (const { key, kind, ordinal, id } of WIRE.names.fact) assert.equal(derivedId.fact(key, kind, ordinal), id);
});

test('each answer derived-wire.json holds a server to reads as the pieces it holds, and each refusal as none', async () => {
  const hexOf = piece => (piece === LATER ? 'later' : piece === undefined ? undefined : Buffer.from(piece).toString('hex'));
  for (const read of WIRE.reads) {
    const ids = read.ids ?? Array.from({ length: read.many }, (_, at) => `n${at}`);
    const producer = read.producer ?? WIRE.producer;
    // What the read finds: a structure made by the server's structurer, a mesh made by its mesher.
    const { kept_by: keptBy } = read;
    const readable = !keptBy || (read.kind === 'structure' ? keptBy.structurer : keptBy.mesher) === 'same';
    const held = readable ? WIRE.held[read.kind] : undefined;
    if (read.status === 200) {
      // A piece that would take the answer, its lengths among them, past `answer_bytes` is left for the next read with
      // every name after it, the answer's first piece but.
      let size = 0;
      let pieces = 0;
      let later = false;
      const expected = ids.map((id) => {
        const hex = held?.[id];
        later ||= read.answer_bytes !== undefined && hex !== undefined && pieces > 0 && size + 4 + hex.length / 2 > read.answer_bytes;
        if (later) return 'later';
        size += 4 + (hex === undefined ? 0 : hex.length / 2);
        if (hex !== undefined) pieces += 1;
        return hex;
      });
      assert.deepEqual(readDerivedAnswer(fromHex(read.answer), ids.length).map(hexOf), expected, read.about);
      if (read.answer_bytes !== undefined) continue;
    }
    // The client, asking a server that answers so: each piece held, or none at all for a refusal.
    const asked = [];
    const store = createDerivedClient({ url: 'http://server.test/pieces', fetch: async (url) => {
      const at = new URL(url);
      asked.push([at.searchParams.get('producer'), at.searchParams.get('kind'), at.searchParams.getAll('id')]);
      return read.status === 200 ? new Response(fromHex(read.answer))
        : new Response('{"error":"refused","hint":""}', { status: read.status });
    } });
    const some = ids.slice(0, 128);
    const found = await store.read(producer, read.kind, some);
    assert.deepEqual(found.map(hexOf), some.map(id => (read.status === 200 ? held?.[id] : undefined)), read.about);
    assert.deepEqual(asked, some.length ? [[producer, read.kind, some]] : [], read.about);
  }
});
