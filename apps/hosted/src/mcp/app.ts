/** The CAD app's page on the MCP server: the resource an app that shows MCP Apps mounts for `cad_open`, and
 * `cad_http`, the page's one way to the service.
 *
 * The page is the CAD app's own (`apps/mcp`): the shell the computer's `cad mcp` serves (`shell.html`), which greets
 * the host, takes `cad_open`'s launch and loads the app through `cad_http` (`GET /app`), and the app it loads here, the
 * hosted one (`dist/hosted/app.js`: the shared viewer over one document or share, read as the web viewer's page reads
 * it). The deploy's build copies both into the assets (`build.mjs`: `mcp/shell.html`, `mcp/app.js`). The resource's
 * URI is the computer's form, `ui://cad/<build>/app.html`, its build the shell's hash, so an app that keeps a resource
 * by its URI never keeps another page under it, and a release that leaves the shell as it was leaves its URI as it
 * was; any build's URI reads as the current shell, as does the earlier form with a release in it.
 *
 * The frame reaches no origin of its own: the resource declares the computer's policy (`data:` and `blob:` alone),
 * and every byte the page reads comes through `cad_http` as a tool call, on the token the app holds. So no cookie,
 * no CORS and no credential is in the frame, and each request is the token's account's, held to its scopes: a
 * document's reads are the owner's alone, as the routes say, and a share's anyone's. `cad_http` answers reads alone
 * (`GET`, `HEAD`) of `/app`, the view core's files (`/libcad/...`, the viewer's own assets), a document's manifest,
 * packs and pieces and a share's, each by the route the web viewer's page reads it by, its query with it; anything
 * else is `404`, any other method `405`. A reply is `{status, headers, body (base64), encoding?}`, as the computer's: a
 * body past 4 MiB is answered a range at a time (`206`, `Content-Range`, an `ETag`), as the page asks for it, and one
 * worth it travels gzipped (a pieces' answer in the gzip its route made). A `HEAD` answers the headers its `GET`
 * carries, the body's whole length among them, and no body.
 */

import packageJson from "../../package.json";
import { documentManifest, documentPack } from "../api/documents";
import { documentPieces, sharePieces } from "../api/pieces";
import { readShare, readSharePack } from "../api/shares";
import { sha256Hex } from "../ids";
import type { Env } from "../env";
import type { Context, Handler } from "../worker";
import type { McpCall, Structured, ToolResult } from "./calls";

/** The type of an MCP App's page, which the MCP Apps extension lists. */
export const MIME = "text/html;profile=mcp-app";
/** The launch/view protocol of the hosted page (`apps/mcp`'s `hosted/launch.ts`). */
export const PROTOCOL = 1;
/** Where the build puts the shell and the hosted app in the assets. */
export const SHELL_ASSET = "/mcp/shell.html";
export const APP_ASSET = "/mcp/app.js";
/** What the page needs of its frame, as the computer's `cad mcp` declares it (`cad/_mcp/ui.py`): blob workers and
 * modules and data URIs, no network origin, and the clipboard. */
export const RESOURCE_META = {
  ui: {
    prefersBorder: false,
    csp: { connectDomains: ["data:", "blob:"], resourceDomains: ["data:", "blob:"] },
    permissions: { clipboardWrite: {} },
  },
};
/** The most body one `cad_http` reply carries, as the computer's (`TUNNEL_REPLY_MAX_BYTES`): a message under 5.6 MB. */
export const REPLY_BYTES = 4 * 1024 * 1024;
const GZIP_MIN_BYTES = 4 * 1024;
const GZIP_SAVING = 0.9;
const PREFIX = "ui://cad/";
const SUFFIX = "/app.html";

// ---- the resource ------------------------------------------------------------------------------------------------

interface Page { build: string; html: string }
const pages = new WeakMap<Fetcher, Promise<Page>>();

/** The shell, read from the assets once an isolate: its bytes, and its build (the first 16 hex of its SHA-256). */
function page(env: Env): Promise<Page> {
  let found = pages.get(env.ASSETS);
  if (!found) {
    found = (async () => {
      const answer = await env.ASSETS.fetch(new Request(new URL(SHELL_ASSET, env.ORIGIN)));
      if (!answer.ok) {
        return { build: "missing", html: "<!doctype html><meta charset=utf-8><title>CAD</title><body style=\"font:14px "
          + "system-ui;margin:24px;color:#888\"><p><b>CAD's app is not deployed with this service.</b></p>" };
      }
      const html = await answer.text();
      return { build: (await sha256Hex(html)).slice(0, 16), html };
    })();
    found.catch(() => pages.delete(env.ASSETS));
    pages.set(env.ASSETS, found);
  }
  return found;
}

/** The resource's URI: `ui://cad/<build>/app.html`. */
export async function pageUri(env: Env): Promise<string> {
  return `${PREFIX}${(await page(env)).build}${SUFFIX}`;
}

/** Whether `uri` names the page, of any build (or of the earlier `ui://cad/<release>/<build>/app.html`): a resource an
 * app kept reads as the current one. */
export function ownsUri(uri: unknown): boolean {
  return typeof uri === "string" && uri.startsWith(PREFIX) && uri.endsWith(SUFFIX);
}

/** `resources/list`'s one resource. */
export async function listedPage(env: Env): Promise<Structured> {
  return { uri: await pageUri(env), name: "CAD", title: "CAD", mimeType: MIME, _meta: RESOURCE_META };
}

/** `resources/read`'s contents of the page. */
export async function readPage(env: Env, uri: string): Promise<Structured> {
  return { contents: [{ uri, mimeType: MIME, text: (await page(env)).html, _meta: RESOURCE_META }] };
}

/** What a tool that mounts the page lists in its `_meta`, as the computer's `cad_open` does. */
export function mounting(uri: string): Structured {
  return { ui: { resourceUri: uri }, "openai/ui": { preferredModelDisplayMode: "fullscreen" } };
}

/** The launch `cad_open` hands the page: the document's page by its link, which the page reads its address from, and
 * what that page is of (`kind`: `document`, the account's own, or `share`), which the address does not say. */
export function launchOf(link: string, kind: "document" | "share"): Structured {
  return { protocol: PROTOCOL, page: "viewer", surface: "agent", model: link, kind, browser: link,
           version: packageJson.version };
}

// ---- cad_http ----------------------------------------------------------------------------------------------------

export interface Reply { status: number; headers: Record<string, string>; body: string; encoding?: "gzip" }

const READS = new Set(["GET", "HEAD"]);
/** The routes the page reads, by the paths it reads them at. */
const READ_ROUTES: [RegExp, string[], Handler][] = [
  [/^\/v1\/documents\/([^/]+)\/manifest$/, ["id"], documentManifest],
  [/^\/v1\/documents\/([^/]+)\/packs\/([^/]+)$/, ["id", "pack"], documentPack],
  [/^\/v1\/shares\/([^/]+)$/, ["id"], readShare],
  [/^\/v1\/shares\/([^/]+)\/packs\/([^/]+)$/, ["id", "pack"], readSharePack],
  [/^\/v1\/documents\/([^/]+)\/pieces$/, ["id"], documentPieces],
  [/^\/v1\/shares\/([^/]+)\/pieces$/, ["id"], sharePieces],
];
/** What a reply keeps of a route's headers: what the page reads of them. */
const KEPT = new Set(["content-type", "etag", "cad-revision", "cache-control", "last-modified"]);

/** `cad_http`: one request of the page's, answered as the route answers it. */
export async function http(call: McpCall, args: Structured): Promise<ToolResult> {
  const method = String(args.method ?? "GET").toUpperCase();
  const asked: Record<string, string> = {};
  if (args.headers && typeof args.headers === "object") {
    for (const [name, value] of Object.entries(args.headers as Record<string, unknown>)) {
      if (typeof value === "string") asked[name.toLowerCase()] = value;
    }
  }
  let path: string;
  let search: string;
  try {
    ({ pathname: path, search } = new URL(String(args.url ?? ""), "http://cad.invalid"));
  } catch {
    return replied(String(args.url), await reply(new Response("The url is not a URL.", { status: 400 }), method, null));
  }
  if (!READS.has(method)) {
    return replied(path, await reply(new Response(null, { status: 405, headers: { Allow: "GET, HEAD" } }), method, null));
  }
  return replied(path, await reply(await routed(call, method, path, search, asked), method,
                                   method === "GET" ? asked.range ?? null : null));
}

function replied(path: string, answer: Reply): ToolResult {
  return { content: [{ type: "text", text: `${answer.status} ${path}` }], structuredContent: { ...answer } };
}

/** The answer of what the page asked at `path`, its query `search` (a pieces' read's names). */
async function routed(call: McpCall, method: string, path: string, search: string, asked: Record<string, string>):
  Promise<Response> {
  const { env } = call;
  if (path === "/app") return asset(env, APP_ASSET, "text/javascript; charset=utf-8");
  if (path.startsWith("/libcad/") && /^\/libcad\/[A-Za-z0-9._-]+$/.test(path)) return asset(env, path);
  for (const [pattern, names, handler] of READ_ROUTES) {
    const match = pattern.exec(path);
    if (!match) continue;
    let params: Record<string, string>;
    try {
      params = Object.fromEntries(names.map((name, index) => [name, decodeURIComponent(match[index + 1])]));
    } catch {
      break;
    }
    const url = new URL(`${env.ORIGIN}${path}${search}`);
    // The caller is the token's account: a share's reads count in LIMIT_ACCOUNT by it (`readLimited`), not by an
    // address, since every call the MCP server takes comes from its app's own servers, whichever person they serve.
    // A body already gzip (a pieces' answer, made to fit one reply: `oneReply`) is handed on as it is (`reply`).
    const headers: Record<string, string> = { "Accept-Encoding": "gzip" };
    if (asked["if-none-match"]) headers["If-None-Match"] = asked["if-none-match"];
    const request = new Request(url, { method, headers });
    const context: Context = { request, env, ctx: call.ctx, url, params, caller: call.caller, who: async () => call.caller,
                               oneReply: REPLY_BYTES };
    return handler(context);
  }
  return Response.json({ error: "not_found", hint: `The CAD app reads no ${path} here.` }, { status: 404 });
}

/** A file of the assets, the view core's or the hosted app's. */
async function asset(env: Env, path: string, type?: string): Promise<Response> {
  const answer = await env.ASSETS.fetch(new Request(new URL(path, env.ORIGIN)));
  if (!answer.ok) return Response.json({ error: "not_found", hint: `${path} is not deployed with this service.` }, { status: 404 });
  if (!type) return answer;
  const headers = new Headers(answer.headers);
  headers.set("Content-Type", type);
  return new Response(answer.body, { status: answer.status, headers });
}

/** A route's answer as a reply: a long body's range where one was asked, gzipped where that is worth it. */
async function reply(answer: Response, method: string, range: string | null): Promise<Reply> {
  const headers: Record<string, string> = {};
  answer.headers.forEach((value, name) => { if (KEPT.has(name) || name === "allow") headers[name] = value; });
  let status = answer.status;
  if (method === "HEAD") {
    // The headers the route's GET would carry, its length among them (the whole body's, as the route sends it: what
    // the page sizes a download and plans its ranges by), and no body.
    let length = answer.headers.get("content-length");
    if (length === null && answer.body && status !== 304) length = String((await answer.arrayBuffer()).byteLength);
    else await answer.body?.cancel();
    if (length !== null && status !== 304) headers["content-length"] = length;
    return { status, headers, body: "" };
  }
  if (answer.headers.get("content-encoding") === "gzip") {
    // Gzip as the route sent it (a pieces' answer, which the route makes one reply long at most: `oneReply`), handed on
    // as it is, with no compressing again, and never inflated here. Read no further than one reply.
    const body = status === 304 ? new Uint8Array() : await upTo(answer, REPLY_BYTES);
    const size = body && body.byteLength >= 18 ? new DataView(body.buffer, body.byteOffset + body.byteLength - 4).getUint32(0, true) : -1;
    if (body && size >= 0 && size <= REPLY_BYTES) return { status, headers, body: base64(body), encoding: "gzip" };
    return { status: 502, headers: { "content-type": "application/json" },
             body: btoa(JSON.stringify({ error: "too_large", hint: "The answer is longer than one cad_http reply carries." })) };
  }
  let body: Uint8Array = status === 304 ? new Uint8Array() : new Uint8Array(await answer.arrayBuffer());
  const span = range && status === 200 && body.byteLength > REPLY_BYTES ? spanOf(range, body.byteLength) : null;
  if (span) {
    const length = body.byteLength;
    headers.etag ??= `"${await sha256Hex(body)}"`;
    if (span === "unsatisfiable") {
      return { status: 416, headers: { "content-range": `bytes */${length}`, etag: headers.etag }, body: "" };
    }
    const [first] = span;
    const last = Math.min(span[1], first + REPLY_BYTES - 1);
    body = body.subarray(first, last + 1);
    status = 206;
    headers["content-range"] = `bytes ${first}-${last}/${length}`;
  }
  let encoding: Reply["encoding"];
  if (body.byteLength > GZIP_MIN_BYTES && !(body[0] === 0x1f && body[1] === 0x8b)) {
    const json = (headers["content-type"] ?? "").split(";")[0].trim().toLowerCase() === "application/json";
    const packed = await gzip(body);
    if (json || packed.byteLength <= body.byteLength * GZIP_SAVING) {
      body = packed;
      encoding = "gzip";
    }
  }
  if (body.byteLength > REPLY_BYTES) {
    return { status: 502, headers: { "content-type": "application/json" },
             body: btoa(JSON.stringify({ error: "too_large", hint: "The answer is longer than one cad_http reply carries." })) };
  }
  return { status, headers, body: base64(body), ...(encoding ? { encoding } : {}) };
}

/** The bytes of a `length`-byte body one range asks for (RFC 9110, 14.1.2), its last byte clamped to the body:
 * `bytes=<first>-<last>`, `bytes=<first>-` (to the end) or `bytes=-<n>` (the last n). `"unsatisfiable"` where it
 * asks for none of the body (a first byte past its end, or `-0`); null where it is no single byte range, which is
 * answered as no range. */
function spanOf(range: string, length: number): [number, number] | "unsatisfiable" | null {
  const asked = /^bytes=(\d*)-(\d*)$/i.exec(range.trim());
  if (!asked || (!asked[1] && !asked[2])) return null;
  if (!asked[1]) {
    const suffix = Number(asked[2]);
    return suffix === 0 || length === 0 ? "unsatisfiable" : [Math.max(0, length - suffix), length - 1];
  }
  const first = Number(asked[1]);
  const last = asked[2] ? Number(asked[2]) : Infinity;
  if (last < first) return null;
  return first >= length ? "unsatisfiable" : [first, Math.min(last, length - 1)];
}

/** `answer`'s body where it is `most` bytes at most, read as it comes; null (the rest let go) where it is longer. */
async function upTo(answer: Response, most: number): Promise<Uint8Array | null> {
  const chunks: Uint8Array[] = [];
  let length = 0;
  const reader = answer.body?.getReader();
  if (!reader) return new Uint8Array();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    length += value.byteLength;
    if (length > most) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const body = new Uint8Array(length);
  let at = 0;
  for (const chunk of chunks) {
    body.set(chunk, at);
    at += chunk.byteLength;
  }
  return body;
}

async function gzip(bytes: Uint8Array): Promise<Uint8Array> {
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("gzip"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

function base64(bytes: Uint8Array): string {
  let text = "";
  for (let at = 0; at < bytes.byteLength; at += 0x8000) text += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  return btoa(text);
}
