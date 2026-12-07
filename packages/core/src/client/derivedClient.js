// A server's store of what pages derive of kernel documents (`CadDerivedStore`), the one client of every server that
// keeps them: a local viewer's disk cache of the computer it runs on (`/api/derived`, `createEngineDerived`), which a
// page writes too, and the hosted service's pieces of a document's revision, which its machine made of the document
// it built (`/v1/documents/<id>/pieces`, `/v1/shares/<id>/pieces`), which a page reads and never writes. Both answer
// one request alike: `GET <url>?producer=<module>&kind=<kind>&id=<name>&id=...`, many pieces in one answer, framed as
// `readDerivedAnswer` reads it; `lib/xbf/derived-wire.json` holds both servers, and this client, to that. A store a
// page writes takes each piece the page derived as one guarded `PUT`. It is a store and nothing more: what the
// command line or a build made of a document is read by the page's own name for it (`cad/_viewer/derived.py`).
//
// A store never fails a document's read: a server that does not answer, or refuses, answers nothing, and the page
// derives the piece itself. A server that refuses this page's pieces for good (it serves another release's module,
// holds none of this revision's, or has no such route) is not asked again. An answer is read as it arrives and only so
// far (`ANSWER_MOST`): a piece past that is none, as a piece not held is.

import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';

/** The local viewer's route. */
export const DERIVED = '/api/derived';
// The most pieces one read names (the servers take 256), and the longest address one read is asked at (a proxy in
// front of a server takes 16 KB of it; a mesh's name is about 45 characters).
const READ_IDS = 128;
const READ_CHARACTERS = 8000;
// The most puts on their way at once.
const WRITES_AT_ONCE = 3;
// The most bytes of derived pieces waiting to be put: past it the oldest waiting are let go (the browser's store
// holds them; the disk misses them until another page derives them).
const WRITE_QUEUE_BYTES = 256 * 2 ** 20;
// In an answer, in place of a piece's length: none is held; not looked for in this answer, ask again.
const NONE = 0xFFFFFFFF;
const LATER = 0xFFFFFFFE;
// The most bytes one answer is read to, its lengths among them: a piece that would take it past is none, as is each
// after it, and the rest of the answer is not read (a server answers 4 MiB or so, one longer piece first).
export const ANSWER_MOST = 256 * 2 ** 20;
// The answers that say this server keeps none of this page's pieces, now or later: it is not signed in to, refuses
// this page, has none of this revision's, or no such route; serves another release's module; the share is down. One
// stops this client asking (`off`): the hosted service's are one per revision (and a share's), so another revision is
// asked afresh; a local viewer's is one per page, and answers none of 401 and 410.
const FINAL = new Set([401, 403, 404, 405, 409, 410, 501]);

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
 * One answer's pieces as `readDerivedAnswer` reads them, read from its body as it arrives and never past `most`
 * bytes: a piece that would take the answer past them is `undefined` (none held, the page derives it), as is each
 * after it, and the rest of the body is let go. Null for an answer that is not one.
 * @param {ReadableStream<Uint8Array>} body
 */
export async function readDerivedStream(body, count, most = ANSWER_MOST) {
  const reader = body.getReader();
  const found = [];
  const head = new Uint8Array(4);
  let headAt = 0;
  let piece = null;
  let pieceAt = 0;
  let taken = 0;
  const over = () => {
    while (found.length < count) found.push(undefined);
    void reader.cancel().catch(() => {});
    return found;
  };
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return found.length === count && !piece && headAt === 0 ? found : null;
    let at = 0;
    while (at < value.byteLength) {
      if (piece) {
        const take = Math.min(piece.byteLength - pieceAt, value.byteLength - at);
        piece.set(value.subarray(at, at + take), pieceAt);
        pieceAt += take;
        at += take;
        if (pieceAt === piece.byteLength) { found.push(piece.buffer); piece = null; }
        continue;
      }
      if (found.length === count) { void reader.cancel().catch(() => {}); return null; }
      const take = Math.min(4 - headAt, value.byteLength - at);
      head.set(value.subarray(at, at + take), headAt);
      headAt += take;
      at += take;
      if (headAt < 4) continue;
      headAt = 0;
      taken += 4;
      const length = new DataView(head.buffer).getUint32(0, true);
      if (length === NONE) { found.push(undefined); continue; }
      if (length === LATER) { found.push(LATER); continue; }
      if (taken + length > most) return over();
      taken += length;
      if (length === 0) { found.push(new ArrayBuffer(0)); continue; }
      piece = new Uint8Array(length);
      pieceAt = 0;
    }
  }
}

/**
 * The store a server keeps at `url`, each request made with `fetch` and `init` (its credentials, its referrer policy,
 * its headers). `write`: whether the page puts the pieces it derived there (`PUT <url>?producer=&kind=&id=`, guarded);
 * a store without has no `write`. `name`: the place, as a page's record of a read says it.
 * @param {{ url: string, fetch?: typeof fetch, init?: RequestInit, write?: boolean, name?: string }} options
 * @returns {import('./types.js').CadDerivedStore & { flush(): Promise<void> }}
 */
export function createDerivedClient({ url, fetch: fetchImpl = globalThis.fetch, init = {}, write = false, name = 'disk' }) {
  const joined = url.includes('?') ? '&' : '?';
  const named = (producer, kind) => `${url}${joined}producer=${encodeURIComponent(producer)}&kind=${encodeURIComponent(kind)}`;
  let off = false;
  const refused = (status) => { if (FINAL.has(status)) off = true; };

  /** One read's pieces, or null where the server did not answer them. */
  async function ask(target, count, signal) {
    const response = await fetchImpl(target, { ...init, method: 'GET', signal, cache: 'no-store' });
    if (!response.ok) {
      refused(response.status);
      void response.body?.cancel?.().catch(() => {});
      return null;
    }
    if (response.body) return readDerivedStream(response.body, count);
    return readDerivedAnswer(await response.arrayBuffer(), count);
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
      Promise.resolve().then(() => fetchImpl(`${named(producer, kind)}&id=${encodeURIComponent(id)}`, { ...init,
        method: 'PUT', cache: 'no-store', headers: { ...init.headers, 'content-type': 'application/octet-stream', 'x-cad-viewer': '1' },
        body: bytes }))
        .then((response) => { if (!response.ok) refused(response.status); void response.body?.cancel?.().catch(() => {}); }, () => {})
        .finally(() => { writing -= 1; done(); pump(); });
    }
  }

  const store = {
    name,
    async read(producer, kind, ids, { signal } = {}) {
      const found = ids.map(() => undefined);
      const base = named(producer, kind);
      // What is still to ask, by its place in `ids`: a read's answer may leave its last pieces for the next.
      let left = ids.map((_, at) => at);
      while (left.length && !off) {
        // As many as one read names and its address holds: one at least, whatever its name's length.
        const asked = [];
        let target = base;
        for (const at of left) {
          const more = `&id=${encodeURIComponent(ids[at])}`;
          if (asked.length && (asked.length >= READ_IDS || target.length + more.length > READ_CHARACTERS)) break;
          asked.push(at);
          target += more;
        }
        let answer;
        try {
          answer = await ask(target, asked.length, signal);
        } catch (error) {
          if (signal?.aborted) throw error;
          break;
        }
        // No answer, or one that left every piece for later (which a server never does): nothing more is asked.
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
    /** Once every put asked for so far has been answered (a test's, a measurement's). */
    flush: () => settled,
  };
  if (!write) return store;
  store.write = (producer, kind, entries) => {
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
  };
  return store;
}

/**
 * The store of the local viewer at `origin`: the disk cache of its computer (`/api/derived`), which the page writes
 * too.
 * @param {{ origin?: string, fetch?: typeof fetch }} [options]
 */
export function createEngineDerived({ origin = '', fetch } = {}) {
  return createDerivedClient({ url: viewerOriginUrl(normalizeViewerOrigin(origin), DERIVED), fetch, write: true, name: 'disk' });
}
