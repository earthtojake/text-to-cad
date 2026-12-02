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

/**
 * What a subscriber watches: documents by id, places of the home (`recents`, `projects`, `project/<id>[/<path>]`), and
 * export jobs by id (the engine's one set of jobs is every view's and page's: a job is heard only where it is named).
 */
export interface Watched {
  documents?: readonly string[];
  places?: readonly string[];
  exports?: readonly string[];
}

/**
 * What a subscriber hears: one of the engine's events (`engine`, `document`, `build`, `home`, `export`, `settings`), or
 * `refused` -- `{kind: 'document' | 'place' | 'export', name, error}`, once -- where the engine refused a name it watches
 * (an id that is no document's, a place that is none, a job it does not hold), which the sync then no longer sends;
 * `{kind: 'watch', error}` where it refused what the view watches as a whole.
 */
export type SyncEvent = EngineEvent | { event: 'refused'; data: { kind: string; name?: string; error: string } };

export interface ViewSync {
  /**
   * Hear the engine's events of what `watched` names, as a page's event stream carries them: `document` and `build`
   * of each document it names, `home` of each place, `export` of each job, and `engine` and `settings` whatever it
   * names; and `refused` of a name the engine refused (`SyncEvent`). First what each is now (what an earlier
   * subscriber already heard, at once; the rest with the next sync), then each change, once, as it is then. The
   * returned function stops it. Every subscriber shares the view's one call a second: what they name together is
   * what it watches.
   */
  subscribe(watched: Watched, onEvent: (event: SyncEvent) => void): () => void;
  /** A person touched this view, or it shows something new: it is the one the agent's tools mean. Syncs now. */
  focus(): void;
  /** Sync until `signal` aborts. */
  run(signal: AbortSignal): void;
}

/** What a capture's picture that could not be sent twice is answered with instead (a host that refuses a long message). */
export const UNSENT_PICTURE = 'the picture could not be sent to CAD\'s server: make the view smaller, then capture again';

type Kind = 'documents' | 'places' | 'exports';
const KINDS: readonly Kind[] = ['documents', 'places', 'exports'];
/** A refused name's kind as the server says it, by what a subscriber names it in. */
const REFUSED_KIND: Record<string, Kind> = { document: 'documents', place: 'places', export: 'exports' };

interface Subscriber { names: Record<Kind, ReadonlySet<string>>; onEvent(event: SyncEvent): void }

/** The thing an event says the state of: one document's files or build, a place, an export job, or the engine's own. */
function subjectOf({ event, data }: EngineEvent): string {
  if (event === 'document' || event === 'build' || event === 'export') return `${event}\u0000${String(data.id)}`;
  if (event === 'home') return `home\u0000${String(data.place)}`;
  return event;
}

/** What an event is of, as a subscriber names it, or null for one every subscriber hears (`engine`, `settings`). */
function namedBy({ event, data }: EngineEvent): [Kind, string] | null {
  if (event === 'document' || event === 'build') return ['documents', String(data.id)];
  if (event === 'export') return ['exports', String(data.id)];
  if (event === 'home') return ['places', String(data.place)];
  return null;
}

function hears(subscriber: Subscriber, event: EngineEvent): boolean {
  const named = namedBy(event);
  return named === null || subscriber.names[named[0]].has(named[1]);
}

/**
 * A view's ONE call to the server, each second (`cad_sync`). Up go what it shows (its model; its
 * state whenever that changed, which is what the agent reads; that a person just touched it), its answer
 * to a capture the agent asked of it, and what its subscribers watch with the cursor the last answer gave.
 * Back come the agent's requests for it and the engine's events since that cursor, which it hands to the
 * subscribers that watch what each is of. Nothing is held open: a host relays every call through a few
 * slots all its views share, and a held one would keep the others' model loads waiting. A sync that
 * brought the agent's requests, or with an answer to send, is followed by the next at once. An answer whose
 * sync failed goes with the next; a picture that failed twice goes as `UNSENT_PICTURE` instead, and an answer
 * that cannot be sent at all is let go, so a host that refuses a long message never stops the sync.
 */
export function createViewSync(server: Pick<Server, 'sync'>,
  view: { id: string; surface: string; model(): string | null }, handlers: ViewSyncHandlers): ViewSync {
  const subscribers = new Set<Subscriber>();
  // Each subject's last event heard, as its data's text: a change is handed on once, and what was heard again
  // (the current state after what is watched changed) not at all.
  const latest = new Map<string, { event: EngineEvent; said: string }>();
  // The names the engine refused, by kind and name: no longer sent while a subscriber names them.
  const refused = new Map<string, SyncEvent & { event: 'refused' }>();
  // The cursor the last answer gave, for what was watched then: sent only while the same is watched, and let go
  // whenever a subscriber comes or goes, so whoever watches anew hears what each thing is now.
  let cursor: { at: string; for: string } | null = null;
  // Captures answered, waiting for the next sync to carry them, each with the syncs that failed to.
  const answers: { answer: CaptureAnswer; failed: number }[] = [];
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

  const hand = (subscriber: Subscriber, event: SyncEvent) => { try { subscriber.onEvent(event); } catch { /* the subscriber's own */ } };
  // The server gone, or back: the view is told, and so is every subscriber (`connection`, as every host's events port
  // says it), which reads again what failed while it was away; the sync then says the state of what is watched again.
  const connection = (connected: boolean, refused?: string) => {
    handlers.connection?.(connected, refused);
    for (const subscriber of [...subscribers]) hand(subscriber, { event: 'connection', data: { connected } });
  };
  const refusedKey = (kind: Kind, name: string) => `${kind}\u0000${name}`;

  async function answer(request: ViewRequest) {
    if (request.type === 'show') { handlers.show(request.launch); return; }
    try {
      const png = await handlers.capture();
      answers.push({ answer: { requestId: request.requestId, png: encodeBase64(new Uint8Array(await png.arrayBuffer())) }, failed: 0 });
    } catch (error) {
      answers.push({ answer: { requestId: request.requestId, error: error instanceof Error ? error.message : String(error) }, failed: 0 });
    }
    wakeNow();
  }

  /** An answer whose sync failed: sent again once; a picture that failed twice, as words; anything else, let go. */
  function unsent(entry: { answer: CaptureAnswer; failed: number }) {
    const failed = entry.failed + 1;
    if (failed < 2) answers.unshift({ answer: entry.answer, failed });
    else if ('png' in entry.answer) answers.unshift({ answer: { requestId: entry.answer.requestId, error: UNSENT_PICTURE }, failed: 1 });
  }

  function changedState(): Record<string, unknown> | undefined {
    try {
      const state = handlers.state();
      return JSON.stringify(state) === sentState ? undefined : state;
    } catch { return undefined; }
  }

  /** Every name the subscribers watch together, refused ones too, by kind. */
  function named(): Record<Kind, Set<string>> {
    const names = { documents: new Set<string>(), places: new Set<string>(), exports: new Set<string>() };
    for (const subscriber of subscribers) for (const kind of KINDS) subscriber.names[kind].forEach(name => names[kind].add(name));
    return names;
  }

  /** What the sync watches: what the subscribers name but the engine refused, or null for nothing (no subscriber). */
  function watching() {
    if (!subscribers.size) return null;
    const names = named();
    const sent = (kind: Kind) => [...names[kind]].filter(name => !refused.has(refusedKey(kind, name))).sort();
    return { documents: sent('documents'), places: sent('places'), exports: sent('exports') };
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

  /** The names the engine refused: each told, once, to the subscribers that name it, and no longer sent. */
  function refusedNow(entries: readonly { kind: string; name?: string; error: string }[]) {
    for (const { kind, name, error } of entries) {
      const as = REFUSED_KIND[kind];
      const said: SyncEvent & { event: 'refused' } = { event: 'refused', data: { kind, ...(name !== undefined ? { name } : {}), error } };
      if (!as || name === undefined) {
        // What it watches refused as a whole: said once, to everyone.
        if (refused.get('watch')?.data.error === error) continue;
        refused.set('watch', said);
        for (const subscriber of [...subscribers]) hand(subscriber, said);
        continue;
      }
      if (refused.has(refusedKey(as, name))) continue;
      refused.set(refusedKey(as, name), said);
      for (const subscriber of [...subscribers]) if (subscriber.names[as].has(name)) hand(subscriber, said);
    }
  }

  return {
    subscribe(watched, onEvent) {
      const subscriber: Subscriber = { names: { documents: new Set(watched.documents ?? []), places: new Set(watched.places ?? []),
        exports: new Set(watched.exports ?? []) }, onEvent };
      subscribers.add(subscriber);
      cursor = null;
      // What is known already, at once; what is not comes with the next sync, which is now.
      const known: SyncEvent[] = [...latest.values()].map(entry => entry.event).filter(event => hears(subscriber, event));
      for (const kind of KINDS) for (const name of subscriber.names[kind]) {
        const said = refused.get(refusedKey(kind, name));
        if (said) known.push(said);
      }
      queueMicrotask(() => { if (subscribers.has(subscriber)) known.forEach(event => hand(subscriber, event)); });
      wakeNow();
      return () => {
        if (!subscribers.delete(subscriber)) return;
        // What no subscriber watches any more is forgotten, its refusal too: watched again, it is heard as it is
        // then, and asked of the engine again.
        cursor = null;
        const still = named();
        for (const [subject, { event }] of latest) {
          const of = namedBy(event);
          if (of && !still[of[0]].has(of[1])) latest.delete(subject);
        }
        for (const kind of KINDS) for (const name of subscriber.names[kind]) if (!still[kind].has(name)) refused.delete(refusedKey(kind, name));
        if (!subscribers.size) refused.delete('watch');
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
              ...(capture ? { capture: capture.answer } : {}),
            }, { signal });
            if (failures >= LOST_AFTER) connection(true);
            failures = 0;
            if (state) sentState = JSON.stringify(state);
            for (const request of reply.requests) void answer(request);
            if (watch) {
              cursor = reply.cursor ? { at: reply.cursor, for: watched } : null;
              heard(reply.events ?? []);
              refusedNow(reply.watchError ?? []);
            }
            // The agent's requests may have more behind them, and an answer waits: ask again at once. Else a second.
            if (!reply.requests.length && !answers.length) await pause(SYNC_MS, signal);
          } catch (error) {
            if (touched) focused = true;
            if (capture) unsent(capture);
            if (signal.aborted) return;
            failures += 1;
            if (failures === LOST_AFTER) connection(false, error instanceof ServerError ? error.message : undefined);
            await pause(Math.min(30_000, 500 * 2 ** Math.min(failures, 6)), signal);
          }
        }
      })();
    },
  };
}
