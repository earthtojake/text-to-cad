import type { Bridge, CallOptions, ToolResult } from './bridge';
import { isHostRefusal, type Channel } from './channel';
import { refusalOf } from './unreachable.js';

/**
 * The launch/view protocol this page speaks with `cad-mcp` (its `PROTOCOL`): a launch names a
 * model by its absolute path (`page: viewer`, with its document's read) or the home (`page: home`, with the home's
 * read of Recents), and carries what the page needs to start on it alone (the engine's description); a view makes one
 * call a second while it is seen, the pace each answer sets (`cad_sync`: the agent's shows and the engine's events
 * since its cursor) and reaches the engine's
 * routes through `cad_http`. Every one of the page's calls carries its app capability (the launch's
 * `dev.texttocad/httpToken`: `host/capability.ts`): `cad_http` as a header, `cad_sync` as `app`.
 */
export const PROTOCOL = 11;

/**
 * A document's read, as the engine answers `GET /api/documents/<id>` (its wire format): the document's id, kind and
 * name, its version and each of its files' (opaque), and what else the engine knows of it.
 */
export interface DocumentRead {
  id: string;
  kind: string;
  name: string;
  version: string;
  files: { name: string; size: number; version: string }[];
  facts?: Record<string, unknown>;
  parameters?: Record<string, unknown>[];
  exports: string[];
  local?: { path: string; project: { id: string; name: string; root: string; folder: string } | null };
}

/** What an opening tool tells the page to show. The server decides all of it. */
export interface Launch {
  protocol: number;
  page: 'home' | 'viewer';
  surface?: string;
  /** The model, by its absolute path; null on the home. */
  model: string | null;
  /**
   * The model's document's read, where the engine could read it: the view's first request is for its bytes. It reaches
   * the page alone: in a tool result's UI-only metadata (`DOCUMENT_META`, which `readLaunch` puts here), and in a show
   * the sync carries; never where the model reads the launch.
   */
  document?: DocumentRead;
  /** The server's version: a page of another protocol names it as it says it cannot show the launch. */
  version?: string;
  /**
   * The engine's description (`GET /api/server`'s, as it answers this session): what it does for the page, as data,
   * its platform and its update, so the page starts on the launch alone. Like the document's read it reaches the page
   * alone (`SERVER_META`, which `readLaunch` puts here).
   */
  server?: Record<string, unknown>;
  /** The home's read of Recents (`GET /api/home?place=recents`'s), on the home's launch: the page's alone (`HOME_META`). */
  home?: Record<string, unknown>;
  /**
   * The viewer's page of what the launch shows, with its link (`?token=`), where the engine gives one
   * (`cad/_mcp/server.py`'s `_reach`): Open in browser's, and the page a view whose host carries
   * none of its calls links instead.
   */
  browser?: string;
}
/** What the agent asks of a view, which its sync hands it: a model to show. */
export interface ViewRequest { seq: number; type: 'show'; launch: Launch }
/** One of the engine's events, as a page's event socket carries it (`engine`, `document`, `build`, `home`, `export`, `settings`). */
export interface EngineEvent { event: string; data: Record<string, unknown> }
export interface HttpReply { status: number; headers: Record<string, string>; body: string }
/** A view's sync (`cad_sync`): what it says, and what comes back. */
export interface SyncRequest {
  view: string; surface: string; model: string | null;
  /** A person just touched the view, or it shows something new: the agent's shows go to it. */
  focused?: boolean;
  /**
   * No one sees the view (its page hidden, its frame out of sight): its last sync until someone does, which the
   * server keeps it for (the agent's shows wait for it) far longer than it waits for a view in sight.
   */
  seen?: false;
  /** What the view watches: documents by id and places of the home; the engine's events of them come back. */
  watch?: { documents: string[]; places: string[] };
  /** The cursor the last answer gave, for the same `watch`. */
  cursor?: string;
}
export interface SyncReply {
  /** What the agent asks of the view. */
  requests: ViewRequest[];
  /** The engine's events of what the view watches since its cursor (what each is now, with none), and the next cursor. */
  events?: EngineEvent[];
  cursor?: string;
  /**
   * Each name the engine refused, and why (`kind` `document`, `place` or `export`, with its `name`), the rest watched
   * and answered; `kind` `watch` where it refused what the view watches as a whole. The agent's requests come regardless.
   */
  watchError?: { kind: string; name?: string; error: string }[];
  /** How long the view waits before it syncs again, in milliseconds (the server's `views.POLL_SECONDS`): `host/sync.ts`. */
  nextSyncMs?: number;
}

/** Why CAD's server refused one of this page's own calls for its capability (`host/unreachable.js`'s `refusalOf`). */
export type Refusal = 'capability' | 'stale';

/** An answer of CAD's server that says it failed: in its words, and, where it refused the page's capability, why. */
export class ServerError extends Error {
  readonly refused: Refusal | null;
  constructor(message: string, refused: Refusal | null = null) { super(message); this.name = 'ServerError'; this.refused = refused; }
}

/** What a tool result says, in its first text block, or `fallback`. */
export const toolText = (result: ToolResult, fallback = 'CAD could not do that.') =>
  result.content?.find(part => part.type === 'text')?.text || fallback;

/**
 * Where CAD's server hands the page what it starts on, in a tool result's UI-only metadata (`cad/_mcp/server.py`'s
 * `_DOCUMENT_META`, `_SERVER_META`, `_HOME_META`): a launched document's read, the engine's description, the home's read.
 */
export const DOCUMENT_META = 'dev.texttocad/document';
export const SERVER_META = 'dev.texttocad/server';
export const HOME_META = 'dev.texttocad/home';

/** The launch a tool's result carries, with what the result's UI-only metadata carries for the page beside it. */
export function readLaunch(result: ToolResult | undefined): Launch | null {
  const launch = result?.structuredContent?.launch as Launch | undefined;
  if (!launch || typeof launch !== 'object' || (launch.page !== 'home' && launch.page !== 'viewer')) return null;
  const meta = (result?._meta as Record<string, unknown> | undefined) ?? {};
  const object = (value: unknown) => (value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null);
  const read = object(meta[DOCUMENT_META]) as DocumentRead | null;
  const server = object(meta[SERVER_META]);
  const home = object(meta[HOME_META]);
  return { ...launch, ...(read && typeof read.id === 'string' ? { document: read } : {}), ...(server ? { server } : {}), ...(home ? { home } : {}) };
}

/**
 * CAD's server, as this page calls it through the host. Each call tells `channel` how it went: it came
 * back (the host carries calls), or the host refused it itself (`host/channel.ts`).
 */
export function createServer(bridge: Pick<Bridge, 'callTool'>, appToken: string,
  channel?: Pick<Channel, 'answered' | 'refused' | 'refusedCapability'>) {
  async function call<T>(name: string, args: Record<string, unknown> = {}, options?: CallOptions): Promise<T> {
    let result: ToolResult;
    try {
      result = await bridge.callTool(name, args, options);
    } catch (error) {
      if (isHostRefusal(error)) channel?.refused();
      throw error;
    }
    const refused = refusalOf(result);
    // A call refused for its capability reaches nothing: the page asks for its launch again (`Connection.tsx`).
    if (refused) channel?.refusedCapability(refused); else channel?.answered();
    if (result.isError) throw new ServerError(toolText(result), refused);
    return (result.structuredContent || {}) as T;
  }
  return {
    /** This view's one call each second (`host/sync.ts`). */
    sync: (request: SyncRequest, options?: CallOptions) =>
      call<SyncReply>('cad_sync', { ...request, app: appToken }, options).then(value => ({ ...value, requests: value.requests || [] })),
    /** One request to the viewer's routes (`host/tunnel.ts`): everything else the page asks of the server. */
    http: (args: { method: string; url: string; headers: Record<string, string>; body: string }, options?: CallOptions) =>
      call<HttpReply>('cad_http', { ...args, headers: { ...args.headers, 'x-cad-app': appToken } }, options),
  };
}
export type Server = ReturnType<typeof createServer>;
