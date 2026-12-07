/** An account's own documents, as its pages read them: the list of them, the last changed first, which its home
 * shows (`/v1/documents`); and by id (`/v1/documents/<id>`), the current revision's manifest, its packs, and its files
 * and source as a zip. Only the owner reads them, signed in by a bearer token or the browser's session; to anyone else
 * a document is not there. */

import { json, refuse } from "../http";
import { base64url, ID } from "../ids";
import type { FileRow, HostedStorage } from "../storage";
import type { Context } from "../worker";
import { accountOf, storageOf } from "./common";
import { PAGE } from "./files";
import { headerText, zipAnswer } from "./zip";

const HEX_SHA256 = /^[0-9a-f]{64}$/;
const STAMP = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$/;

/** `GET /v1/documents?cursor=&limit=`: the account's documents (its files but its modules), each its `Entry`, the
 * last changed first, a page at a time (200 at most), as `GET /v1/files` pages its files by name. */
export async function listDocuments(context: Context): Promise<Response> {
  const query = context.url.searchParams;
  const limitText = query.get("limit");
  const limit = limitText === null || limitText === "" ? PAGE : Number(limitText);
  if (!Number.isInteger(limit) || limit < 1 || limit > PAGE) return refuse("bad_request", `limit is 1 to ${PAGE}.`);
  const cursor = query.get("cursor");
  const after = cursor ? afterOf(cursor) : null;
  if (cursor && !after) return refuse("bad_request", "cursor is a list's own next.");
  const storage = storageOf(context);
  const { rows, more } = await storage.documents(accountOf(context), { after, limit });
  const last = rows.at(-1);
  return json(200, {
    documents: rows.map((row) => storage.entry(row)),
    next: more && last ? base64url(new TextEncoder().encode(JSON.stringify([last.updated, last.id]))) : null,
  });
}

/** Where a list's `next` goes on from: the last row's `updated` and `id`; null for a cursor that is none. */
function afterOf(cursor: string): { updated: string; id: string } | null {
  try {
    const text = atob(cursor.replace(/-/g, "+").replace(/_/g, "/"));
    const value: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(Uint8Array.from(text, (c) => c.charCodeAt(0))));
    if (!Array.isArray(value) || value.length !== 2) return null;
    const [updated, id] = value;
    return typeof updated === "string" && STAMP.test(updated) && typeof id === "string" && ID.test(id) ? { updated, id } : null;
  } catch {
    return null;
  }
}

/** The caller's document of the path's id, or the refusal that says there is none. */
async function documentOf(context: Context):
  Promise<{ refusal: Response } | { storage: HostedStorage; account: string; row: FileRow }> {
  const storage = storageOf(context);
  const account = accountOf(context);
  const row = await storage.fileById(account, context.params.id);
  if (!row || row.kind === "py") return { refusal: refuse("not_found", "You have no document of this id.") };
  return { storage, account, row };
}

/** `GET /v1/documents/<id>/manifest`: the current revision's manifest, `ETag: "<revision>"`, and the file's name in
 * the account, percent-encoded UTF-8 (`Cad-File-Name`), by which `cad clone` of the document's page link commits a
 * push to it again; `304` to an `If-None-Match` of it, which a page asks every few seconds to follow rebuilds. */
export async function documentManifest(context: Context): Promise<Response> {
  const found = await documentOf(context);
  if ("refusal" in found) return found.refusal;
  const { storage, account, row } = found;
  const tag = `"${row.revision}"`;
  const headers = { ETag: tag, "Cad-Revision": String(row.revision) };
  const asked = context.request.headers.get("If-None-Match");
  if (asked !== null && asked.split(",").some((each) => each.trim() === tag)) {
    return new Response(null, { status: 304, headers });
  }
  const read = await storage.readManifest(account, row.id, row.revision);
  if (!read) return refuse("not_found", "You have no document of this id.");
  return json(200, read.manifest, { ...headers, "Cad-File-Name": headerText(row.name) });
}

/** `GET /v1/documents/<id>/packs/<pack id>`: a pack the account holds, never changing under its name. */
export async function documentPack(context: Context): Promise<Response> {
  const found = await documentOf(context);
  if ("refusal" in found) return found.refusal;
  if (!HEX_SHA256.test(context.params.pack)) {
    return refuse("bad_request", "A pack id is the lowercase hex SHA-256 of the pack's bytes.");
  }
  const object = await found.storage.readPack(found.account, context.params.pack);
  if (!object) return refuse("not_found", "This account holds no pack of this id.");
  return packAnswer(context.request, object, "private, max-age=31536000, immutable");
}

/** `GET /v1/documents/<id>/zip`: the current revision's files and source, as the share service's zip. */
export async function documentZip(context: Context): Promise<Response> {
  const found = await documentOf(context);
  if ("refusal" in found) return found.refusal;
  const read = await found.storage.readManifest(found.account, found.row.id, found.row.revision);
  if (!read) return refuse("not_found", "You have no document of this id.");
  return zipAnswer(context.request, read.manifest, found.storage.packReader(found.account));
}

/** A pack as kept, sent as it is. */
export function packAnswer(request: Request, object: R2ObjectBody, cache: string): Response {
  return new Response(request.method === "HEAD" ? null : object.body, {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Length": String(object.size),
      "Cache-Control": cache,
      "X-Content-Type-Options": "nosniff",
    },
  });
}
