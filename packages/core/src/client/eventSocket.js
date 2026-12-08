// A page's one event socket to its engine (`GET /api/events` upgraded to a WebSocket: `docs/wire-format.md` of cad's
// engine): the events port (`CadEventsPort`) of a page that can hold a connection open (the web's). Every
// subscription names documents and places, or nothing (the engine's facts, the settings and the connection alone,
// which every socket says); the socket says what they name together, `{ watch, cursor }`, as it opens and again,
// whole, whenever that changes, and each answer, `{ events, cursor, refused? }`, is applied by the page's one applier
// of the engine's events (`eventFeed.js`, which the CAD app's sync uses too). It is open only while the page is seen
// (a hidden page needs none) and something is subscribed: so the viewer counts the sockets open as the pages in view
// (its status's `visible`), which cad's own update waits on before it restarts the viewer. Opened again, it says the
// cursor of the last answer, and is told what changed since, or what each thing is now where the engine does not know
// the cursor (another start of it): nothing missed while it was closed stays missed. Where the engine is away the
// socket is tried again, waiting longer each time, and every subscriber is told it went (`connection`,
// `{ connected: false }`; with `refused: true` where an engine answers and refuses this page's credential) and that
// it came back (`{ connected: true }`), before the state it then says. A small message every few minutes
// (`{ keepalive: true }`, `KEEPALIVE_MS`) keeps a proxy between the page and the engine from taking it for idle.

import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';
import { createEventFeed } from './eventFeed.js';

/** How long a socket that closed or never opened waits before it is opened again, the nth time in a row. */
export const SOCKET_RETRY_MS = Object.freeze([1000, 2000, 5000, 10000]);
/** How often an open socket says it is still there: well inside the ten idle minutes a managed WebSocket service allows. */
export const KEEPALIVE_MS = 4 * 60 * 1000;
const OPEN = 1;

/** The socket's address: the events route at `origin` (none: the page's own), as `ws:` or `wss:`. */
export function eventSocketUrl(origin = '', base = globalThis.location?.href ?? 'http://localhost/') {
  const url = new URL(viewerOriginUrl(normalizeViewerOrigin(origin), '/api/events') || '/api/events', base);
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
  return url.href;
}

/**
 * @param {{ origin?: string, WebSocket?: typeof globalThis.WebSocket, fetch?: typeof globalThis.fetch, base?: string,
 *   visibility?: { hidden(): boolean, subscribe(listener: () => void): () => void } | null,
 *   retryMs?: readonly number[], keepaliveMs?: number, setTimeout?: typeof globalThis.setTimeout,
 *   clearTimeout?: typeof globalThis.clearTimeout }} [options]
 *   `visibility`: whether the page is hidden now, and its changes (the page's `visibilitychange`); none: always shown.
 *   `base`: what a page-relative origin is read against (the page's own address).
 * @returns {import('./types.js').CadEventsPort & { readonly open: boolean, dispose(): void }}
 */
export function createEventSocket({ origin = '', WebSocket: Socket = globalThis.WebSocket, fetch: fetchImpl = globalThis.fetch,
  base, visibility = null, retryMs = SOCKET_RETRY_MS, keepaliveMs = KEEPALIVE_MS, setTimeout: schedule = globalThis.setTimeout,
  clearTimeout: cancel = globalThis.clearTimeout } = {}) {
  const url = eventSocketUrl(origin, base);
  const asked = viewerOriginUrl(normalizeViewerOrigin(origin), '/api/events');
  const feed = createEventFeed({ changed: () => settle() });
  let socket = null;
  // Whether the socket now held has opened; the watch it last said (`feed.request`'s key).
  let opened = false;
  let sentKey = null;
  let retry = null;
  let keepalive = null;
  let failures = 0;
  // Whether the engine answered the last socket opened (null before any did).
  let connected = null;
  let disposed = false;
  let stopVisibility = () => {};

  const say = (now) => {
    if (connected === now) return;
    const before = connected;
    connected = now;
    // The first answer is no news: only a change from one to the other is said.
    if (before !== null || !now) feed.say({ event: 'connection', data: { connected: now } });
  };

  function sendWatch() {
    if (!socket || !opened || socket.readyState !== OPEN) return;
    const { watch, cursor, key } = feed.request();
    if (!watch || key === sentKey) return;
    socket.send(JSON.stringify({ watch, cursor }));
    sentKey = key;
  }

  function close() {
    if (keepalive !== null) { cancel(keepalive); keepalive = null; }
    if (!socket) return;
    const held = socket;
    socket = null;
    opened = false;
    sentKey = null;
    try { held.close(1000); } catch { /* closing already */ }
  }

  function aliveSoon(held) {
    keepalive = schedule(() => {
      keepalive = null;
      if (socket !== held || held.readyState !== OPEN) return;
      held.send(JSON.stringify({ keepalive: true }));
      aliveSoon(held);
    }, keepaliveMs);
  }

  /**
   * Why a socket never opened, where the engine answers: one that refuses this page's credential is no engine away.
   * A computer's engine says it as a 403, `engine token required`; a service that asks who is asking, as a 401 (no
   * credential, or a session that ended).
   */
  function learnWhy() {
    void Promise.resolve().then(() => fetchImpl?.(asked || '/api/events', { cache: 'no-store' })).then(async (response) => {
      const status = response?.status;
      let said = '';
      if (status === 403) { try { said = (await response.json())?.error || ''; } catch { /* not JSON */ } }
      else void response?.body?.cancel?.().catch(() => {});
      if (!socket && (status === 401 || said === 'engine token required')) feed.say({ event: 'connection', data: { connected: false, refused: true } });
    }).catch(() => {});
  }

  function open() {
    const held = new Socket(url);
    socket = held;
    opened = false;
    sentKey = null;
    held.onopen = () => {
      if (socket !== held) return;
      opened = true;
      failures = 0;
      say(true);
      sendWatch();
      aliveSoon(held);
    };
    held.onmessage = (message) => {
      if (socket !== held) return;
      let answer;
      try { answer = JSON.parse(String(message.data)); } catch { return; }
      if (answer && typeof answer === 'object') feed.apply(answer, sentKey ?? undefined);
    };
    held.onclose = () => {
      if (socket !== held) return;
      const wasOpen = opened;
      socket = null;
      opened = false;
      sentKey = null;
      if (keepalive !== null) { cancel(keepalive); keepalive = null; }
      say(false);
      if (!wasOpen) learnWhy();
      const wait = retryMs[Math.min(failures, retryMs.length - 1)];
      failures += 1;
      retry = schedule(() => { retry = null; settle(); }, wait);
    };
    held.onerror = () => {};
  }

  /** The socket as what is subscribed and the page's visibility want it: opened, told what is watched now, or closed. */
  function settle() {
    if (disposed) return;
    if (!feed.listening || visibility?.hidden()) {
      if (retry !== null) { cancel(retry); retry = null; }
      close();
      return;
    }
    if (socket) { sendWatch(); return; }
    if (retry !== null) return;
    open();
  }

  if (visibility) stopVisibility = visibility.subscribe(() => queueMicrotask(settle));

  return {
    get open() { return Boolean(socket); },
    subscribe: feed.subscribe,
    dispose() {
      if (disposed) return;
      disposed = true;
      stopVisibility();
      if (retry !== null) { cancel(retry); retry = null; }
      feed.clear();
      close();
    },
  };
}
