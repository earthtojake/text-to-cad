// A local viewer's store of what pages derive of kernel documents (`CadDerivedStore`): the disk cache of the computer
// it runs on, through its one route (`/api/derived`). It is a store and nothing more -- the viewer reads no document
// for it and starts nothing: a page asks for pieces by name (`POST`, many in one answer) and puts the ones it derived
// (`PUT`, one a request). What the command line meshed of a part is read by the page's own name for it; what a page
// puts is kept apart from that, for pages alone (`cad/_viewer/derived.py`).
//
// A store never fails a document's read: a viewer that does not answer, or refuses, answers nothing, and the page
// derives the piece itself. A viewer that refuses this page's pieces for good (it serves another release's module, or
// has no such route) is not asked again.

import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';

/** The viewer's route. */
export const DERIVED = '/api/derived';
// The most pieces one read names (the route takes 256), and the most puts on their way at once.
const READ_IDS = 128;
const WRITES_AT_ONCE = 3;
// The most bytes of derived pieces waiting to be put: past it the oldest waiting are let go (the browser's store
// holds them; the disk misses them until another page derives them).
const WRITE_QUEUE_BYTES = 256 * 2 ** 20;
// In an answer, in place of a piece's length: none is held; not looked for in this answer, ask again.
const NONE = 0xFFFFFFFF;
const LATER = 0xFFFFFFFE;
// The answers that say this viewer keeps none of this page's pieces, now or later.
const FINAL = new Set([403, 404, 405, 409, 501]);

/**
 * One answer's pieces, in the order asked: each its bytes (a copy of its own, so that one piece held keeps no other),
 * `undefined` where none is held, `LATER` where the answer left it for the next read. Null for an answer that is not
 * one (`count` lengths and exactly their bytes).
 */
export function readDerivedAnswer(buffer, count) {
  const view = new DataView(buffer);
  const found = [];
  let at = 0;
  for (let index = 0; index < count; index += 1) {
    if (at + 4 > buffer.byteLength) return null;
    const length = view.getUint32(at, true);
    at += 4;
    if (length === NONE) { found.push(undefined); continue; }
    if (length === LATER) { found.push(LATER); continue; }
    if (at + length > buffer.byteLength) return null;
    found.push(buffer.slice(at, at + length));
    at += length;
  }
  return at === buffer.byteLength ? found : null;
}

/**
 * The store of the viewer at `origin`, each request made with `fetch`.
 * @param {{ origin?: string, fetch?: typeof fetch }} [options]
 * @returns {import('./types.js').CadDerivedStore}
 */
export function createEngineDerived({ origin = '', fetch: fetchImpl = globalThis.fetch } = {}) {
  const url = viewerOriginUrl(normalizeViewerOrigin(origin), DERIVED);
  let off = false;
  const refused = (status) => { if (FINAL.has(status)) off = true; };

  /** One read's pieces, or null where the viewer did not answer them. */
  async function ask(producer, kind, ids, signal) {
    const response = await fetchImpl(url, { method: 'POST', signal, cache: 'no-store',
      headers: { 'content-type': 'application/json', 'x-cad-viewer': '1' }, body: JSON.stringify({ producer, kind, ids }) });
    if (!response.ok) {
      refused(response.status);
      void response.body?.cancel?.().catch(() => {});
      return null;
    }
    return readDerivedAnswer(await response.arrayBuffer(), ids.length);
  }

  const waiting = [];
  let waitingBytes = 0;
  let writing = 0;
  let settled = Promise.resolve();
  function pump() {
    while (writing < WRITES_AT_ONCE && waiting.length) {
      const { producer, kind, id, bytes, done } = waiting.shift();
      waitingBytes -= bytes.byteLength;
      if (off) { done(); continue; }
      writing += 1;
      const target = `${url}?producer=${encodeURIComponent(producer)}&kind=${encodeURIComponent(kind)}&id=${encodeURIComponent(id)}`;
      Promise.resolve().then(() => fetchImpl(target, { method: 'PUT', cache: 'no-store',
        headers: { 'content-type': 'application/octet-stream', 'x-cad-viewer': '1' }, body: bytes }))
        .then((response) => { if (!response.ok) refused(response.status); void response.body?.cancel?.().catch(() => {}); }, () => {})
        .finally(() => { writing -= 1; done(); pump(); });
    }
  }

  return {
    name: 'disk',
    async read(producer, kind, ids, { signal } = {}) {
      const found = ids.map(() => undefined);
      // What is still to ask, by its place in `ids`: a read's answer may leave its last pieces for the next.
      let left = ids.map((_, at) => at);
      while (left.length && !off) {
        const asked = left.slice(0, READ_IDS);
        let answer;
        try {
          answer = await ask(producer, kind, asked.map(at => ids[at]), signal);
        } catch (error) {
          if (signal?.aborted) throw error;
          break;
        }
        // No answer, or one that left every piece for later (which a viewer never does): nothing more is asked.
        if (!answer || answer[0] === LATER) break;
        const later = [];
        answer.forEach((piece, index) => {
          if (piece === LATER) later.push(asked[index]);
          else found[asked[index]] = piece;
        });
        left = [...later, ...left.slice(asked.length)];
      }
      return found;
    },
    write(producer, kind, entries) {
      if (off) return Promise.resolve();
      const puts = entries.map(([id, bytes]) => new Promise((done) => {
        waiting.push({ producer, kind, id, bytes, done });
        waitingBytes += bytes.byteLength;
      }));
      while (waitingBytes > WRITE_QUEUE_BYTES && waiting.length > 1) {
        const dropped = waiting.shift();
        waitingBytes -= dropped.bytes.byteLength;
        dropped.done();
      }
      pump();
      settled = Promise.all([settled, ...puts]).then(() => undefined);
      return Promise.all(puts).then(() => undefined);
    },
    /** Once every put asked for so far has been answered (a test's, a measurement's). */
    flush: () => settled,
  };
}
