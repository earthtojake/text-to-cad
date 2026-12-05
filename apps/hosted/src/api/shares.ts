/** Shares: a document's one public, read-only link, pinned to a revision (`/v1/shares`, `/s/<id>.zip`). A later commit
 * changes nothing anyone sees until the owner shares again, which moves the link to the current revision; reading a
 * share never changes it. Under `/v1/shares/<id>`, an id D1 holds is a share; any other goes to the earlier share
 * service's links, which `src/legacy/share.ts` reads and deletes. A share that is down (taken down by an operator, or
 * its owner suspended: `src/abuse.ts`) answers `410 gone` to every public read, of either kind of id; a document taken
 * down is never shared again, neither its file nor the same bytes under another. */

import { ABUSE_ADDRESS, shareDown, shareGone } from "../abuse";
import type { Env } from "../env";
import { json, limited, refuse } from "../http";
import { ID, newId } from "../ids";
import { legacyDelete, legacyManifest, legacyPack, uploadsGone } from "../legacy/share";
import type { HostedStorage, Manifest } from "../storage";
import type { Context } from "../worker";
import { accountOf, storageOf } from "./common";
import { packAnswer } from "./documents";
import { packsOf } from "./manifest";
import { named } from "./names";
import { zipAnswer } from "./zip";

const HEX_SHA256 = /^[0-9a-f]{64}$/;
const ZIP = /^([A-Za-z0-9_-]{22})\.zip$/;

interface ShareRow {
  id: string;
  account: string;
  file: string;
  revision: number;
  with_source: number;
  created: string;
  updated: string;
  name: string;
}

function linksOf(origin: string, id: string) {
  return { link: `${origin}/s/${id}`, zip: `${origin}/s/${id}.zip` };
}

/** `POST /v1/shares {"source": <name, id or /d/ link>, "with_source": true}`: the document's share made (`201`), or moved to its
 * current revision (`200`). A document has one share at most. */
export async function makeShare(context: Context): Promise<Response> {
  let body: { source?: unknown; with_source?: unknown } | null = null;
  try {
    body = await context.request.json();
  } catch {
    // Said below.
  }
  const source = body?.source;
  const withSource = body?.with_source ?? true;
  if (typeof source !== "string" || typeof withSource !== "boolean") {
    return refuse("bad_request", 'The body is {"source": "<a document\'s name or id>", "with_source": true or false}.');
  }
  const storage = storageOf(context);
  const account = accountOf(context);
  // A name, an id, or the document's own link.
  const id = /^https?:\/\/[^/]+\/d\/([A-Za-z0-9_-]{22})$/.exec(source)?.[1] ?? (ID.test(source) ? source : null);
  const row = id !== null ? await storage.fileById(account, id)
    : "problem" in named(source) ? null : await storage.file(account, source);
  if (!row) return refuse("not_found", `You have no document ${JSON.stringify(source)}.`);
  if (row.kind === "py") return refuse("bad_request", "A module is not shared: share a document it builds.");
  if (await takenDown(storage, row.account, row.id, row.revision)) {
    return refuse("forbidden", "This document was taken down after a report and is not shared again. To contest it, "
      + `write to ${ABUSE_ADDRESS}.`);
  }
  const now = storage.time();
  const made = newId();
  const kept = await context.env.DB.prepare(
    "INSERT INTO shares (id, account, file, revision, with_source, created, updated) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?6) "
    + "ON CONFLICT (file) DO UPDATE SET revision = excluded.revision, with_source = excluded.with_source, "
    + "updated = excluded.updated RETURNING id, revision",
  ).bind(made, account, row.id, row.revision, withSource ? 1 : 0, now).first<{ id: string; revision: number }>();
  return json(kept!.id === made ? 201 : 200, {
    id: kept!.id, ...linksOf(context.url.origin, kept!.id), document: row.id, revision: kept!.revision,
  });
}

/** Whether a document's revision is one an operator took down: its file's share was, or a share of the same bytes
 * (its document's own file), whoever shared them. */
async function takenDown(storage: HostedStorage, account: string, file: string, revision: number): Promise<boolean> {
  if (await storage.env.DB.prepare("SELECT 1 AS hit FROM takedowns WHERE file = ?1").bind(file).first()) return true;
  const read = await storage.readManifest(account, file, revision);
  const sha256 = read?.manifest.files[read.manifest.document.file]?.sha256;
  return !!sha256 && !!(await storage.env.DB.prepare("SELECT 1 AS hit FROM takedowns WHERE sha256 = ?1").bind(sha256).first());
}

/** `GET /v1/shares`: the account's shares, the newest first. */
export async function listShares(context: Context): Promise<Response> {
  return json(200, { shares: await sharesOf(context.env, context.url.origin, accountOf(context)) });
}

/** The account's shares as `GET /v1/shares` answers them, the newest first, their links on `origin`. */
export async function sharesOf(env: Env, origin: string, account: string) {
  const { results } = await env.DB.prepare(
    "SELECT s.*, f.name FROM shares s JOIN files f ON f.id = s.file WHERE s.account = ?1 ORDER BY s.updated DESC, s.id",
  ).bind(account).all<ShareRow>();
  return results.map((row) => ({
    id: row.id, link: linksOf(origin, row.id).link, document: row.file, name: row.name,
    revision: row.revision, created: row.created, updated: row.updated,
  }));
}

/** The share of an id, from D1; null for an id it does not hold. */
async function shareOf(context: Context, id: string): Promise<ShareRow | null> {
  if (!ID.test(id)) return null;
  return context.env.DB.prepare("SELECT s.*, f.name FROM shares s JOIN files f ON f.id = s.file WHERE s.id = ?1")
    .bind(id).first<ShareRow>();
}

/** The share's pinned manifest as anyone reads it: without its source where the owner shared none. */
async function pinned(storage: HostedStorage, share: ShareRow): Promise<Manifest | null> {
  const read = await storage.readManifest(share.account, share.file, share.revision);
  if (!read) return null;
  if (!share.with_source) delete read.manifest.source;
  return read.manifest;
}

/** Whether a read of a share may go on, asked here for every one. A read the MCP server's `cad_http` makes for the
 * page carries the token's account as its caller (the router gives a share's public routes none), and counts in
 * LIMIT_ACCOUNT by that account, so a signed-in person viewing shares is held to an account's limit, not to the
 * public one; any other read counts in LIMIT_PUBLIC by the client's address. */
function readLimited(context: Context): Promise<Response | null> {
  const reader = context.caller?.account;
  return reader ? limited(context.env.LIMIT_ACCOUNT, context.request, "reads of shares", reader)
                : limited(context.env.LIMIT_PUBLIC, context.request, "reads of shares");
}

function noShare(): Response {
  return refuse("not_found", "No share has this id: it was deleted, or never existed.");
}

/** `GET /v1/shares/<id>` (public): the pinned revision's manifest. */
export async function readShare(context: Context): Promise<Response> {
  if (await shareDown(context.env, context.params.id)) return shareGone();
  const share = await shareOf(context, context.params.id);
  if (!share) return legacyManifest(context.request, context.env, context.params.id, () => readLimited(context));
  const slow = await readLimited(context);
  if (slow) return slow;
  const manifest = await pinned(storageOf(context), share);
  if (!manifest) return noShare();
  return json(200, manifest, { "Cad-Revision": String(share.revision) });
}

/** `GET /v1/shares/<id>/packs/<pack id>` (public): a pack the pinned manifest names. */
export async function readSharePack(context: Context): Promise<Response> {
  const { id, pack } = context.params;
  if (await shareDown(context.env, id)) return shareGone();
  const share = await shareOf(context, id);
  if (!share) return legacyPack(context.request, context.env, id, pack, () => readLimited(context));
  if (!HEX_SHA256.test(pack)) return refuse("bad_request", "A pack id is the lowercase hex SHA-256 of the pack's bytes.");
  const slow = await readLimited(context);
  if (slow) return slow;
  const storage = storageOf(context);
  const manifest = await pinned(storage, share);
  if (!manifest) return noShare();
  const object = packsOf(manifest).has(pack) ? await storage.readPack(share.account, pack) : null;
  if (!object) return refuse("not_found", "This share names no pack of this id.");
  return packAnswer(context.request, object, "private, max-age=31536000, immutable");
}

/** `GET /v1/shares/<id>/zip` and `GET /s/<id>.zip` (public): the pinned revision's files and source as a zip. */
export async function shareZip(context: Context): Promise<Response> {
  if (await shareDown(context.env, context.params.id)) return shareGone();
  const share = await shareOf(context, context.params.id);
  if (!share) return noShare();
  return zipOfShare(context, share);
}

async function zipOfShare(context: Context, share: ShareRow): Promise<Response> {
  const slow = await readLimited(context);
  if (slow) return slow;
  const storage = storageOf(context);
  const manifest = await pinned(storage, share);
  if (!manifest) return noShare();
  return zipAnswer(context.request, manifest, storage.packReader(share.account));
}

/** `GET /s/<id>.zip`: the share's zip. (`/s/<id>`, the share's page, is the viewer's.) */
export async function shareZipPage(context: Context): Promise<Response> {
  const zip = ZIP.exec(context.params.file);
  if (zip && await shareDown(context.env, zip[1])) return shareGone();
  const share = zip && await shareOf(context, zip[1]);
  if (!share) return noShare();
  return zipOfShare(context, share);
}

/** `DELETE /v1/shares/<id>`: a share, by its owner's bearer token with `cad:build`; for an id D1 does not hold, the
 * earlier service's delete, by the share's delete secret. */
export async function deleteShare(context: Context): Promise<Response> {
  const share = await shareOf(context, context.params.id);
  if (!share) return legacyDelete(context.request, context.env, context.params.id);
  // A public route's caller is a bearer token's: the router's `who` takes no cookie here.
  const caller = await context.who();
  if (!caller) {
    return refuse("unauthorized", "Sign in to cad.fun first: cad login, or a token in CAD_TOKEN.", {},
                  { "WWW-Authenticate": "Bearer" });
  }
  if (!caller.scopes.has("cad:build")) {
    return refuse("forbidden", "This needs the cad:build scope, which this credential does not carry.");
  }
  if (caller.account !== share.account) return noShare();
  await removeShare(context.env, caller.account, share.id);
  return new Response(null, { status: 204 });
}

/** Deletes the account's share `id`: whether the account held it. */
export async function removeShare(env: Env, account: string, id: string): Promise<boolean> {
  const done = await env.DB.prepare("DELETE FROM shares WHERE id = ?1 AND account = ?2").bind(id, account).run();
  return (done.meta.changes ?? 0) > 0;
}

/** `PUT /v1/shares/<id>[/packs/<pack id>]`: the earlier service's uploads, over. */
export function shareUploadGone(): Response {
  return uploadsGone();
}
