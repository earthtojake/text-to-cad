/** An account's files, by name: list, read, commit a revision, delete (`/v1/files`). */

import { json, lengthOf, readAtMost, refuse } from "../http";
import { base64url } from "../ids";
import type { Entry, Expect, HostedStorage, Manifest } from "../storage";
import type { Context } from "../worker";
import { accountOf, committed, storageOf } from "./common";
import { MAX_MANIFEST_BYTES, parseJson } from "./manifest";
import { KINDS, named } from "./names";
import { contentOf } from "./zip";

/** The most files a page of the list holds. */
export const PAGE = 200;

/** `GET /v1/files?prefix=&kind=&cursor=&limit=`: the account's files by name, a page at a time. */
export async function listFiles(context: Context): Promise<Response> {
  const query = context.url.searchParams;
  const kind = query.get("kind") || null;
  if (kind !== null && !Object.hasOwn(KINDS, kind)) {
    return refuse("bad_request", `kind is one of ${Object.keys(KINDS).join(", ")}.`);
  }
  const limitText = query.get("limit");
  const limit = limitText === null || limitText === "" ? PAGE : Number(limitText);
  if (!Number.isInteger(limit) || limit < 1 || limit > PAGE) return refuse("bad_request", `limit is 1 to ${PAGE}.`);
  const page = await filesPage(storageOf(context), accountOf(context),
                               { prefix: query.get("prefix") ?? "", kind, cursor: query.get("cursor"), limit });
  return page ? json(200, page) : refuse("bad_request", "cursor is a list's own next.");
}

/** A page of the account's files as `GET /v1/files` answers it, from `cursor` (a page's own `next`) where given; null
 * for a cursor that is none. */
export async function filesPage(
  storage: HostedStorage, account: string,
  { prefix = "", kind = null, cursor = null, limit = PAGE }:
    { prefix?: string; kind?: string | null; cursor?: string | null; limit?: number },
): Promise<{ files: Entry[]; next: string | null } | null> {
  const after = cursor ? decodeCursor(cursor) : null;
  if (cursor && after === null) return null;
  const { rows, more } = await storage.files(account, { prefix, kind, after, limit });
  return {
    files: rows.map((row) => storage.entry(row)),
    next: more ? base64url(new TextEncoder().encode(rows.at(-1)!.name)) : null,
  };
}

function decodeCursor(cursor: string): string | null {
  try {
    const text = atob(cursor.replace(/-/g, "+").replace(/_/g, "/"));
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(Uint8Array.from(text, (c) => c.charCodeAt(0)));
  } catch {
    return null;
  }
}

/** `GET /v1/files/<name>`: the file's entry. */
export async function getFile(context: Context): Promise<Response> {
  const given = named(context.params.name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  const storage = storageOf(context);
  const row = await storage.file(accountOf(context), given.name);
  if (!row) return noFile(given.name);
  return json(200, storage.entry(row), { ETag: `"${row.revision}"` });
}

/** `GET /v1/files/<name>/content`: the file's own bytes (the document's own file of its current revision). */
export async function fileContent(context: Context): Promise<Response> {
  const given = named(context.params.name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  const storage = storageOf(context);
  const account = accountOf(context);
  const row = await storage.file(account, given.name);
  const read = row && await storage.readManifest(account, row.id, row.revision);
  if (!row || !read) return noFile(given.name);
  const entry = read.manifest.files[read.manifest.document.file];
  const base = row.name.split("/").at(-1)!;
  return new Response(context.request.method === "HEAD" ? null : contentOf(entry, storage.packReader(account)), {
    status: 200,
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Disposition": `attachment; filename="${base.replace(/[^\x20-\x7e]|["\\]/g, "_")}"; `
        + `filename*=UTF-8''${encodeURIComponent(base)}`,
      ETag: `"${read.revision}"`,
      "Cad-Revision": String(read.revision),
      "X-Content-Type-Options": "nosniff",
    },
  });
}

/** `PUT /v1/files/<name>`: a manifest committed as the file's next revision, or as a new file. `If-Match:
 * "<revision>"` replaces only that revision; `If-None-Match: *` makes only a new file. */
export async function putFile(context: Context): Promise<Response> {
  const { request } = context;
  const given = named(context.params.name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  const expect = expectOf(request);
  if (expect === undefined) {
    return refuse("bad_request", "If-Match is one revision in quotes (\"3\"), If-None-Match is *, and a commit sends one at most.");
  }
  const length = lengthOf(request);
  if (length === null) return refuse("length_required", "Send Content-Length.");
  if (length > MAX_MANIFEST_BYTES) return refuse("too_large", `A manifest is at most ${MAX_MANIFEST_BYTES} bytes.`);
  const body = await readAtMost(request, length, MAX_MANIFEST_BYTES);
  if (body === null) return refuse("too_large", `A manifest is at most ${MAX_MANIFEST_BYTES} bytes.`);
  const parsed = parseJson(body);
  if (!parsed) return refuse("bad_request", "The body is not JSON in UTF-8.");
  return committed(await storageOf(context).commit(accountOf(context), given.name, parsed.value as Manifest, expect));
}

/** The revision a commit replaces, by its headers; undefined for headers that say none clearly. */
function expectOf(request: Request): Expect | undefined {
  const match = request.headers.get("If-Match");
  const none = request.headers.get("If-None-Match");
  if (match !== null && none !== null) return undefined;
  if (match !== null) {
    const found = /^"([1-9][0-9]{0,15})"$/.exec(match.trim());
    return found ? { revision: Number(found[1]) } : undefined;
  }
  if (none !== null) return none.trim() === "*" ? { none: true } : undefined;
  return null;
}

/** `DELETE /v1/files/<name>`: the file, every revision and every share of it; its packs are swept. */
export async function deleteFile(context: Context): Promise<Response> {
  const given = named(context.params.name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  const storage = storageOf(context);
  const account = accountOf(context);
  const row = await storage.file(account, given.name);
  if (!row) return noFile(given.name);
  await storage.deleteFile(account, row.id);
  return new Response(null, { status: 204 });
}

function noFile(name: string): Response {
  return refuse("not_found", `This account has no file ${JSON.stringify(name)}.`);
}
