/** A share cloned into an account (`POST /v1/clone`): its document and its source become files of the caller's under a
 * folder of their own, the packs copied in the service, and each module's text answered so an agent can edit it.
 * `cad clone` on a computer reads the share's zip and never comes here. */

import { shareDown, shareGone } from "../abuse";
import { json, readAtMost, refuse } from "../http";
import { ID } from "../ids";
import { at, type Entry, type Manifest, type ManifestFile } from "../storage";
import type { Context } from "../worker";
import { accountOf, committed, storageOf } from "./common";
import { packsOf } from "./manifest";
import { named } from "./names";
import { oneFile } from "./uploads";
import { contentOf } from "./zip";

/** The most characters of a module's text an answer holds. */
export const MAX_MODULE_CHARACTERS = 200_000;

/** A clone's answer. */
export interface Cloned {
  folder: string;
  files: Entry[];
  modules: { name: string; code: string; truncated?: true }[];
  left_out: { name: string; reason: string }[];
}

/** `POST /v1/clone {"link": "<origin>/p/<id>", "folder"?}`: `201` the files made, and each module's text. */
export async function cloneRoute(context: Context): Promise<Response> {
  const raw = await readAtMost(context.request, 8192, 8192);
  let body: { link?: unknown; folder?: unknown } | null = null;
  try {
    body = raw ? JSON.parse(new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(raw)) : null;
  } catch {
    body = null;
  }
  const shape = 'The body is {"link": "<a share\'s link, https://cad.fun/p/<id>>", "folder"?: "<where it goes>"}.';
  if (!body || typeof body !== "object" || typeof body.link !== "string") return refuse("bad_request", shape);
  if (body.folder !== undefined && typeof body.folder !== "string") return refuse("bad_request", shape);
  const share = /^https?:\/\/[^/]+\/p\/([A-Za-z0-9_-]{22})$/.exec(body.link)?.[1];
  if (!share) {
    if (/^https?:\/\/[^/]+\/([A-Za-z0-9_-]{22})(#.*)?$/.exec(body.link) || ID.test(body.link)) {
      return refuse("bad_request", "An earlier share link is cloned on a computer: cad clone LINK.");
    }
    return refuse("bad_request", `${shape} A document of yours is copied by building it again.`);
  }
  const answer = await clone(context, share, body.folder as string | undefined);
  return "refusal" in answer ? answer.refusal : json(201, answer.cloned);
}

/** What `share` holds, copied into the caller's account under `folder` (the share's name by default). */
export async function clone(context: Context, share: string, folder?: string): Promise<{ cloned: Cloned } | { refusal: Response }> {
  const { env } = context;
  const storage = storageOf(context);
  const account = accountOf(context);
  if (await shareDown(env, share)) return { refusal: shareGone() };
  const row = await env.DB.prepare("SELECT account, file, revision, with_source FROM shares WHERE id = ?1").bind(share)
    .first<{ account: string; file: string; revision: number; with_source: number }>();
  const read = row && await storage.readManifest(row.account, row.file, row.revision);
  // A document's own link, the caller's or another's, is no share's either: said as any other, with how a document of
  // one's own is copied.
  if (!row || !read) {
    return { refusal: refuse("not_found", "No share has this link: it was deleted, or never existed. A document of "
      + "yours is copied by building it again.") };
  }
  const manifest = read.manifest;
  const into = (folder ?? manifest.name).replace(/^\/+|\/+$/g, "");
  if (!into) return { refusal: refuse("bad_request", "folder names a folder: parts, or parts/bracket.") };

  // The document at its file's path under the folder, the share's files and source as they are; and each file of the
  // source on its own, at its path under the folder: the module and the files its build read.
  const made: { name: string; manifest: Manifest }[] = [];
  const left_out: Cloned["left_out"] = [];
  const document = named(`${into}/${manifest.document.file}`);
  if ("problem" in document) {
    return { refusal: refuse("bad_request", `${JSON.stringify(into)} cannot hold this share's document: ${document.problem}`) };
  }
  const copied: Manifest = { ...manifest };
  if (!row.with_source) delete copied.source;
  made.push({ name: document.name, manifest: copied });
  for (const [path, entry] of Object.entries(row.with_source ? manifest.source ?? {} : {})) {
    const given = named(`${into}/${path}`);
    if ("problem" in given) {
      left_out.push({ name: `${into}/${path}`, reason: "name" });
      continue;
    }
    made.push({ name: given.name, manifest: oneFile(given.name, given.kind, entry as ManifestFile) });
  }
  const keys = new Set<string>();
  for (const { name } of made) {
    const key = (named(name) as { key: string }).key;
    if (keys.has(key) || await storage.file(account, name)) {
      return { refusal: refuse("conflict", `${name} is taken: clone into another folder.`, { name }) };
    }
    keys.add(key);
  }

  // The packs, copied from the owner's where the caller holds none of them.
  const packs = new Set<string>();
  for (const { manifest: each } of made) for (const pack of packsOf(each)) packs.add(pack);
  if (row.account !== account) {
    for (const pack of await storage.missingPacks(account, [...packs])) {
      const object = await env.FILES.get(at.pack(row.account, pack));
      if (!object) return { refusal: refuse("not_found", "This share's files are not there any longer.") };
      await storage.putPack(account, pack, await object.arrayBuffer(), object.size);
    }
  }

  const files: Entry[] = [];
  const modules: Cloned["modules"] = [];
  for (const { name, manifest: each } of made) {
    const done = await storage.commit(account, name, each, { none: true });
    if (!done.ok) return { refusal: committed(done) };
    files.push(done.entry);
    if (done.entry.kind !== "py") continue;
    const text = await new Response(contentOf(each.files[each.document.file], storage.packReader(account))).text();
    const characters = [...text];
    modules.push(characters.length > MAX_MODULE_CHARACTERS
      ? { name, code: characters.slice(0, MAX_MODULE_CHARACTERS).join(""), truncated: true }
      : { name, code: text });
  }
  return { cloned: { folder: into, files, modules, left_out } };
}
