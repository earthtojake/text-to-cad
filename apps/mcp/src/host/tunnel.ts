import { createCadClient, createDerivedClient, createWorkspace, DERIVED, encodeBase64 } from '@cad/core/client';
import type { CadClientOptions, CadEventsPort } from '@cad/core/client';
import { HostError } from './bridge';
import { isHostRefusal } from './channel';
import { FIRST_PART, partOf, replyBody, TUNNEL_ORIGIN, wholeOfParts, type TunnelReply } from './parts';
import { ServerError, type Server } from './server';

export { decodeBase64, TUNNEL_ORIGIN, TUNNEL_REPLY_MAX_BYTES } from './parts';

const NULL_BODY = new Set([101, 103, 204, 205, 304]);

/**
 * Why a `cad_http` call got no reply, in words a person can act on, as the view shows a request's
 * failure: the engine's own reason where it gave one (an answer that was an error), never the
 * host's or the transport's own text (`host/channel.ts`).
 */
export function tunnelFailure(error: unknown): string {
  if (isHostRefusal(error)) return 'This chat cannot connect to CAD\'s engine.';
  if (error instanceof HostError && error.kind === 'timeout') return 'The CAD plugin did not answer in time.';
  if (error instanceof ServerError) return error.message;
  return 'The CAD plugin could not be reached.';
}

/**
 * A `fetch` over `cad_http`. It is a distinct function (never a patched
 * `window.fetch`), so the CAD client hands workers bytes rather than URLs they could not reach.
 * A GET asks for its first part and gets the rest a part at a time (`host/parts.ts`'s `wholeOfParts`).
 */
export function createTunnelFetch(server: Pick<Server, 'http'>): typeof fetch {
  return async (input, init) => {
    const request = new Request(input, init);
    const method = request.method.toUpperCase();
    const target = new URL(request.url);
    const body = method === 'GET' || method === 'HEAD' ? '' : encodeBase64(new Uint8Array(await request.arrayBuffer()));
    const headers: Record<string, string> = {};
    request.headers.forEach((value, name) => { headers[name] = value; });
    const send = async (range?: string, etag?: string): Promise<TunnelReply> => {
      const asked = range ? { ...headers, range, ...(etag ? { 'if-range': etag } : {}) } : headers;
      try {
        return await server.http({ method, url: target.href, headers: asked, body }, { signal: request.signal });
      } catch (error) {
        if (request.signal.aborted) throw request.signal.reason ?? error;
        // What fetch itself throws for a request that never got a response, in words of ours.
        throw new TypeError(tunnelFailure(error));
      }
    };
    const reply = await send(method === 'GET' ? FIRST_PART : undefined);
    if (method === 'GET' && partOf(reply)) return wholeOfParts(reply, send);
    const bytes = method === 'HEAD' || NULL_BODY.has(reply.status) ? null : await replyBody(reply);
    return new Response(bytes, { status: reply.status, headers: reply.headers });
  };
}

/**
 * What the viewer's pages derived of kernel documents, kept on the computer's disk (`/api/derived`), read over
 * `cad_http` (`tunnel`) as the web page reads it: the artifacts the viewer needs to draw a document that a page on this
 * computer already made, so the frame derives none of them again. Read only: the frame never writes there (what it
 * derives its own store keeps, `host/files.ts`), and a read that fails or is refused answers nothing, so the frame
 * derives what it reads, as with no store.
 */
export function createTunnelDerived(tunnel: typeof fetch) {
  return createDerivedClient({ url: `${TUNNEL_ORIGIN}${DERIVED}`, fetch: tunnel, name: 'disk' });
}

/**
 * A CAD client whose requests travel over `cad_http` (`tunnel`). A view's client hears its documents' changes from its
 * sync (`events`: `host/sync.ts`'s `subscribe`), keeps their files in the frame (`store`: `host/files.ts`), opens a
 * document its launch carried with that read (`given`: `host/launched.ts`) and reads what the computer's viewer keeps
 * of what its pages derived (`derived`: `createTunnelDerived`).
 */
export function createTunnelClient(tunnel: typeof fetch, options: Omit<CadClientOptions, 'origin' | 'fetch'> = {}) {
  // No HTTP cache sees the tunnel: the view core's module is kept in the browser's store, where the frame has one.
  return createCadClient({ derived: createTunnelDerived(tunnel), ...options, origin: TUNNEL_ORIGIN, fetch: tunnel,
    keepViewCore: true });
}

/**
 * The engine's workspace through the tunnel (`Workspace`): the home, the settings, the engine itself, heard on the
 * view's sync (`events`), starting from the engine's description the launch carried (`server`) and, on the home, its
 * read of Recents (`given`). A picture is its bytes (`inline`): the frame cannot load the tunnel's addresses.
 */
export function createTunnelWorkspace(tunnel: typeof fetch, { server = null, events = null, given = [] }: {
  server?: object | null; events?: CadEventsPort | null; given?: readonly object[] } = {}) {
  return createWorkspace({ origin: TUNNEL_ORIGIN, fetch: tunnel, server, events, inline: true, given });
}
