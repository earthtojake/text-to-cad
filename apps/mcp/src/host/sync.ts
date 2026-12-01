import { encodeBase64 } from '@cad/core/client';
import { ServerError, type CaptureAnswer, type EngineEvent, type Launch, type Server, type ViewRequest } from './server';

/** How often a view syncs with nothing happening (the server's `views.POLL_SECONDS`). */
export const SYNC_MS = 1_000;
// Syncs failing in a row before a view says its server is gone (about seven seconds, with the backoff).
export const LOST_AFTER = 4;

export interface ViewSyncHandlers {
  /** The agent asked this view to show a model. */
  show(launch: Launch): void;
  /** A PNG of exactly what the view shows now. */
  capture(): Promise<Blob>;
  /** What the view shows and has selected, for the agent (`cad_view`): sent whenever it changes. */
  state(): Record<string, unknown>;
  /**
   * Whether the server still answers: false once `LOST_AFTER` syncs in a row have failed (its process
   * has gone, and the host does not start it again on its own), true when one succeeds again. Where
   * the server did answer, refusing the view (one from before the host restarted it), `refused` is
   * what it said.
   */
  connection?(connected: boolean, refused?: string): void;
}

/** What a subscriber watches: documents by id, places of the home (`recents`, `projects`, `project/<id>[/<path>]`). */
export interface Watched {
  documents?: readonly string[];
  places?: readonly string[];
}

export interface ViewSync {
  /**
   * Hear the engine's events of what `watched` names, as a page's event stream carries them: `document` and `build`
   * of each document it names, `home` of each place, and `engine`, `settings` and `export` whatever it names. First
   * what each is now (what an earlier subscriber already heard, at once; the rest with the next sync), then each
   * change, once, as it is then. The returned function stops it. Every subscriber shares the view's one call a
   * second: what they name together is what it watches.
   */
  subscribe(watched: Watched, onEvent: (event: EngineEvent) => void): () => void;
  /** A person touched this view, or it shows something new: it is the one the agent's tools mean. Syncs now. */
  focus(): void;
  /** Sync until `signal` aborts. */
  run(signal: AbortSignal): void;
}

interface Subscriber { documents: ReadonlySet<string>; places: ReadonlySet<string>; onEvent(event: EngineEvent): void }

/** The thing an event says the state of: one document's files or build, a place, an export job, or the engine's own. */
function subjectOf({ event, data }: EngineEvent): string {
  if (event === 'document' || event === 'build' || event === 'export') return `${event}\u0000${String(data.id)}`;
  if (event === 'home') return `home\u0000${String(data.place)}`;
  return event;
}

function hears(subscriber: Subscriber, { event, data }: EngineEvent): boolean {
  if (event === 'document' || event === 'build') return subscriber.documents.has(String(data.id));
  if (event === 'home') return subscriber.places.has(String(data.place));
  return true;
}

/**
 * A view's ONE call to the server, each second (`cad_sync`). Up go what it shows (its model; its
 * state whenever that changed, which is what the agent reads; that a person just touched it), its answer
 * to a capture the agent asked of it, and what its subscribers watch with the cursor the last answer gave.
 * Back come the agent's requests for it and the engine's events since that cursor, which it hands to the
 * subscribers that watch what each is of. Nothing is held open: a host relays every call through a few
 * slots all its views share, and a held one would keep the others' model loads waiting. A sync that
 * brought the agent's requests, or with an answer to send, is followed by the next at once.
 */
export function createViewSync(server: Pick<Server, 'sync'>,
  view: { id: string; surface: string; model(): string | null }, handlers: ViewSyncHandlers): ViewSync {
  const subscribers = new Set<Subscriber>();
  // Each subject's last event heard, as its data's text: a change is handed on once, and what was heard again
  // (the current state after what is watched changed) not at all.
  const latest = new Map<string, { event: EngineEvent; said: string }>();
  // The cursor the last answer gave, for what was watched then: sent only while the same is watched, so what is
  // watched anew is heard as it is now.
  let cursor: { at: string; for: string } | null = null;
  // Captures answered, waiting for the next sync to carry them.
  const answers: CaptureAnswer[] = [];
  let focused = false;
  let sentState = '';
  let wake: (() => void) | null = null;
  const wakeNow = () => { const resolve = wake; wake = null; resolve?.(); };
  const pause = (ms: number, signal: AbortSignal) => new Promise<void>(resolve => {
    function done() { clearTimeout(timer); signal.removeEventListener('abort', done); if (wake === done) wake = null; resolve(); }
    const timer = setTimeout(done, ms);
    signal.addEventListener('abort', done, { once: true });
    wake = done;
  });

  const hand = (subscriber: Subscriber, event: EngineEvent) => { try { subscriber.onEvent(event); } catch { /* the subscriber's own */ } };

  async function answer(request: ViewRequest) {
    if (request.type === 'show') { handlers.show(request.launch); return; }
    try {
      const png = await handlers.capture();
      answers.push({ requestId: request.requestId, png: encodeBase64(new Uint8Array(await png.arrayBuffer())) });
    } catch (error) {
      answers.push({ requestId: request.requestId, error: error instanceof Error ? error.message : String(error) });
    }
    wakeNow();
  }

  function changedState(): Record<string, unknown> | undefined {
    try {
      const state = handlers.state();
      return JSON.stringify(state) === sentState ? undefined : state;
    } catch { return undefined; }
  }

  /** What the subscribers watch together, or null for nothing (no subscriber: the sync asks for no events). */
  function watching() {
    if (!subscribers.size) return null;
    const documents = new Set<string>(), places = new Set<string>();
    for (const subscriber of subscribers) {
      subscriber.documents.forEach(id => documents.add(id));
      subscriber.places.forEach(place => places.add(place));
    }
    return { documents: [...documents].sort(), places: [...places].sort() };
  }

  function heard(events: readonly EngineEvent[]) {
    for (const event of events) {
      const subject = subjectOf(event);
      const said = JSON.stringify(event.data);
      if (latest.get(subject)?.said === said) continue;
      latest.set(subject, { event, said });
      for (const subscriber of [...subscribers]) if (hears(subscriber, event)) hand(subscriber, event);
    }
  }

  return {
    subscribe(watched, onEvent) {
      const subscriber: Subscriber = { documents: new Set(watched.documents ?? []), places: new Set(watched.places ?? []), onEvent };
      subscribers.add(subscriber);
      // What is known already, at once; what is not comes with the next sync, which is now.
      const known = [...latest.values()].map(entry => entry.event).filter(event => hears(subscriber, event));
      queueMicrotask(() => { if (subscribers.has(subscriber)) known.forEach(event => hand(subscriber, event)); });
      wakeNow();
      return () => {
        if (!subscribers.delete(subscriber)) return;
        // What no subscriber watches any more is forgotten: watched again, it is heard as it is then.
        const still = watching();
        for (const [subject, { event }] of latest) {
          const { id, place } = event.data;
          if ((event.event === 'document' || event.event === 'build') && !still?.documents.includes(String(id))) latest.delete(subject);
          if (event.event === 'home' && !still?.places.includes(String(place))) latest.delete(subject);
        }
      };
    },
    focus() { focused = true; wakeNow(); },
    run(signal) {
      void (async () => {
        let failures = 0;
        while (!signal.aborted) {
          // Every view syncs, seen or not: a tab in the background is current when it is shown.
          const watch = watching();
          const watched = JSON.stringify(watch);
          const state = changedState();
          const touched = focused;
          focused = false;
          const capture = answers.shift();
          try {
            const reply = await server.sync({
              view: view.id, surface: view.surface, model: view.model(),
              ...(touched ? { focused: true } : {}),
              ...(state ? { state } : {}),
              ...(watch ? { watch, ...(cursor?.for === watched ? { cursor: cursor.at } : {}) } : {}),
              ...(capture ? { capture } : {}),
            }, { signal });
            if (failures >= LOST_AFTER) handlers.connection?.(true);
            failures = 0;
            if (state) sentState = JSON.stringify(state);
            for (const request of reply.requests) void answer(request);
            if (watch) {
              cursor = reply.cursor ? { at: reply.cursor, for: watched } : null;
              heard(reply.events ?? []);
            }
            // The agent's requests may have more behind them, and an answer waits: ask again at once. Else a second.
            if (!reply.requests.length && !answers.length) await pause(SYNC_MS, signal);
          } catch (error) {
            if (touched) focused = true;
            if (capture) answers.unshift(capture);
            if (signal.aborted) return;
            failures += 1;
            if (failures === LOST_AFTER) handlers.connection?.(false, error instanceof ServerError ? error.message : undefined);
            await pause(Math.min(30_000, 500 * 2 ** Math.min(failures, 6)), signal);
          }
        }
      })();
    },
  };
}
