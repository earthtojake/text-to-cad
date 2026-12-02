/**
 * A `cad_http` reply's body, read whole, the one way both the app's tunnel (`host/tunnel.ts`) and the shell
 * a host keeps (`host/shell.ts`, its read of the app) read one. It imports nothing: the shell is a small
 * bundle of its own, which loads before the app.
 */

/**
 * The origin a `cad_http` request is spelled on. The page's own address is the host's sandbox, not a
 * server, so every request URL is absolute on this placeholder; the server reads only its path and query.
 */
export const TUNNEL_ORIGIN = 'http://cad.invalid';

/**
 * The most body one `cad_http` reply carries (`cad_server/mcp/tunnel.py`'s `MAX_REPLY_BYTES`): one
 * part of a longer body. A reply crosses the host's
 * JSON-RPC channel as one message, its body base64, 4/3 of its size, and a host reads its
 * server's messages with a ceiling: the MCP TypeScript SDK's stdio reader stops at 10 MiB unless
 * a host sets more (Claude Code reads 16 MiB, Claude Desktop sets 32 MiB), and a longer message
 * closes the connection, which ends the server and every view on it. 4 MiB is a message under
 * 5.6 MB, and loads as fast as 8 MiB did.
 */
export const TUNNEL_REPLY_MAX_BYTES = 4 * 1024 * 1024;

/** The range a GET asks for first: as much as one reply carries. */
export const FIRST_PART = `bytes=0-${TUNNEL_REPLY_MAX_BYTES - 1}`;

/**
 * A `cad_http` reply. `encoding: 'gzip'`: the server gzipped the body for the trip
 * (`cad_server/mcp/tunnel.py`), and its headers describe the inflated body.
 */
export interface TunnelReply { status: number; headers: Record<string, string>; body: string; encoding?: string }

export function decodeBase64(text: string): Uint8Array<ArrayBuffer> {
  const native = (Uint8Array as unknown as { fromBase64?: (value: string) => Uint8Array<ArrayBuffer> }).fromBase64;
  if (typeof native === 'function') return native(text);
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
  return bytes;
}

/** The bytes a gzip stream holds. */
async function gunzip(bytes: Uint8Array<ArrayBuffer>): Promise<Uint8Array<ArrayBuffer>> {
  const source = new ReadableStream<Uint8Array<ArrayBuffer>>({
    start(controller) { controller.enqueue(bytes); controller.close(); },
  });
  return new Uint8Array(await new Response(source.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
}

/** A reply's body as the route wrote it: inflated when it travelled gzipped. */
export async function replyBody(reply: TunnelReply): Promise<Uint8Array<ArrayBuffer>> {
  const bytes = decodeBase64(reply.body || '');
  if (reply.encoding === undefined) return bytes;
  if (reply.encoding === 'gzip') return gunzip(bytes);
  throw new TypeError(`cad_http answered in an encoding this page cannot read: ${reply.encoding}`);
}

/** The range a part says it is (`206`, `content-range: bytes <first>-<last>/<length>`), or null. */
export function partOf(reply: TunnelReply) {
  const match = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(reply.headers?.['content-range'] || '');
  const [first, last, length] = (match || []).slice(1).map(Number);
  return reply.status === 206 && match && first <= last && last < length ? { first, last, length } : null;
}

/** What a part that is not the next part of the same body fails the read with. */
export const ANOTHER_BODY = 'cad_http answered a part of another body';
/**
 * The code a read fails with where its body changed between its parts (another `etag`: the file written again as it
 * was read): a document's file that moved, which its reader opens again (`@cad/core`'s `DOCUMENT_MOVED`).
 */
export const BODY_MOVED = 'cad-document-moved';

/**
 * The whole of a body answered a part at a time (`first`, a `partOf`): the first part, then a range of
 * at most `TUNNEL_REPLY_MAX_BYTES` at a time as the reader reads on, each naming the body it continues
 * (`if-range: <etag>`), which the server reads again from where it is (a file, a preview the engine holds). A part
 * that is not the next part of the same body -- not a `206`, another range or length, or
 * another `etag`: the body changed meanwhile, which fails it as a file that moved (`code` `BODY_MOVED`) -- fails the
 * read (`ANOTHER_BODY`), as a broken connection would, and so does a first part with no `etag` to name; what the reader verifies of a body (a
 * tessellation's digest) it verifies of the whole.
 */
export function wholeOfParts(first: TunnelReply, ask: (range: string, etag: string) => Promise<TunnelReply>): Response {
  const { length } = partOf(first)!;
  let reply = first;
  let offset = 0;
  const body = new ReadableStream<Uint8Array>({
    async pull(controller) {
      if (offset) reply = await ask(`bytes=${offset}-${Math.min(length, offset + TUNNEL_REPLY_MAX_BYTES) - 1}`, first.headers.etag || '');
      const part = partOf(reply);
      // Another body (the file written again meanwhile): the read fails as one of a file that moved.
      if (offset && first.headers.etag && reply.headers.etag && reply.headers.etag !== first.headers.etag) {
        throw Object.assign(new TypeError(ANOTHER_BODY), { code: BODY_MOVED });
      }
      const bytes = part && part.first === offset && part.length === length && reply.headers.etag === first.headers.etag
        ? await replyBody(reply) : null;
      if (!bytes || !first.headers.etag || bytes.byteLength !== part!.last - offset + 1) throw new TypeError(ANOTHER_BODY);
      offset += bytes.byteLength;
      controller.enqueue(bytes);
      if (offset === length) controller.close();
    },
  });
  const headers: Record<string, string> = { ...first.headers, 'content-length': String(length) };
  delete headers['content-range'];
  return new Response(body, { status: 200, headers });
}
