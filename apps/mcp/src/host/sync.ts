import { createEventFeed } from '@cad/core/client';
import type { Bridge } from './bridge';
import { ServerError, type EngineEvent, type Launch, type Server } from './server';

/** How long a view waits between syncs where the answer does not say (the computer's server says 1000: `views.POLL_SECONDS`). */
export const SYNC_MS = 1_000;
/** The least and the most a view waits between syncs, whatever an answer says (`nextSyncMs`). */
export const SYNC_MIN_MS = 250;
export const SYNC_MAX_MS = 60_000;
// Syncs failing in a row before a view says its server is gone (about seven seconds, with the backoff).
export const LOST_AFTER = 4;
/**
 * How often a view no one sees syncs where its server cannot be told it is unseen (the hosted service's, which forgets
 * a view it has not heard from in a minute): inside that minute, so the agent's shows still reach it. It exists only for
 * such a server: one that takes `seen: false` keeps an unseen view, and the view asks nothing until it is seen.
 */
export const HIDDEN_SYNC_MS = 30_000;

/** How long to wait after an answer that said `nextSyncMs`: what it said, within bounds; else `SYNC_MS`. */
export function paceOf(nextSyncMs: unknown): number {
  if (typeof nextSyncMs !== 'number' || !Number.isFinite(nextSyncMs)) return SYNC_MS;
  return Math.min(SYNC_MAX_MS, Math.max(SYNC_MIN_MS, Math.round(nextSyncMs)));
}

/** Whether a person can see the view now, and its changes. */
export interface ViewVisibility {
  seen(): boolean;
  subscribe(listener: () => void): () => void;
}

/**
 * Whether anyone can see this frame: its page is not hidden (`visibilitychange`: the host's tab or window in the
 * background) and some of it is on screen (an `IntersectionObserver` on the frame's own document, which a frame of
 * another origin than the host's may use: a conversation scrolled past the view). Before the observer first answers,
 * it is taken to be seen. The host's teardown of the view (`ui/resource-teardown`) ends its sync where it is run.
 */
export function viewVisibility(page: Document = globalThis.document): ViewVisibility {
  let onScreen = true;
  const listeners = new Set<() => void>();
  let observer: IntersectionObserver | null = null;
  const changed = () => { for (const listener of [...listeners]) listener(); };
  return {
    seen: () => page?.visibilityState !== 'hidden' && onScreen,
    subscribe(listener) {
      listeners.add(listener);
      if (listeners.size === 1) {
        page?.addEventListener?.('visibilitychange', changed);
        if (typeof IntersectionObserver === 'function' && page?.documentElement) {
          observer = new IntersectionObserver(entries => {
            const now = entries.at(-1)?.isIntersecting ?? onScreen;
            if (now === onScreen) return;
            onScreen = now;
            changed();
          });
          observer.observe(page.documentElement);
        }
      }
      return () => {
        if (!listeners.delete(listener) || listeners.size) return;
        page?.removeEventListener?.('visibilitychange', changed);
        observer?.disconnect();
        observer = null;
        onScreen = true;
      };
    },
  };
}

/** What one sync told the loop: whether to ask again at once (it brought the agent's shows), and the pace it set. */
export interface Synced { again?: boolean; nextSyncMs?: unknown }

/**
 * A view's ONE sync loop, which the computer's views and the hosted service's share: `call` makes one sync (`seen`,
 * whether anyone can see the view) and says how it went; the loop asks again at the pace the answer set (`paceOf`),
 * at once where it brought the agent's shows, and after a failure a little later each time (`LOST_AFTER` in a row say
 * the server is gone, `connection(false, what it said)`; the next answer that it is back). While no one sees the view
 * it asks once more, saying so, and then not at all until someone does (`hiddenMs` null: its server keeps it), or only
 * each `hiddenMs` (a server that cannot be told); seen again, it asks at once. `now()` asks at once too.
 */
export function createSyncLoop(call: (signal: AbortSignal, seen: boolean) => Promise<Synced>,
  { connection = () => {}, visibility = null, hiddenMs = null }: {
    connection?: (connected: boolean, refused?: string) => void; visibility?: ViewVisibility | null; hiddenMs?: number | null;
  } = {}) {
  let wake: (() => void) | null = null;
  const pause = (ms: number | null, signal: AbortSignal) => new Promise<void>(resolve => {
    function done() { if (timer !== null) clearTimeout(timer); signal.removeEventListener('abort', done); if (wake === done) wake = null; resolve(); }
    const timer = ms === null ? null : setTimeout(done, ms);
    signal.addEventListener('abort', done, { once: true });
    wake = done;
  });
  const now = () => { const resolve = wake; wake = null; resolve?.(); };
  return {
    now,
    /** Sync until `signal` aborts (the view's end: the host's teardown of it). */
    run(signal: AbortSignal): Promise<void> {
      const stop = visibility?.subscribe(now) ?? (() => {});
      signal.addEventListener('abort', stop, { once: true });
      return (async () => {
        let failures = 0;
        // Whether the last answer was to a sync that said no one sees the view.
        let toldUnseen = false;
        while (!signal.aborted) {
          const seen = visibility?.seen() ?? true;
          if (!seen && toldUnseen) {
            await pause(hiddenMs, signal);
            if (!(visibility?.seen() ?? true) && hiddenMs === null) continue;
            toldUnseen = false;
            continue;
          }
          try {
            const synced = await call(signal, seen);
            if (signal.aborted) return;
            if (failures >= LOST_AFTER) connection(true);
            failures = 0;
            toldUnseen = !seen;
            if (synced.again && seen) continue;
            if (seen) await pause(paceOf(synced.nextSyncMs), signal);
          } catch (error) {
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

export interface ViewSyncHandlers {
  /** The agent asked this view to show a model. */
  show(launch: Launch): void;
  /**
   * Whether the server still answers: false once `LOST_AFTER` syncs in a row have failed (its process
   * has gone, and the host does not start it again on its own), true when one succeeds again. Where
   * the server did answer, refusing the view (one from before the host restarted it), `refused` is
   * what it said.
   */
  connection?(connected: boolean, refused?: string): void;
}

/** What a subscriber watches: documents by id, and places of the home (`recents`, `projects`, `project/<id>[/<path>]`). */
export interface Watched {
  documents?: readonly string[];
  places?: readonly string[];
}

/**
 * What a subscriber hears: one of the engine's events (`engine`, `document`, `build`, `home`, `settings`), or
 * `refused` -- `{kind: 'document' | 'place', name, error}`, once -- where the engine refused a name it watches
 * (an id that is no document's, a place that is none), which the sync then no longer sends;
 * `{kind: 'watch', error}` where it refused what the view watches as a whole.
 */
export type SyncEvent = EngineEvent | { event: 'refused'; data: { kind: string; name?: string; error: string } };

export interface ViewSync {
  /**
   * Hear the engine's events of what `watched` names, as a page's event socket carries them: `document` and `build`
   * of each document it names, `home` of each place, and `engine` and `settings` whatever it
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

/**
 * A view's ONE call to the computer's server, each second while it is seen (`cad_sync`, the pace each answer sets).
 * Up go what it shows (its model; that a person just touched it, which makes it the view the agent's shows go to;
 * that no one sees it, on its last call until someone does) and what its subscribers watch with the cursor the last
 * answer gave. Back come the agent's shows for it and the engine's events since that cursor, which the page's one
 * applier of the engine's events (`createEventFeed`, the web page's socket's too) hands to the subscribers that watch
 * what each is of. Nothing is held open: a host relays every call through a few slots all its views share, and a held
 * one would keep the others' model loads waiting. A sync that brought the agent's shows is followed by the next at once.
 */
export function createViewSync(server: Pick<Server, 'sync'>,
  view: { id: string; surface: string; model(): string | null }, handlers: ViewSyncHandlers,
  { visibility = null }: { visibility?: ViewVisibility | null } = {}): ViewSync {
  let focused = false;
  // Told in a microtask when a subscriber comes or goes: the next sync is now.
  const feed = createEventFeed({ changed: () => loop.now() });
  const loop = createSyncLoop(async (signal, seen) => {
    const { watch, cursor, key } = feed.request();
    const touched = focused;
    focused = false;
    try {
      const reply = await server.sync({
        view: view.id, surface: view.surface, model: view.model(),
        ...(touched ? { focused: true } : {}),
        ...(seen ? {} : { seen: false as const }),
        ...(watch ? { watch, ...(cursor ? { cursor } : {}) } : {}),
      }, { signal });
      for (const request of reply.requests) if (request.type === 'show') handlers.show(request.launch);
      if (watch) feed.apply({ events: reply.events ?? [], cursor: reply.cursor, refused: reply.watchError ?? [] }, key);
      // The agent's requests may have more behind them: ask again at once.
      return { again: reply.requests.length > 0, nextSyncMs: reply.nextSyncMs };
    } catch (error) {
      if (touched) focused = true;
      throw error;
    }
  }, {
    visibility,
    // The server gone, or back: the view is told, and so is every subscriber (`connection`, as every host's events port
    // says it), which reads again what failed while it was away; the sync then says the state of what is watched again.
    connection: (connected, refused) => {
      handlers.connection?.(connected, refused);
      feed.say({ event: 'connection', data: { connected } });
    },
  });
  return {
    subscribe: (watched, onEvent) => feed.subscribe(watched, onEvent as (event: unknown) => void),
    focus() { focused = true; loop.now(); },
    run(signal) { void loop.run(signal); },
  };
}

/** What the hosted `cad_show` asked of the view: a document, by its id, name and page, and what that page is of. */
export interface HostedShow { document: string; name: string; link: string; kind: 'document' | 'share' }
export interface HostedSyncReply { show: HostedShow | null; revisions: Record<string, number>; nextSyncMs?: number }

/**
 * A view's one call to the hosted MCP server (`cad_sync`), on the same loop as the computer's views: up go its id,
 * what it shows (a document's or share's id) and the documents it follows (`watch`); back come what `cad_show` asked
 * of it since (`show`, once) and the current revision of each document it follows (`revisions`), which tell the view a
 * rebuild moved its document on, so it asks for nothing on a timer of its own. Its server cannot be told no one sees
 * the view, and forgets one it has not heard from in a minute: unseen, it asks each `HIDDEN_SYNC_MS`.
 */
export function createHostedSync(bridge: Pick<Bridge, 'callTool'>, view: string,
  state: { document(): string | null; watch(): string[] },
  on: { show(shown: HostedShow): void; revisions(revisions: Record<string, number>): void; connection(connected: boolean): void },
  { visibility = null }: { visibility?: ViewVisibility | null } = {}) {
  const loop = createSyncLoop(async signal => {
    const document = state.document();
    const watch = state.watch();
    const result = await bridge.callTool('cad_sync', { view, ...(document ? { document } : {}), ...(watch.length ? { watch } : {}) },
      { signal, timeoutMs: 15_000 });
    if (result.isError) throw new Error('refused');
    const reply = (result.structuredContent ?? {}) as Partial<HostedSyncReply>;
    if (reply.revisions && typeof reply.revisions === 'object') on.revisions(reply.revisions);
    const shown = Boolean(reply.show && typeof reply.show.link === 'string');
    if (shown) on.show(reply.show!);
    return { again: shown, nextSyncMs: reply.nextSyncMs };
  }, { visibility, hiddenMs: HIDDEN_SYNC_MS, connection: connected => on.connection(connected) });
  return {
    /** Sync until `signal` aborts: at once, then at the server's pace; one that brought a show is followed by the next at once. */
    run: (signal: AbortSignal) => loop.run(signal),
    /** Sync now: the view shows something new. */
    now: loop.now,
  };
}
