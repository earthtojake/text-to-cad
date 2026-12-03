// A page's one stream of its engine's events (`GET /api/events?doc=<id>&home=<place>&export=<job>`, server-sent
// events): the events port (`CadEventsPort`) of a page that can hold a connection open (the web's). Every subscription
// names documents, places and export jobs, or nothing (the engine's facts, the settings and the connection alone, which
// every stream says); the stream names them all, and is opened again when what they name changes. It is closed
// while the page is hidden (a browser gives an origin few connections, and a hidden page needs none) and opened again
// when it is shown: so the viewer counts the streams open as the pages in view (its status's `visible`), which cad's own
// update waits on before it restarts the viewer. Its first events are the current state of all it names, so a stream opened again is a page told
// everything again: nothing missed while it was closed stays missed. Where the engine is away the stream is tried
// again, waiting longer each time, and every subscriber is told it went (`connection`, `{ connected: false }`; with
// `refused: true` where an engine answers and refuses this page's token) and that it came back (`{ connected: true }`),
// before the state it then says. A name the engine does not watch (a
// document, a place or a job that is none -- a job of an engine before a restart) it says among the stream's first
// events (`refused`, `{ kind, name, error }`): that is told to the subscribers naming it (a later one at once), and
// the name is left out of the stream's next address while one does. A stream the engine refuses whole (a 400: an
// address it cannot read, which an EventSource cannot say) is asked once more as a plain request to hear why: every
// subscriber is told it (`refused`, `{ kind: 'watch', error }`), and it is not opened again until what is watched
// changes.

import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';

/** The engine's events a stream says (`docs/wire-format.md` of cad's engine). */
export const ENGINE_EVENTS = Object.freeze(['engine', 'document', 'build', 'home', 'export', 'settings']);
/** How long a stream the engine refused or closed waits before it is opened again, the nth time in a row. */
export const STREAM_RETRY_MS = Object.freeze([1000, 2000, 5000, 10000]);
// EventSource's readyState once it has given up (it tries again by itself while CONNECTING).
const CLOSED = 2;

const subjectOf = ({ event, data }) => `${event}\u0000${data?.id ?? data?.place ?? ''}`;
// What a subscription names, by the kind a refusal names it as.
const NAMED = Object.freeze({ document: 'documents', place: 'places', export: 'exports' });
const names = (watched, kind) => watched[NAMED[kind]] || [];

/**
 * @param {{ origin?: string, EventSource?: typeof globalThis.EventSource, fetch?: typeof globalThis.fetch,
 *   visibility?: { hidden(): boolean, subscribe(listener: () => void): () => void } | null,
 *   retryMs?: readonly number[], setTimeout?: typeof globalThis.setTimeout, clearTimeout?: typeof globalThis.clearTimeout }} [options]
 *   `visibility`: whether the page is hidden now, and its changes (the page's `visibilitychange`); none: always shown.
 * @returns {import('./types.js').CadEventsPort & { readonly open: boolean, dispose(): void }}
 */
export function createEventStream({ origin = '', EventSource: Source = globalThis.EventSource, fetch: fetchImpl = globalThis.fetch,
  visibility = null, retryMs = STREAM_RETRY_MS, setTimeout: schedule = globalThis.setTimeout, clearTimeout: cancel = globalThis.clearTimeout } = {}) {
  origin = normalizeViewerOrigin(origin);
  const subscriptions = new Set();
  // The last event of each subject heard on this stream (a document's listing, its build, the engine, the settings):
  // a subscription that joins a stream already open hears them first, as the stream's first events would say them.
  const latest = new Map();
  let source = null;
  let address = '';
  let timer = null;
  let failures = 0;
  // Whether the engine answered the last stream opened (null before any was).
  let connected = null;
  let scheduled = false;
  let disposed = false;
  // The stream the engine refused whole, and why: not opened again while it names the same.
  let refusal = null;
  // Each name the engine refused, by kind and name: its refusal, told to whoever names it, and left out of the address.
  const refusedNames = new Map();
  const refusedKey = (kind, name) => `${kind}\u0000${name}`;
  let stopVisibility = () => {};

  const deliver = (event) => { for (const subscription of [...subscriptions]) subscription.onEvent(event); };
  const say = (now) => {
    if (connected === now) return;
    const before = connected;
    connected = now;
    // The first answer is no news: only a change from one to the other is said.
    if (before !== null || !now) deliver({ event: 'connection', data: { connected: now } });
  };

  function wanted() {
    const documents = new Set();
    const places = new Set();
    const exports = new Set();
    for (const { watched } of subscriptions) {
      for (const id of watched.documents || []) documents.add(String(id));
      for (const place of watched.places || []) places.add(String(place));
      for (const job of watched.exports || []) exports.add(String(job));
    }
    // A refused name no subscriber names any more is forgotten (a later one asks again); one still named is left out.
    for (const [key, { data }] of refusedNames) {
      const set = { document: documents, place: places, export: exports }[data.kind];
      if (!set?.has(String(data.name))) refusedNames.delete(key);
      else set.delete(String(data.name));
    }
    // A subscription that names nothing still hears the engine's facts, the settings and the connection: the stream
    // opens with nothing named. Only no subscription at all is no stream.
    if (!subscriptions.size) return '';
    const query = new URLSearchParams();
    for (const id of [...documents].sort()) query.append('doc', id);
    for (const place of [...places].sort()) query.append('home', place);
    for (const job of [...exports].sort()) query.append('export', job);
    return viewerOriginUrl(origin, query.size ? `/api/events?${query}` : '/api/events');
  }

  function close() {
    if (timer !== null) { cancel(timer); timer = null; }
    if (!source) return;
    source.close();
    source = null;
    address = '';
    latest.clear();
  }

  function open(next) {
    close();
    address = next;
    const stream = new Source(next);
    source = stream;
    stream.onopen = () => { if (source === stream) { failures = 0; say(true); } };
    stream.onerror = () => {
      if (source !== stream) return;
      say(false);
      // While it is connecting again by itself, the browser keeps trying; once it has given up, this does.
      if (stream.readyState !== CLOSED) return;
      stream.close();
      // What it was opened for stays its address: the wait is for that stream.
      source = null;
      const wait = retryMs[Math.min(failures, retryMs.length - 1)];
      failures += 1;
      timer = schedule(() => { timer = null; settle(); }, wait);
      // Why, where the engine answered: a refusal of the address is no engine away, and is said. Any other answer (a
      // stream, an error page) is let go at once: it would hold one of the origin's few connections.
      void Promise.resolve().then(() => fetchImpl?.(next, { cache: 'no-store' })).then(async (response) => {
        if (response?.status === 403) {
          // An engine that answers and refuses this page's token (one whose link was replaced, another's on the port):
          // no engine of this page's, said as such.
          let said = '';
          try { said = (await response.json())?.error || ''; } catch { /* not JSON */ }
          if (address === next && said === 'engine token required') deliver({ event: 'connection', data: { connected: false, refused: true } });
          return;
        }
        if (response?.status !== 400) { void response?.body?.cancel?.().catch(() => {}); return; }
        if (address !== next) { void response.body?.cancel?.().catch(() => {}); return; }
        let error = '';
        try { error = (await response.json())?.error || ''; } catch { /* not JSON */ }
        if (address !== next) return;
        if (timer !== null) { cancel(timer); timer = null; }
        refusal = { address: next, event: { event: 'refused', data: { kind: 'watch', error: error || 'The engine would not watch what this page shows.' } } };
        deliver(refusal.event);
      }).catch(() => {});
    };
    // A name the engine does not watch: told to the subscribers naming it, and left out of the next address.
    stream.addEventListener('refused', (message) => {
      if (source !== stream) return;
      let data;
      try { data = JSON.parse(message.data); } catch { return; }
      if (!NAMED[data?.kind]) return;
      const event = { event: 'refused', data };
      refusedNames.set(refusedKey(data.kind, String(data.name)), event);
      for (const subscription of [...subscriptions]) {
        if (names(subscription.watched, data.kind).map(String).includes(String(data.name))) subscription.onEvent(event);
      }
    });
    for (const name of ENGINE_EVENTS) {
      stream.addEventListener(name, (message) => {
        if (source !== stream) return;
        let data;
        try { data = JSON.parse(message.data); } catch { return; }
        const event = { event: name, data };
        latest.set(subjectOf(event), event);
        deliver(event);
      });
    }
  }

  /**
   * Whether the stream open at `held` serves what `next` names: the same documents and places, and every export job
   * of `next` (a job no longer followed, finished or let go, costs nothing to keep named; opening the stream again to
   * drop it would tear down every document's watch on each export's end).
   */
  function serves(held, next) {
    const [open, asked] = [held, next].map(url => new URL(url, 'http://stream.invalid').searchParams);
    const same = key => JSON.stringify(open.getAll(key)) === JSON.stringify(asked.getAll(key));
    return same('doc') && same('home') && asked.getAll('export').every(job => open.getAll('export').includes(job));
  }

  /** The stream as what is subscribed and the page's visibility want it: opened, opened again, or closed. */
  function settle() {
    scheduled = false;
    if (disposed) return;
    const next = visibility?.hidden() ? '' : wanted();
    if (refusal && refusal.address === next) return;
    refusal = null;
    if (next === address && (source || timer !== null)) return;
    if (next && source && serves(address, next)) return;
    if (!next) { close(); return; }
    if (timer !== null && next === address) return;
    open(next);
  }
  const soon = () => {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(settle);
  };

  if (visibility) stopVisibility = visibility.subscribe(soon);

  return {
    get open() { return Boolean(source); },
    subscribe(watched, onEvent) {
      if (disposed) return () => {};
      const subscription = { watched: { documents: [...(watched?.documents || [])], places: [...(watched?.places || [])],
        exports: [...(watched?.exports || [])] }, onEvent };
      subscriptions.add(subscription);
      // What the stream already said is said to this one too; a stream opened again for it says it all anyway.
      const known = [...latest.values()];
      queueMicrotask(() => {
        if (!subscriptions.has(subscription)) return;
        for (const event of known) onEvent(event);
        // A refusal of what is watched with it too: said at once, as the stream is not opened again for it; and of each
        // name it names that the engine refused.
        if (refusal && refusal.address === wanted()) onEvent(refusal.event);
        for (const event of refusedNames.values()) {
          if (names(subscription.watched, event.data.kind).map(String).includes(String(event.data.name))) onEvent(event);
        }
      });
      soon();
      return () => {
        if (!subscriptions.delete(subscription)) return;
        soon();
      };
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      stopVisibility();
      subscriptions.clear();
      close();
    },
  };
}
