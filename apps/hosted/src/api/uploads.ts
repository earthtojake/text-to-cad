/** The upload link: one file's raw bytes, sent once within 15 minutes to a URL that is its own capability, packed and
 * committed by the Worker (`/v1/uploads`). For a host that hands over a file but cannot pack it; the MCP server's
 * `cad_upload` commits bytes in hand the same way (`uploaded`), and answers this link for any others. */

import { suspensionOf } from "../abuse";
import { json, lengthOf, readAtMost, refuse } from "../http";
import { hex, newSecret, sha256Hex } from "../ids";
import { HostedStorage, limitsOf, type Manifest, type ManifestFile } from "../storage";
import type { Context } from "../worker";
import { accountOf, committed, storageOf } from "./common";
import { DOCUMENT_KINDS, FORMAT } from "./manifest";
import { type Kind, named } from "./names";

/** How long an upload link lasts. */
export const UPLOAD_SECONDS = 15 * 60;
/** Where the Worker closes a pack of an uploaded file, as the command does. */
export const PACK_BYTES = 4 * 1024 * 1024;
const TOKEN = /^[A-Za-z0-9_-]{43}$/;

/** What KV keeps of an upload link, under the SHA-256 of its token. */
interface Pending {
  account: string;
  name: string;
  expires: string;
}

const keyOf = async (token: string) => `upload:${await sha256Hex(token)}`;

/** `POST /v1/uploads {"name"}`: a link to PUT the file's bytes to, once, within 15 minutes. */
export async function newUpload(context: Context): Promise<Response> {
  const body = await readAtMost(context.request, 4096, 4096);
  let name: unknown;
  try {
    name = (JSON.parse(new TextDecoder().decode(body ?? new Uint8Array())) as { name?: unknown })?.name;
  } catch {
    name = undefined;
  }
  if (typeof name !== "string") return refuse("bad_request", 'The body is {"name": "<the file\'s name>"}.');
  const given = named(name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  const token = newSecret();
  const expires = new Date(Date.now() + UPLOAD_SECONDS * 1000).toISOString();
  const pending: Pending = { account: accountOf(context), name: given.name, expires };
  await context.env.OAUTH_KV.put(await keyOf(token), JSON.stringify(pending), { expirationTtl: UPLOAD_SECONDS });
  return json(200, {
    url: `${context.url.origin}/v1/uploads/${token}`,
    expires,
    max_bytes: limitsOf(context.env).commitBytes,
  });
}

/** `PUT /v1/uploads/<token>` (public: the token is the capability): the file's raw bytes, packed and committed as a
 * one-file manifest; the link is used up whatever comes of it. */
export async function putUpload(context: Context): Promise<Response> {
  const { request, env } = context;
  const most = limitsOf(env).commitBytes;
  const length = lengthOf(request);
  if (length === null) return refuse("length_required", "Send Content-Length.");
  if (length > most) return refuse("too_large", `An uploaded file is at most ${most} bytes.`);
  const token = context.params.token;
  const key = TOKEN.test(token) ? await keyOf(token) : null;
  const pending = key ? await env.OAUTH_KV.get<Pending>(key, "json") : null;
  if (!key || !pending || Date.parse(pending.expires) <= Date.now()) {
    return refuse("gone", "This upload link was used or has expired: ask for another (POST /v1/uploads, or cad_upload).");
  }
  await env.OAUTH_KV.delete(key);
  if (!(await env.DB.prepare("SELECT 1 AS held FROM accounts WHERE id = ?1").bind(pending.account).first())) {
    return refuse("gone", "The account this upload link was made for has been deleted.");
  }
  const suspended = await suspensionOf(env, pending.account);
  if (suspended !== null) return refuse("suspended", suspended);
  return uploaded(storageOf(context), pending.account, pending.name, request.body ?? new Blob([]).stream(), length, most);
}

/** A file's `length` bytes put in `account` at `name`, as an upload puts them (the link's, or `cad_upload`'s with the
 * bytes in hand): packed, then committed as a one-file manifest, the name's next revision. `201 Entry`, or the
 * commit's refusal. */
export async function uploaded(storage: HostedStorage, account: string, name: string, body: ReadableStream<Uint8Array>,
                               length: number, most: number): Promise<Response> {
  const given = named(name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  const packed = await packFile(storage, account, body, most);
  if ("problem" in packed) return refuse(packed.problem, packed.hint);
  if (packed.entry.bytes !== length) return refuse("bad_request", "The body's length is not its Content-Length.");
  const result = await storage.commit(account, given.name, oneFile(given.name, given.kind, packed.entry), null);
  // An upload makes the file, or its next revision: either is the file uploaded.
  return result.ok ? json(201, result.entry, { ETag: `"${result.entry.revision}"` }) : committed(result);
}

/** A one-file manifest: the file at its own base name, the document. */
export function oneFile(name: string, kind: Kind, entry: ManifestFile): Manifest {
  const base = name.split("/").at(-1)!;
  const shown = kind === "xbf" ? base.slice(0, -".xbf".length) : base;
  return {
    format: FORMAT,
    name: [...shown].slice(0, 200).join(""),
    document: { kind: DOCUMENT_KINDS[kind], name: base, file: base },
    files: { [base]: entry },
  };
}

/** A file's bytes as one gzip member, cut into packs of PACK_BYTES as it is compressed, each kept by the account as
 * it closes: the file's manifest entry. At most `most` bytes are read. */
export async function packFile(storage: HostedStorage, account: string, body: ReadableStream<Uint8Array>, most: number):
  Promise<{ entry: ManifestFile } | { problem: "too_large" | "bad_request"; hint: string }> {
  const digest = new crypto.DigestStream("SHA-256");
  const hashing = digest.getWriter();
  const gzip = new CompressionStream("gzip");
  const compressing = gzip.writable.getWriter();
  let bytes = 0;
  let tooLarge = false;
  const fed = (async () => {
    const reader = body.getReader();
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > most) {
          tooLarge = true;
          await reader.cancel();
          throw new Error("too large");
        }
        await hashing.write(value);
        await compressing.write(value);
      }
      await hashing.close();
      await compressing.close();
    } catch (error) {
      await compressing.abort(error).catch(() => {});
      await hashing.abort(error).catch(() => {});
      throw error;
    }
  })();
  const at: [string, number, number][] = [];
  const packed = (async () => {
    let pack = new Uint8Array(PACK_BYTES);
    let used = 0;
    const close = async () => {
      const data = pack.slice(0, used).buffer;
      const id = await sha256Hex(data);
      await storage.putPack(account, id, data, used);
      at.push([id, 0, used]);
      pack = new Uint8Array(PACK_BYTES);
      used = 0;
    };
    const reader = gzip.readable.getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      for (let from = 0; from < value.byteLength;) {
        const taken = Math.min(value.byteLength - from, PACK_BYTES - used);
        pack.set(value.subarray(from, from + taken), used);
        used += taken;
        from += taken;
        if (used === PACK_BYTES) await close();
      }
    }
    if (used > 0) await close();
  })();
  const settled = await Promise.allSettled([fed, packed]);
  if (tooLarge) return { problem: "too_large", hint: `An uploaded file is at most ${most} bytes.` };
  for (const outcome of settled) if (outcome.status === "rejected") throw outcome.reason;
  return { entry: { sha256: hex(new Uint8Array(await digest.digest)), bytes, at } };
}
