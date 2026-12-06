import type { Bridge } from '../host/bridge';

/** How often a view syncs: once a second, as the computer's views do (`host/sync.ts`). */
export const SYNC_MS = 1000;
/** Syncs failed in a row after which the view says its server stopped answering. */
export const LOST_AFTER = 4;

/** What the hosted `cad_show` asked of the view: a document, by its id, name and page, and what that page is of. */
export interface HostedShow { document: string; name: string; link: string; kind: 'document' | 'share' }
export interface HostedSyncReply { show: HostedShow | null; revisions: Record<string, number> }

/**
 * A view's one call each second to the hosted MCP server (`cad_sync`), answered at once: up go its id, what it shows
 * (a document's or share's id) and the documents it follows (`watch`); back come what `cad_show` asked of it since
 * (`show`, once) and the current revision of each document it follows (`revisions`), which tell the view a rebuild
 * moved its document on, so it asks for nothing on a timer of its own. A call the host refused or that failed is
 * tried again at the next tick; `LOST_AFTER` in a row say the server stopped (`connection(false)`), and the next that
 * comes back says it is back.
 */
export function createHostedSync(bridge: Pick<Bridge, 'callTool'>, view: string,
  state: { document(): string | null; watch(): string[] },
  on: { show(shown: HostedShow): void; revisions(revisions: Record<string, number>): void; connection(connected: boolean): void }) {
  let failures = 0;
  let wake: (() => void) | null = null;
  async function once(signal: AbortSignal): Promise<boolean> {
    const document = state.document();
    const watch = state.watch();
    try {
      const result = await bridge.callTool('cad_sync', { view, ...(document ? { document } : {}), ...(watch.length ? { watch } : {}) },
        { signal, timeoutMs: 15_000 });
      if (result.isError) throw new Error('refused');
      const reply = (result.structuredContent ?? {}) as Partial<HostedSyncReply>;
      if (failures >= LOST_AFTER) on.connection(true);
      failures = 0;
      if (reply.revisions && typeof reply.revisions === 'object') on.revisions(reply.revisions);
      if (reply.show && typeof reply.show.link === 'string') { on.show(reply.show); return true; }
    } catch {
      if (signal.aborted) return false;
      failures += 1;
      if (failures === LOST_AFTER) on.connection(false);
    }
    return false;
  }
  return {
    /** Sync until `signal` aborts: at once, then each second; one that brought a show is followed by the next at once. */
    async run(signal: AbortSignal) {
      while (!signal.aborted) {
        const again = await once(signal);
        if (signal.aborted || again) continue;
        await new Promise<void>(resolve => {
          const timer = setTimeout(done, SYNC_MS);
          function done() { clearTimeout(timer); signal.removeEventListener('abort', done); wake = null; resolve(); }
          wake = done;
          signal.addEventListener('abort', done);
        });
      }
    },
    /** Sync now: the view shows something new. */
    now() { wake?.(); },
  };
}
