/**
 * The earlier share service's links (`cad-share/3`, sealed, in the SHARES bucket), read and deleted as that service
 * answered them until each expires: `/<id>`, `/<id>.zip`, `GET`/`HEAD /v1/shares/<id>[/packs/<pack id>]` and `DELETE
 * /v1/shares/<id>` with the share's delete or write secret. Its uploads are over: a `PUT` is `410`, naming the new
 * commands. Nothing here writes a share, logs or keeps an id, a key or a secret.
 */

import type { Env } from "../env";
import { limited, refuse } from "../http";
import { hex, sha256Hex } from "../ids";
import { zipAnswer, type Zipped } from "../api/zip";

export const FORMAT = "cad-share/3";
/** A legacy share's id: 22 base64url characters (a new share's are too, and D1 is asked first). */
export const ID = /^[A-Za-z0-9_-]{22}$/;
const SECRET = /^[A-Za-z0-9_-]{43}$/;
const HEX_SHA256 = /^[0-9a-f]{64}$/;
const BEARER = /^Bearer ([^\s]+)$/;
const IV_BYTES = 12;
const UTF8 = new TextEncoder();
const STRICT_UTF8 = new TextDecoder("utf-8", { fatal: true, ignoreBOM: false });
const MANIFEST_AAD = `${FORMAT} manifest`;
const packAad = (pack: string) => `${FORMAT} pack ${pack}`;

/** The answer to an upload of the earlier service's: its writes are over. */
export function uploadsGone(): Response {
  return refuse("gone", "Sharing needs a cad.fun account now: update cad (cad update), then cad login and cad run "
    + "--share SCRIPT.py, or cad push FILE --share.");
}

/** `GET`/`HEAD /v1/shares/<id>`: the sealed manifest, while the share lives. */
export async function legacyManifest(request: Request, env: Env, id: string, now = Date.now()): Promise<Response> {
  if (!ID.test(id)) return badId();
  const slow = await limited(env.LIMIT_PUBLIC, request, "reads of shares");
  if (slow) return slow;
  const place = await placeOf(id);
  const object = request.method === "HEAD" ? await env.SHARES.head(place.manifest) : await env.SHARES.get(place.manifest);
  if (!object) return gone();
  if (expired(object, now)) {
    await (object as R2ObjectBody).body?.cancel();
    await deleteShare(env, place);
    return gone();
  }
  return new Response(request.method === "HEAD" ? null : (object as R2ObjectBody).body, {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Length": String(object.size),
      "Cache-Control": "no-store",
      "Cad-Share-Expires": object.customMetadata!.expires,
      "X-Content-Type-Options": "nosniff",
    },
  });
}

/** `GET`/`HEAD /v1/shares/<id>/packs/<pack id>`: a sealed pack, beside a live manifest. */
export async function legacyPack(request: Request, env: Env, id: string, pack: string, now = Date.now()): Promise<Response> {
  if (!ID.test(id)) return badId();
  if (!HEX_SHA256.test(pack)) return refuse("bad_pack_id", "A pack id is the lowercase hex SHA-256 of the pack's bytes.");
  const slow = await limited(env.LIMIT_PUBLIC, request, "reads of shares");
  if (slow) return slow;
  const place = await placeOf(id);
  const key = `${place.packs}${pack}`;
  // The pack is asked for beside the manifest it needs, not after it.
  const [manifest, object] = await Promise.all([
    env.SHARES.head(place.manifest),
    request.method === "HEAD" ? env.SHARES.head(key) : env.SHARES.get(key),
  ]);
  if (!manifest || expired(manifest, now)) {
    await (object as R2ObjectBody | null)?.body?.cancel();
    if (manifest) await deleteShare(env, place);
    return gone();
  }
  if (!object) return refuse("not_found", "This share holds no pack of this id.");
  return new Response(request.method === "HEAD" ? null : (object as R2ObjectBody).body, {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Length": String(object.size),
      // Named by its content: what a pack id names never changes.
      "Cache-Control": "private, max-age=604800, immutable",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

/** `DELETE /v1/shares/<id>`, `Authorization: Bearer <delete secret or write secret>`: every object of the share. */
export async function legacyDelete(request: Request, env: Env, id: string): Promise<Response> {
  if (!ID.test(id)) return badId();
  const match = BEARER.exec(request.headers.get("Authorization") ?? "");
  if (!match) {
    return refuse("unauthorized", "Send Authorization: Bearer <delete secret>.", {}, { "WWW-Authenticate": "Bearer" });
  }
  if (!SECRET.test(match[1])) return refuse("bad_secret", "A secret is 43 characters of base64url.");
  const slow = await limited(env.LIMIT_PUBLIC, request, "commits and deletes");
  if (slow) return slow;
  const place = await placeOf(id);
  const owner = await env.SHARES.head(place.owner);
  if (!owner) return gone();
  const hash = await sha256Hex(match[1]);
  const kept = owner.customMetadata ?? {};
  if (!sameHex(kept.delete, hash) && !sameHex(kept.write, hash)) {
    return refuse("forbidden", "This secret is neither the share's delete secret nor its write secret.");
  }
  await deleteShare(env, place);
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store" } });
}

/** `GET`/`HEAD /<id>.zip`: the share's files and its source, as the hosted documents' zip. */
export async function legacyZip(request: Request, env: Env, id: string, now = Date.now()): Promise<Response> {
  const slow = await limited(env.LIMIT_PUBLIC, request, "reads of shares");
  if (slow) return slow;
  const place = await placeOf(id);
  const object = await env.SHARES.get(place.manifest);
  if (!object) return gone();
  if (expired(object, now)) {
    await object.body.cancel();
    await deleteShare(env, place);
    return gone();
  }
  const key = await keyOf(id);
  const plain = await open(key, new Uint8Array(await object.arrayBuffer()), MANIFEST_AAD);
  let manifest: unknown = null;
  try {
    manifest = JSON.parse(STRICT_UTF8.decode(plain ?? new Uint8Array()));
  } catch {
    // Not a manifest the service kept: no share.
  }
  if (!isObject(manifest) || !isObject(manifest.files)) return gone();
  const zipped = { ...manifest, source: isObject(manifest.source) ? manifest.source : undefined } as Zipped;
  return zipAnswer(request, zipped, async (pack) => {
    const stored = await env.SHARES.get(`${place.packs}${pack}`);
    const opened = stored && await open(key, new Uint8Array(await stored.arrayBuffer()), packAad(pack));
    if (!opened) throw new Error("A pack the share's files name is not stored, or does not open.");
    return opened;
  });
}

/** `GET /<id>`: the viewer, whatever the fragment, which opens the share in the browser. */
export async function legacyPage(request: Request, env: Env): Promise<Response> {
  const index = await env.ASSETS.fetch(new Request(new URL("/index.html", request.url), { method: "GET" }));
  if (!index.ok) return refuse("not_found", "The viewer is not deployed with this service.");
  const html = await index.text();
  const headers = new Headers(index.headers);
  headers.delete("Content-Length");
  headers.delete("ETag");
  headers.set("Content-Type", "text/html; charset=utf-8");
  headers.set("Cache-Control", "no-cache");
  for (const [name, value] of Object.entries(await pageHeaders(html))) headers.set(name, value);
  return new Response(html, { status: index.status, headers });
}

// ---- the page's policy -----------------------------------------------------------------------------

// The page's content security policy: the viewer fetches from its own origin only. Each inline script of the HTML
// served is allowed by its hash, never by 'unsafe-inline'.
const CSP: Record<string, string[]> = {
  "default-src": ["'self'"],
  // 'wasm-unsafe-eval': the viewer's mesh decoders compile WebAssembly.
  "script-src": ["'self'", "'wasm-unsafe-eval'"],
  "style-src": ["'self'", "'unsafe-inline'"],
  "img-src": ["'self'", "data:", "blob:"],
  "font-src": ["'self'", "data:"],
  "connect-src": ["'self'", "data:", "blob:"],
  "worker-src": ["'self'", "blob:"],
  "frame-ancestors": ["'none'"],
  "base-uri": ["'none'"],
  "form-action": ["'none'"],
};

/** The security headers of an HTML answer, its inline scripts allowed by their hashes. */
export async function pageHeaders(html: string): Promise<Record<string, string>> {
  const policy = structuredClone(CSP);
  for (const [, attributes, text] of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
    if (/\bsrc\s*=/i.test(attributes) || text.length === 0) continue;
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", UTF8.encode(text)));
    policy["script-src"].push(`'sha256-${btoa(String.fromCharCode(...digest))}'`);
  }
  return {
    "Content-Security-Policy": Object.entries(policy).map(([name, values]) => `${name} ${values.join(" ")}`).join("; "),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
  };
}

// ---- where a share is, and its key -----------------------------------------------------------------

interface Place {
  prefix: string;
  owner: string;
  manifest: string;
  packs: string;
}

/** 32 bytes the id derives for `info` ("key" or "name"): HKDF-SHA256, the id's text as the input keying material
 * and the format's as the salt. */
async function derive(id: string, info: string): Promise<Uint8Array> {
  const material = await crypto.subtle.importKey("raw", UTF8.encode(id), "HKDF", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits(
    { name: "HKDF", hash: "SHA-256", salt: UTF8.encode(FORMAT), info: UTF8.encode(info) }, material, 256);
  return new Uint8Array(bits);
}

/** Where a share lives in the bucket: under its name, which its id derives. */
async function placeOf(id: string): Promise<Place> {
  const prefix = `s/${hex(await derive(id, "name"))}/`;
  return { prefix, owner: `${prefix}owner`, manifest: `${prefix}manifest`, packs: `${prefix}p/` };
}

/** The share's key, imported non-extractable: it goes out of scope with the request and is never stored. */
async function keyOf(id: string): Promise<CryptoKey> {
  return crypto.subtle.importKey("raw", await derive(id, "key"), { name: "AES-GCM" }, false, ["decrypt"]);
}

/** What the service sealed (`IV || AES-256-GCM(key, IV, plaintext, aad)`), or null where it does not open. */
async function open(key: CryptoKey, stored: Uint8Array, aad: string): Promise<Uint8Array | null> {
  try {
    const params = { name: "AES-GCM", iv: stored.subarray(0, IV_BYTES), additionalData: UTF8.encode(aad) };
    return new Uint8Array(await crypto.subtle.decrypt(params, key, stored.subarray(IV_BYTES)));
  } catch {
    return null;
  }
}

/** A share manifest past its expiry, or with none kept, is no share. */
function expired(object: R2Object, now: number): boolean {
  const expires = Date.parse(object.customMetadata?.expires ?? "");
  return !(expires > now);
}

/** Every object of a share, deleted: its manifest first, so it is unreadable from the first call on, and its owner
 * last, so it is the owner's to delete until the end. */
async function deleteShare(env: Env, place: Place): Promise<void> {
  const rank = (key: string) => (key === place.manifest ? 0 : key === place.owner ? 2 : 1);
  const keys: string[] = [];
  for (let cursor: string | undefined; ;) {
    const page = await env.SHARES.list(cursor === undefined ? { prefix: place.prefix } : { prefix: place.prefix, cursor });
    keys.push(...page.objects.map((object) => object.key));
    if (!page.truncated || !page.cursor) break;
    cursor = page.cursor;
  }
  keys.sort((a, b) => rank(a) - rank(b));
  for (let at = 0; at < keys.length; at += 1000) await env.SHARES.delete(keys.slice(at, at + 1000));
}

/** Whether a kept hash is the one given, in time that does not depend on where they differ. */
function sameHex(kept: unknown, given: string): boolean {
  if (typeof kept !== "string" || kept.length !== given.length) return false;
  let difference = 0;
  for (let index = 0; index < kept.length; index += 1) difference |= kept.charCodeAt(index) ^ given.charCodeAt(index);
  return difference === 0;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function gone(): Response {
  return refuse("not_found", "No share has this id: it expired, was deleted, or never existed.");
}

function badId(): Response {
  return refuse("bad_id", "A share id is 22 characters of base64url.");
}
