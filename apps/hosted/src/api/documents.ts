/** An account's own documents, by id, as its page reads them (`/v1/documents/<id>`): the current revision's
 * manifest, its packs, and its files and source as a zip. Only the owner reads them, signed in by a bearer token or
 * the browser's session; to anyone else a document is not there. */

import { json, refuse } from "../http";
import type { FileRow, HostedStorage } from "../storage";
import type { Context } from "../worker";
import { accountOf, storageOf } from "./common";
import { zipAnswer } from "./zip";

const HEX_SHA256 = /^[0-9a-f]{64}$/;

/** The caller's document of the path's id, or the refusal that says there is none. */
async function documentOf(context: Context):
  Promise<{ refusal: Response } | { storage: HostedStorage; account: string; row: FileRow }> {
  const storage = storageOf(context);
  const account = accountOf(context);
  const row = await storage.fileById(account, context.params.id);
  if (!row || row.kind === "py") return { refusal: refuse("not_found", "You have no document of this id.") };
  return { storage, account, row };
}

/** `GET /v1/documents/<id>/manifest`: the current revision's manifest, `ETag: "<revision>"`; `304` to an
 * `If-None-Match` of it, which a page asks every few seconds to follow rebuilds. */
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
  return json(200, read.manifest, headers);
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
