import type { CadEngineEvent, CadEventsPort } from '@cad/core/client';
import { TUNNEL_ORIGIN } from './parts';

/** How often the documents a view shows are read again (the view's sync's own pace). */
export const DOCUMENT_POLL_MS = 1_000;

/**
 * The CAD app's events port (`CadEventsPort`): the frame holds no stream (a host relays every call through a few slots
 * its views share), so each document a view watches is read again once a second through the tunnel
 * (`GET /api/documents/<id>`, one call for all it watches, one after another), and what moved is said as the
 * engine's stream says it: its listing (`document`, or `{ id, gone: true }`) when its version moves, its build
 * (`build`) when that does, the engine away and back (`connection`). The first read of each is its current state, as a
 * stream's first events are. The home's places are not watched here: the view's sync carries the catalog's revision.
 */
export function createPolledEvents(fetch: typeof globalThis.fetch, { pollMs = DOCUMENT_POLL_MS } = {}): CadEventsPort & { dispose(): void } {
  const subscriptions = new Set<{ documents: readonly string[]; onEvent(event: CadEngineEvent): void }>();
  // What was last said of each document: its version (or gone), and its build.
  const said = new Map<string, { version: string; build: string }>();
  let running: AbortController | null = null;
  let connected = true;
  const deliver = (event: CadEngineEvent) => { for (const { onEvent } of [...subscriptions]) onEvent(event); };
  const watched = () => [...new Set([...subscriptions].flatMap(({ documents }) => documents))];
  const pause = (ms: number, signal: AbortSignal) => new Promise<void>(resolve => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, { once: true });
  });

  async function look(id: string, signal: AbortSignal) {
    const response = await fetch(`${TUNNEL_ORIGIN}/api/documents/${encodeURIComponent(id)}`, { signal, cache: 'no-store' });
    // The engine answered: it is there, and what it says now is said after that.
    if (!connected) { connected = true; deliver({ event: 'connection', data: { connected: true } }); }
    const before = said.get(id);
    if (response.status === 404) {
      if (before?.version !== '') deliver({ event: 'document', data: { id, gone: true } });
      said.set(id, { version: '', build: before?.build ?? '' });
      return;
    }
    if (!response.ok) throw new Error(`the engine answered ${response.status}`);
    const read = await response.json();
    const version = String(read?.version || '');
    const build = read?.build ? JSON.stringify(read.build) : '';
    if (version && version !== before?.version) deliver({ event: 'document', data: { id, version, files: read.files, ...(read.facts ? { facts: read.facts } : {}) } });
    if (build && build !== before?.build) deliver({ event: 'build', data: { id, ...read.build } });
    said.set(id, { version, build });
  }

  function run() {
    if (running) return;
    const controller = new AbortController();
    running = controller;
    const { signal } = controller;
    void (async () => {
      let failures = 0;
      while (!signal.aborted && subscriptions.size) {
        try {
          for (const id of watched()) { if (!signal.aborted) await look(id, signal); }
          failures = 0;
        } catch {
          if (signal.aborted) return;
          failures += 1;
          if (connected) { connected = false; deliver({ event: 'connection', data: { connected: false } }); }
        }
        await pause(failures ? Math.min(10_000, pollMs * 2 ** Math.min(failures, 4)) : pollMs, signal);
      }
    })();
  }

  return {
    subscribe(watching, onEvent) {
      const subscription = { documents: [...(watching?.documents || [])], onEvent };
      subscriptions.add(subscription);
      // A new subscriber hears the current state of what it watches, read afresh.
      for (const id of subscription.documents) said.delete(id);
      run();
      return () => {
        subscriptions.delete(subscription);
        if (!subscriptions.size) { running?.abort(); running = null; said.clear(); }
      };
    },
    dispose() { subscriptions.clear(); running?.abort(); running = null; said.clear(); },
  };
}
