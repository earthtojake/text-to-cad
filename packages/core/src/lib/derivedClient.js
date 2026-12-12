// A server's pieces of kernel documents -- what a page draws of one (`CadDerivedStore`) -- and the one client of every
// server that answers them: a local viewer, which makes what its disk store lacks of a document (`/api/derived`,
// `createEngineDerived`: the document's reader makes it, `cad/_viewer/making.py`), and the hosted service's pieces of a
// document's revision, which its machine made of the document it built (`/v1/documents/<id>/pieces`,
// `/v1/shares/<id>/pieces`). Both answer one request alike: `GET <url>?producer=<module>&kind=<kind>&id=<name>&id=...`,
// many pieces in one answer, framed as `readDerivedAnswer` reads it; `lib/xbf/derived-wire.json` holds both servers,
// and this client, to that. A page never writes a piece.
//
// A store that makes what it lacks (`makes`) is asked of one document's version (`of(id, version)`: `&doc=&version=`)
// and is the page's one source of what it draws of it: a piece it is making (`LATER`) is asked for again until it is
// made, and a refusal fails the read (a document the backend cannot read, `view-core-unreadable`). Any other store
// never fails a document's read: a server that does not answer, or refuses, answers nothing (a hosted revision's). A server that refuses this page's pieces for good (it serves another release's module, holds none of
// this revision's, or has no such route) is not asked again. An answer is read as it arrives and only so far
// (`ANSWER_MOST`): a piece past that is none, as a piece not held is.

import { normalizeViewerOrigin, viewerOriginUrl } from './origin.js';
import { DOCUMENT_UNREADABLE } from './unreadable.js';

/** The local viewer's route. */
export const DERIVED = '/api/derived';
// The most pieces one read names (the servers take 256), and the longest address one read is asked at (a proxy in
// front of a server takes 16 KB of it; a mesh's name is about 45 characters).
const READ_IDS = 128;
const READ_CHARACTERS = 8000;
// How long a read of a store that makes waits before it asks again, where its last answer carried no piece: the first
// wait, and the longest (each one twice the last). The server itself waits up to a second for a piece being made.
const AGAIN_FIRST_MS = 100;
const AGAIN_MOST_MS = 1000;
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
/** The code of a store's refusal where its service makes none of the document's pieces for this asker (`501`):
 * nothing of the document is drawn there now, and nothing failed. */
export const DERIVED_NOT_OFFERED = 'derived-not-offered';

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
 * bytes: a piece that would take the answer past them is `undefined` (none held), as is each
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
 * its headers). `makes`: the server makes what it lacks of a document a read names (a local viewer's): `of(id, version)`
 * is the store of that document's version. `name`: the place, as a page's record of a read says it.
 * @param {{ url: string, fetch?: typeof fetch, init?: RequestInit, makes?: boolean, name?: string,
 *   document?: { id: string, version: string } | null, wait?: (ms: number, signal?: AbortSignal) => Promise<void> }} options
 * @returns {import('./types.js').CadDerivedStore}
 */
export function createDerivedClient({ url, fetch: fetchImpl = globalThis.fetch, init = {}, makes = false, name = 'disk',
  document = null, wait = pause }) {
  const joined = url.includes('?') ? '&' : '?';
  const of = document ? `&doc=${encodeURIComponent(document.id)}&version=${encodeURIComponent(document.version)}` : '';
  const named = (producer, kind) => `${url}${joined}${producer ? `producer=${encodeURIComponent(producer)}&` : ''}kind=${encodeURIComponent(kind)}${of}`;
  const making = makes && !!document;
  let off = false;
  const refused = (status) => { if (FINAL.has(status)) off = true; };

  /** One read's pieces, or null where the server did not answer them (a store that makes throws its refusal). */
  async function ask(target, count, signal) {
    const response = await fetchImpl(target, { ...init, method: 'GET', signal, cache: 'no-store' });
    if (!response.ok) {
      if (making) throw await refusal(response);
      refused(response.status);
      void response.body?.cancel?.().catch(() => {});
      return null;
    }
    if (response.body) return readDerivedStream(response.body, count);
    return readDerivedAnswer(await response.arrayBuffer(), count);
  }

  const store = {
    name,
    ...(makes ? { makes: true } : {}),
    async read(producer, kind, ids, { signal, onFound } = {}) {
      const found = ids.map(() => undefined);
      const base = named(producer, kind);
      // What is still to ask, by its place in `ids`: a read's answer may leave pieces for the next.
      let left = ids.map((_, at) => at);
      let again = AGAIN_FIRST_MS;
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
          if (signal?.aborted || making) throw error;
          break;
        }
        if (!answer) {
          if (making) throw Object.assign(new Error('The viewer answered what is not a read of the document\'s pieces.'), { code: DOCUMENT_UNREADABLE });
          break;
        }
        // One that left every piece for later: a server that makes them is asked again in a moment; any other never
        // does this, and is asked nothing more.
        if (answer.every(piece => piece === LATER)) {
          if (!making) break;
          await wait(again, signal);
          again = Math.min(AGAIN_MOST_MS, again * 2);
          continue;
        }
        again = AGAIN_FIRST_MS;
        const later = [];
        answer.forEach((piece, index) => {
          if (piece === LATER) { later.push(asked[index]); return; }
          found[asked[index]] = piece;
          if (piece !== undefined) onFound?.(asked[index], piece);
        });
        left = [...later, ...left.slice(asked.length)];
      }
      return found;
    },
  };
  if (makes && !document) store.of = (id, version) => createDerivedClient({ url, fetch: fetchImpl, init, makes, name, document: { id, version }, wait });
  return store;
}

/** `ms` milliseconds, or less where `signal` is given up first (which throws its reason). */
function pause(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(signal.reason); return; }
    const timer = setTimeout(() => { signal?.removeEventListener?.('abort', stop); resolve(); }, ms);
    function stop() { clearTimeout(timer); reject(signal.reason); }
    signal?.addEventListener?.('abort', stop, { once: true });
  });
}

/** A store that makes refusing a read, as the page's error: its words (`{"error", "hint"}`), its status, and, for a
 * document its backend cannot read (422), `view-core-unreadable`, with the backend's own code where it gives one
 * (`refused`: what on this install stood in the way, never the document's fault) and the integration the piece's making
 * needs, where the backend names one (`integration`); for a service that makes none of this document's
 * pieces for this asker (501: a hosted service whose visitor comes before the document was drawn, or one that draws
 * no model), `derived-not-offered`. */
async function refusal(response) {
  const said = await response.json().catch(() => null);
  const words = typeof said?.error === 'string' && said.error ? said.error : `The viewer answered ${response.status}.`;
  return Object.assign(new Error(words), { status: response.status,
    ...(response.status === 422 ? { code: DOCUMENT_UNREADABLE } : {}),
    ...(response.status === 501 ? { code: DERIVED_NOT_OFFERED } : {}),
    ...(typeof said?.hint === 'string' ? { hint: said.hint } : {}),
    ...(typeof said?.code === 'string' && said.code ? { refused: said.code } : {}),
    ...(typeof said?.integration === 'string' && said.integration ? { integration: said.integration } : {}),
    ...(typeof said?.path === 'string' ? { path: said.path } : {}) });
}

/**
 * The store of the local viewer at `origin` (`/api/derived`), which makes what its disk store lacks of a document:
 * `of(id, version)` for one document's version.
 * @param {{ origin?: string, fetch?: typeof fetch }} [options]
 */
export function createEngineDerived({ origin = '', fetch } = {}) {
  return createDerivedClient({ url: viewerOriginUrl(normalizeViewerOrigin(origin), DERIVED), fetch, makes: true, name: 'disk' });
}
