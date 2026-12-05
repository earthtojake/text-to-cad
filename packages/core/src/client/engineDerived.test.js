// A local viewer's store of what pages derive (`engineDerived.js`), over a stand-in for its route (`/api/derived`,
// answering as `cad/_viewer/derived.py` does): pieces are read many in one guarded POST, in the order asked, an answer
// cut short asked on; each piece derived is one guarded PUT; and a viewer that does not answer, or refuses this page's
// pieces, answers nothing and is not asked again, never failing a read.
import assert from 'node:assert/strict';
import test from 'node:test';

import { createEngineDerived, DERIVED, readDerivedAnswer } from './engineDerived.js';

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

/** A viewer holding `held` (by `producer/kind/id`), at most `most` pieces an answer; `refuse(request)`: a status in place of its answer. */
function viewer({ held = {}, most = Infinity, refuse = () => 0 } = {}) {
  const asked = [];
  const fetch = async (url, init = {}) => {
    const at = new URL(url, 'http://viewer.test');
    const request = { method: init.method, path: at.pathname, query: Object.fromEntries(at.searchParams), headers: init.headers,
      body: init.method === 'POST' ? JSON.parse(init.body) : init.body };
    asked.push(request);
    const status = refuse(request);
    if (status) return new Response(JSON.stringify({ error: 'refused', hint: '' }), { status });
    if (init.method === 'POST') {
      const { producer, kind, ids } = request.body;
      return new Response(framed(ids.map((id, index) => (index >= most ? LATER : held[`${producer}/${kind}/${id}`]))));
    }
    held[`${request.query.producer}/${request.query.kind}/${request.query.id}`] = init.body;
    return new Response('{"kept":true}');
  };
  return { asked, held, fetch };
}

test('pieces are read in one guarded POST, in the order asked, and one not held is none', async () => {
  const { asked, fetch } = viewer({ held: { 'm1/mesh/a@t': bytes('mesh a'), 'm1/mesh/c@t': bytes(''), 'm1/fact/a@t': bytes('{}') } });
  const store = createEngineDerived({ origin: 'http://viewer.test', fetch });
  assert.equal(store.name, 'disk');
  const found = await store.read('m1', 'mesh', ['a@t', 'b@t', 'c@t']);
  assert.deepEqual(found.map(text), ['mesh a', undefined, '']);
  assert.ok(found[0] instanceof ArrayBuffer && found[0].byteLength === 6, 'each piece a buffer of its own bytes alone');
  assert.equal(asked.length, 1);
  assert.deepEqual([asked[0].method, asked[0].path, asked[0].body], ['POST', DERIVED, { producer: 'm1', kind: 'mesh', ids: ['a@t', 'b@t', 'c@t'] }]);
  assert.equal(asked[0].headers['x-cad-viewer'], '1', 'guarded: no cross-site form can send it');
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
  assert.deepEqual(asked.map(request => request.body.ids.length), [128, 128, 100], 'each read: what the last left, then the next of them');
  assert.deepEqual(asked[2].body.ids.slice(0, 2), ['k200', 'k201']);
  assert.deepEqual(asked[1].body.ids.slice(0, 2), ['k100', 'k101']);
});

test('each piece derived is one guarded PUT of its bytes, a few at a time', async () => {
  let together = 0;
  let most = 0;
  const { asked, held, fetch } = viewer();
  const slow = async (url, init) => {
    together += 1;
    most = Math.max(most, together);
    await new Promise(resolve => setTimeout(resolve, 2));
    together -= 1;
    return fetch(url, init);
  };
  const store = createEngineDerived({ origin: 'http://viewer.test', fetch: slow });
  await store.write('m1', 'mesh', Array.from({ length: 10 }, (_, at) => [`k${at}@0.25-28.5`, bytes(`mesh ${at}`)]));
  assert.equal(asked.length, 10);
  assert.ok(most <= 3, `${most} puts at once`);
  assert.deepEqual([asked[0].method, asked[0].path, asked[0].query], ['PUT', DERIVED, { producer: 'm1', kind: 'mesh', id: 'k0@0.25-28.5' }]);
  assert.equal(asked[0].headers['x-cad-viewer'], '1');
  assert.equal(text(held['m1/mesh/k9@0.25-28.5']), 'mesh 9');
  // A name is sent whole, whatever it holds.
  await store.write('m1', 'structure', [['xbf:1a-2b:a part & more/é', bytes('{}')]]);
  assert.equal(asked.at(-1).query.id, 'xbf:1a-2b:a part & more/é');
  await store.flush();
});

test('a viewer that refuses this page\'s pieces is not asked again; one away for a moment is', async () => {
  // Another release's viewer (409), one with no such route (404), one that refuses the page's token (403).
  for (const status of [409, 404, 403]) {
    const { asked, fetch } = viewer({ held: { 'm1/mesh/a@t': bytes('a') }, refuse: () => status });
    const store = createEngineDerived({ fetch });
    assert.deepEqual(await store.read('m1', 'mesh', ['a@t', 'b@t']), [undefined, undefined], `${status}: nothing, and no error`);
    assert.deepEqual(await store.read('m1', 'mesh', ['a@t']), [undefined]);
    await store.write('m1', 'mesh', [['c@t', bytes('c')]]);
    assert.equal(asked.length, 1, `${status}: asked once`);
  }
  // A put refused for good stops the puts waiting behind it too.
  const refusing = viewer({ refuse: request => (request.method === 'PUT' ? 409 : 0) });
  const store = createEngineDerived({ fetch: refusing.fetch });
  await store.write('m1', 'mesh', Array.from({ length: 12 }, (_, at) => [`k${at}`, bytes('m')]));
  assert.ok(refusing.asked.length <= 3, `${refusing.asked.length} puts sent before the refusal was heard`);
  // A piece too large for its kind, a server error or a connection that drops refuses that request alone.
  let failing = 2;
  const flaky = viewer({ held: { 'm1/mesh/a@t': bytes('a') }, refuse: () => (failing-- > 0 ? 500 : 0) });
  const patient = createEngineDerived({ fetch: flaky.fetch });
  assert.deepEqual(await patient.read('m1', 'mesh', ['a@t']), [undefined]);
  await patient.write('m1', 'mesh', [['b@t', bytes('b')]]);
  assert.deepEqual((await patient.read('m1', 'mesh', ['a@t', 'b@t'])).map(text), ['a', undefined]);
  const dropped = createEngineDerived({ fetch: async () => { throw new TypeError('Failed to fetch'); } });
  assert.deepEqual(await dropped.read('m1', 'mesh', ['a@t']), [undefined]);
  await dropped.write('m1', 'mesh', [['a@t', bytes('a')]]);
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
  // An answer that leaves every piece for later (which no viewer sends) ends the read rather than asking for ever.
  let reads = 0;
  const stuck = createEngineDerived({ fetch: async () => { reads += 1; return new Response(framed([LATER, LATER])); } });
  assert.deepEqual(await stuck.read('m1', 'mesh', ['a@t', 'b@t']), [undefined, undefined]);
  assert.equal(reads, 1);
});
