import { createCadClient, encodeBase64 } from '@cad/core/client';
import { createPolledEvents } from './documentEvents';
import type { CadClientOptions } from '@cad/core/client';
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
    // Host call slots must remain available while the page waits for a model edit.
    if (target.pathname.endsWith('/version')) target.searchParams.set('wait', '0');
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
 * A CAD client whose requests travel over `cad_http` (`tunnel`), its documents followed by reading them again once a
 * second through it (`createPolledEvents`, the frame's events port).
 */
export function createTunnelClient(tunnel: typeof fetch, options: Omit<CadClientOptions, 'origin' | 'fetch'> = {}) {
  const events = createPolledEvents(tunnel);
  // No HTTP cache sees the tunnel: the view core's module is kept in the browser's store, where the frame has one.
  const client = createCadClient({ events, ...options, origin: TUNNEL_ORIGIN, fetch: tunnel, keepViewCore: true });
  const dispose = client.dispose;
  client.dispose = () => { dispose(); events.dispose(); };
  return client;
}
