import type { LibraryModel } from '@cad/ui/library';
import type { CadUpdateState } from '@cad/core/client';
import type { Bridge, CallOptions, ToolResult } from './bridge';
import { isHostRefusal, type Channel } from './channel';
import { refusalOf } from './unreachable.js';

/**
 * The launch/view protocol this page speaks with `cad-mcp` (its `PROTOCOL`): a launch names a
 * model by its absolute path (`page: viewer`, with its document's read) or the home (`page: home`), and
 * carries what the page needs to start on it alone; a view makes one call a second (`cad_sync`: the
 * agent's requests, the engine's events since its cursor, its answer to a capture) and reaches the
 * engine's routes through `cad_http`. Every one of the page's calls carries its app capability (the launch's
 * `dev.texttocad/httpToken`: `host/capability.ts`): `cad_http` as a header, `cad_sync` as `app`.
 */
export const PROTOCOL = 10;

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
  build?: { state: 'idle' | 'building' | 'failed'; progress: unknown; failure: unknown };
  parameters?: Record<string, unknown>[];
  exports: string[];
  local?: { path: string; project: { id: string; name: string; root: string; folder: string } | null;
    producers: Record<string, unknown>[]; sourcePresent: boolean };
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
  /** The server's version and platform: the page starts on the launch alone. */
  version?: string;
  platform?: string;
  /** The home's library as it stood, so the home draws its cards without asking first. */
  recents?: Recent[];
  /** The projects as they stood (`GET /api/v1/projects`'s): the home's sidebar, at once. */
  projects?: { id: string; name: string; root: string; created: number | null; opened: number | null; missing: boolean }[];
  /** Whether this computer has a chooser for the home's Import (a file, a folder). */
  pick?: boolean;
  /** Whether one chooser there takes a file or a folder (a Mac's): the home's Import is then one button. */
  pickAny?: boolean;
  /** Whether this computer has a file manager Reveal can open: the file menus offer it only where it does. */
  reveal?: boolean;
  /** What the update button shows, as the server last knew it (`auto_update.button`), so it draws with the card; null where cad cannot update itself. */
  cadUpdate?: CadUpdateState | null;
  /**
   * The viewer's page of what the launch shows, with its link (`?token=`), where the engine gives one
   * (`cad_server/mcp/server.py`'s `_reach`): Open in browser's, and the page a view whose host carries
   * none of its calls links instead.
   */
  browser?: string;
}
/**
 * A document in the library every CAD view shares, as `GET /api/v1/documents` lists it: its document's
 * `id`, `kind` and `api`, its record's kind as `record`, always `file` (the home hands it on as the library's, `libraryRow`).
 */
export type Recent = LibraryModel & { id: string; kind: string; record: 'file'; api?: string };
/** What the agent asks of a view, which its sync hands it. */
export type ViewRequest =
  | { seq: number; type: 'show'; launch: Launch }
  | { seq: number; type: 'capture'; requestId: string };
/** One of the engine's events, as a page's event stream carries it (`engine`, `document`, `build`, `home`, `export`, `settings`). */
export interface EngineEvent { event: string; data: Record<string, unknown> }
/** A view's answer to a capture the agent asked of it: the PNG, base64, or why it could not. */
export type CaptureAnswer = { requestId: string; png: string } | { requestId: string; error: string };
export interface HttpReply { status: number; headers: Record<string, string>; body: string }
/** A view's sync (`cad_sync`): what it says, and what comes back. */
export interface SyncRequest {
  view: string; surface: string; model: string | null;
  focused?: boolean; state?: Record<string, unknown>;
  /** What the view watches: documents by id, places of the home, export jobs by id; the engine's events of them come back. */
  watch?: { documents: string[]; places: string[]; exports: string[] };
  /** The cursor the last answer gave, for the same `watch`. */
  cursor?: string;
  capture?: CaptureAnswer;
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

/** Where CAD's server hands the page a launched document's read (`cad_server/mcp/server.py`'s `_DOCUMENT_META`). */
export const DOCUMENT_META = 'dev.texttocad/document';

/** The launch a tool's result carries, with its document's read from the result's UI-only metadata where it has one. */
export function readLaunch(result: ToolResult | undefined): Launch | null {
  const launch = result?.structuredContent?.launch as Launch | undefined;
  if (!launch || typeof launch !== 'object' || (launch.page !== 'home' && launch.page !== 'viewer')) return null;
  const read = (result?._meta as Record<string, unknown> | undefined)?.[DOCUMENT_META] as DocumentRead | undefined;
  return read && typeof read === 'object' && typeof read.id === 'string' ? { ...launch, document: read } : launch;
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
    // A call refused for its capability is no channel: the card cannot reach CAD's server (`Connection.tsx`).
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
