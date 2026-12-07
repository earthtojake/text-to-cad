/** Where an account's files are kept: the one interface the routes, the builds and the shares commit and read
 * through, and its one implementation, over R2 and D1 (`HostedStorage`). A file's revision is a manifest
 * (`cad-file/1`: the share manifest's members, unsealed) and the packs it names; packs are an account's, named by
 * their SHA-256, shared by every revision that names them. */

import { checkManifest, checkPieces } from "./api/manifest";
import { collisionKey, named } from "./api/names";
import type { Env } from "./env";
import { newId, sha256Hex } from "./ids";

/** One file of a manifest: its bytes' SHA-256, its length, and where they lie: ranges of packs. */
export interface ManifestFile {
  sha256: string;
  bytes: number;
  at: [pack: string, offset: number, length: number][];
}

/** What a page reads of a revision's document, which the machine made of it (`cad-pieces/1`): the module its
 * structure was made for (`producer`, its SHA-256), what made its meshes (`mesher`, as the builder's
 * `mesher.generated.json` names it: what decides their bytes, which another module's page reads alike), the SHA-256
 * of the document's file it was made of, and each piece by its kind and
 * the name a page asks for it by: its own bytes' SHA-256 and length, and where its gzip member lies, as a manifest's
 * file is kept. Kept beside the revision's manifest, its packs the revision's as the manifest's are. */
export interface PiecesIndex {
  format: "cad-pieces/1";
  producer: string;
  mesher: string;
  document: string;
  pieces: { structure?: Record<string, ManifestFile>; mesh?: Record<string, ManifestFile> };
}

/** A revision's manifest: the document among its files, and a model's source beside them. */
export interface Manifest {
  format: "cad-file/1";
  name: string;
  document: { kind: string; name: string; file: string; [member: string]: unknown };
  files: Record<string, ManifestFile>;
  source?: Record<string, ManifestFile>;
}

/** A file of an account as the API answers it. */
export interface Entry {
  id: string;
  name: string;
  kind: string;
  bytes: number;
  revision: number;
  created: string;
  updated: string;
  /** The document's private page; null for a module. */
  link: string | null;
  share: { id: string; link: string; revision: number } | null;
  made_by: { build: string; module: string } | null;
}

/** The revision a commit replaces: only that one (`If-Match`), only where the name holds no file yet
 * (`If-None-Match: *`), or whichever is current. */
export type Expect = { revision: number } | { none: true } | null;

/** A commit's outcome: the file's entry (made, or a new revision), or why nothing was committed. */
export type Committed =
  | { ok: true; created: boolean; entry: Entry; pieces: boolean }
  | { ok: false; reason: "missing_packs"; missing: string[] }
  | { ok: false; reason: "conflict" }
  | { ok: false; reason: "too_large"; bytes: number; limit: number }
  | { ok: false; reason: "quota_exceeded"; used: number; limit: number; of?: "bytes" | "files" }
  | { ok: false; reason: "bad_request"; hint: string };

export interface Storage {
  /** The packs of `packs` the account holds no copy of. */
  missingPacks(account: string, packs: string[]): Promise<string[]>;
  /** Keeps a pack whose bytes' SHA-256 is `pack`; refuses (null) bytes of another digest. */
  putPack(account: string, pack: string, body: ReadableStream | ArrayBuffer, bytes: number):
    Promise<{ pack: string; bytes: number } | null>;
  /** Commits `manifest` as the next revision of the file `name` (made where there is none), as one compare and
   * set of the file's revision, once every pack it names is held. The manifest is checked here: one not of its
   * file's shape is `bad_request`, saying what. `build` names the build that made it. `pieces`, what a page reads of
   * its document, is kept with it where it is of its shape, of the document's own file, its packs held and within
   * the account's stored bytes with the revision's; else the revision is committed without it, which never fails a
   * commit (`pieces` in the outcome: whether it was kept). */
  commit(account: string, name: string, manifest: Manifest, expect: Expect, build?: { build: string; module: string },
         pieces?: PiecesIndex): Promise<Committed>;
  /** A file's manifest at `revision`, its current one by default; null where there is none. */
  readManifest(account: string, file: string, revision?: number): Promise<{ manifest: Manifest; revision: number } | null>;
  /** The pieces' index of a file's revision; null where it has none. */
  readPieces(account: string, file: string, revision: number): Promise<PiecesIndex | null>;
}

// ---- the implementation, over R2 (FILES) and D1 (DB) ---------------------------------------------

export const DAY_MS = 24 * 60 * 60 * 1000;
/** The most files an account holds. */
export const MAX_FILES = 10_000;
/** How long a revision no longer current, and a pack no kept revision names, are kept: for a page still reading
 * one, and for a commit whose packs were just uploaded. */
export const KEPT_MS = DAY_MS;
/** How old a manifest that no commit of D1 holds must be before a commit of its revision writes over it: older than
 * any commit still between its manifest and its row. */
const ORPHAN_MS = 60 * 1000;

/** The free tier's limits on what is kept (wrangler.jsonc's `vars`; a value that is no positive number is the
 * default). */
export function limitsOf(env: Env) {
  return {
    /** The distinct packs an account's revisions name, together. */
    storedBytes: positive(env.FREE_STORED_BYTES, 1024 * 1024 * 1024),
    /** The distinct packs one commit names, together. */
    commitBytes: positive(env.MAX_BUILD_BYTES, 256 * 1024 * 1024),
    /** One pack. */
    packBytes: positive(env.MAX_PACK_BYTES, 8 * 1024 * 1024),
    /** The pieces a page reads that one build's machine made of the documents it built, as stored: past it, a
     * document's are not kept, whole (the build is kept all the same). */
    pieceBytes: positive(env.MAX_PIECES_BYTES, 256 * 1024 * 1024),
  };
}

function positive(value: string | undefined, fallback: number): number {
  const number = Number(value);
  return value !== undefined && value !== "" && Number.isFinite(number) && number > 0 ? number : fallback;
}

/** Where each thing is kept in FILES. */
export const at = {
  account: (account: string) => `a/${account}/`,
  pack: (account: string, pack: string) => `a/${account}/p/${pack}`,
  manifests: (account: string, file: string) => `a/${account}/m/${file}/`,
  manifest: (account: string, file: string, revision: number) => `a/${account}/m/${file}/${revision}`,
  /** Beside its revision's manifest, under the file's manifests: it goes as they go. */
  pieces: (account: string, file: string, revision: number) => `a/${account}/m/${file}/${revision}.pieces`,
};

/** A file's row as the entries are read: the file, and its share where it has one. */
export interface FileRow {
  id: string;
  account: string;
  name: string;
  name_key: string;
  kind: string;
  revision: number;
  bytes: number;
  created: string;
  updated: string;
  made_by_build: string | null;
  made_by_module: string | null;
  share_id: string | null;
  share_revision: number | null;
}

const ENTRY = "SELECT f.*, s.id AS share_id, s.revision AS share_revision FROM files f LEFT JOIN shares s ON s.file = f.id";

/** Storage over R2 and D1: packs and manifests in FILES, what names them in DB. `origin` is the one the entries'
 * links name; `now`, the clock. */
export class HostedStorage implements Storage {
  constructor(readonly env: Env, readonly origin: string, readonly now: () => number = Date.now) {}

  /** A file's row as the API answers it. */
  entry(row: FileRow): Entry {
    return {
      id: row.id,
      name: row.name,
      kind: row.kind,
      bytes: row.bytes,
      revision: row.revision,
      created: row.created,
      updated: row.updated,
      link: row.kind === "py" ? null : `${this.origin}/p/${row.id}`,
      share: row.share_id === null ? null
        : { id: row.share_id, link: `${this.origin}/p/${row.share_id}`, revision: row.share_revision! },
      made_by: row.made_by_build === null ? null : { build: row.made_by_build, module: row.made_by_module ?? "" },
    };
  }

  /** The account's file of a name, by its collision key; null for none. */
  async file(account: string, name: string): Promise<FileRow | null> {
    return this.env.DB.prepare(`${ENTRY} WHERE f.account = ?1 AND f.name_key = ?2`)
      .bind(account, collisionKey(name)).first<FileRow>();
  }

  /** The account's file of an id; null for none (another account's among them). */
  async fileById(account: string, id: string): Promise<FileRow | null> {
    return this.env.DB.prepare(`${ENTRY} WHERE f.account = ?1 AND f.id = ?2`).bind(account, id).first<FileRow>();
  }

  /** The account's files by name (by its UTF-8 bytes), after the name `after`, of a prefix and a kind where given:
   * `limit` of them, and whether more follow. */
  async files(account: string, { prefix = "", kind = null, after = null, limit }:
              { prefix?: string; kind?: string | null; after?: string | null; limit: number }): Promise<{ rows: FileRow[]; more: boolean }> {
    const { results } = await this.env.DB.prepare(
      `${ENTRY} WHERE f.account = ?1 AND substr(f.name, 1, length(?2)) = ?2 AND (?3 IS NULL OR f.kind = ?3) `
      + "AND (?4 IS NULL OR f.name > ?4) ORDER BY f.name LIMIT ?5",
    ).bind(account, prefix, kind, after, limit + 1).all<FileRow>();
    return { rows: results.slice(0, limit), more: results.length > limit };
  }

  /** The account's documents (every file but its modules), the last changed first, after `after` (a row's `updated`
   * and `id`, which order the ties): `limit` of them, and whether more follow. */
  async documents(account: string, { after = null, limit }: { after?: { updated: string; id: string } | null; limit: number }):
    Promise<{ rows: FileRow[]; more: boolean }> {
    const { results } = await this.env.DB.prepare(
      `${ENTRY} WHERE f.account = ?1 AND f.kind != 'py' `
      + "AND (?2 IS NULL OR f.updated < ?2 OR (f.updated = ?2 AND f.id < ?3)) ORDER BY f.updated DESC, f.id DESC LIMIT ?4",
    ).bind(account, after?.updated ?? null, after?.id ?? null, limit + 1).all<FileRow>();
    return { rows: results.slice(0, limit), more: results.length > limit };
  }

  async missingPacks(account: string, packs: string[]): Promise<string[]> {
    const { results } = await this.env.DB.prepare(
      "SELECT DISTINCT value FROM json_each(?1) WHERE value NOT IN (SELECT id FROM packs WHERE account = ?2) ORDER BY value",
    ).bind(JSON.stringify(packs), account).all<{ value: string }>();
    return results.map((row) => row.value);
  }

  async putPack(account: string, pack: string, body: ReadableStream | ArrayBuffer, bytes: number):
    Promise<{ pack: string; bytes: number } | null> {
    const data = body instanceof ArrayBuffer ? body : await new Response(body).arrayBuffer();
    if (data.byteLength !== bytes || await sha256Hex(data) !== pack) return null;
    // The bytes first, then the row that says they are held: a row never names a pack that is not there, but for a
    // sweep that lands between the two (which deletes only a pack uploaded over a day ago).
    await this.env.FILES.put(at.pack(account, pack), data, { httpMetadata: { contentType: "application/octet-stream" } });
    await this.env.DB.prepare(
      "INSERT INTO packs (account, id, bytes, created) VALUES (?1, ?2, ?3, ?4) "
      + "ON CONFLICT (account, id) DO UPDATE SET bytes = excluded.bytes, created = excluded.created",
    ).bind(account, pack, bytes, this.time()).run();
    return { pack, bytes };
  }

  /** The bytes of every pack the account holds, those no revision names yet (or any longer) among them. */
  async heldBytes(account: string): Promise<number> {
    return (await this.env.DB.prepare("SELECT COALESCE(SUM(bytes), 0) AS bytes FROM packs WHERE account = ?1")
      .bind(account).first<number>("bytes")) ?? 0;
  }

  /** The bytes the account keeps: the distinct packs its revisions name, together. */
  async storedBytes(account: string): Promise<number> {
    return (await this.env.DB.prepare(
      "SELECT COALESCE(SUM(p.bytes), 0) AS bytes FROM packs p WHERE p.account = ?1 "
      + "AND EXISTS (SELECT 1 FROM revision_packs r WHERE r.account = ?1 AND r.pack = p.id)",
    ).bind(account).first<number>("bytes")) ?? 0;
  }

  /** The bytes the account would keep once revisions naming `packs` were committed: its stored bytes and those of
   * the packs it holds of them that no revision names yet. */
  async storedAfter(account: string, packs: string[]): Promise<number> {
    return (await this.env.DB.prepare(
      "SELECT COALESCE(SUM(p.bytes), 0) AS bytes FROM packs p WHERE p.account = ?1 AND (p.id IN (SELECT value FROM json_each(?2)) "
      + "OR EXISTS (SELECT 1 FROM revision_packs r WHERE r.account = ?1 AND r.pack = p.id))",
    ).bind(account, JSON.stringify(packs)).first<number>("bytes")) ?? 0;
  }

  async commit(account: string, name: string, manifest: Manifest, expect: Expect,
               build?: { build: string; module: string }, pieces?: PiecesIndex): Promise<Committed> {
    const given = named(name);
    if ("problem" in given) return { ok: false, reason: "bad_request", hint: given.problem };
    const checked = checkManifest(manifest, given.kind);
    if ("problem" in checked) return { ok: false, reason: "bad_request", hint: checked.problem };
    let packs = JSON.stringify([...checked.packs.keys()]);

    // Every pack it names held, each range inside its pack, and the packs within one commit's and the account's
    // limits.
    const { results: held } = await this.env.DB.prepare(
      "SELECT id, bytes FROM packs WHERE account = ?1 AND id IN (SELECT value FROM json_each(?2))",
    ).bind(account, packs).all<{ id: string; bytes: number }>();
    const sizes = new Map(held.map((row) => [row.id, row.bytes]));
    const missing = [...checked.packs.keys()].filter((pack) => !sizes.has(pack)).sort();
    if (missing.length) return { ok: false, reason: "missing_packs", missing };
    for (const [pack, end] of checked.packs) {
      if (end > sizes.get(pack)!) return { ok: false, reason: "bad_request", hint: `A range runs past the end of pack ${pack}.` };
    }
    const limits = limitsOf(this.env);
    const bytes = [...sizes.values()].reduce((sum, size) => sum + size, 0);
    if (bytes > limits.commitBytes) return { ok: false, reason: "too_large", bytes, limit: limits.commitBytes };
    const after = await this.storedAfter(account, [...checked.packs.keys()]);
    if (after > limits.storedBytes) {
      return { ok: false, reason: "quota_exceeded", used: await this.storedBytes(account), limit: limits.storedBytes };
    }
    const kept = pieces && await this.piecesKept(account, pieces, checked.manifest, checked.packs, limits.storedBytes);
    if (kept) packs = JSON.stringify([...new Set([...checked.packs.keys(), ...kept.keys()])]);

    // The revision it replaces.
    const current = await this.file(account, name);
    if (expect && "none" in expect && current) return { ok: false, reason: "conflict" };
    if (expect && "revision" in expect && current?.revision !== expect.revision) return { ok: false, reason: "conflict" };
    if (!current) {
      const files = (await this.env.DB.prepare("SELECT count(*) AS n FROM files WHERE account = ?1").bind(account)
        .first<number>("n")) ?? 0;
      if (files >= MAX_FILES) return { ok: false, reason: "quota_exceeded", used: files, limit: MAX_FILES, of: "files" };
    }
    const file = current?.id ?? newId();
    const revision = (current?.revision ?? 0) + 1;
    const documentBytes = checked.manifest.files[checked.manifest.document.file].bytes;
    const now = this.time();

    // The manifest first, put only where its revision holds none: of two commits of one revision, one puts it. A
    // manifest no row came to hold (a commit cut off between the two) is written over once it is old.
    const key = at.manifest(account, file, revision);
    const body = JSON.stringify(checked.manifest);
    const options = { httpMetadata: { contentType: "application/json" } };
    let put = await this.env.FILES.put(key, body, { ...options, onlyIf: new Headers({ "If-None-Match": "*" }) });
    if (!put) {
      const orphan = await this.env.FILES.head(key);
      if (!orphan || orphan.uploaded.getTime() > this.now() - ORPHAN_MS) return { ok: false, reason: "conflict" };
      put = await this.env.FILES.put(key, body, { ...options, onlyIf: { etagMatches: orphan.etag } });
      if (!put) return { ok: false, reason: "conflict" };
    }

    // Its pieces' index beside it (no commit but this one writes this revision's), gone with it if the rows fail; one
    // left at its key (an orphan's, a delete cut short) is of another document, and goes where it keeps none.
    const piecesKey = at.pieces(account, file, revision);
    if (kept) await this.env.FILES.put(piecesKey, JSON.stringify(pieces), options);
    else await this.env.FILES.delete(piecesKey);

    // Then the rows, as one transaction that fails whole: the file's revision compared and set (a new file's name
    // taken only where its key is free), the revision, and the packs it names, each of which must still be held (a
    // pack the sweep took meanwhile is NULL, which the column refuses).
    const db = this.env.DB;
    const kind = given.kind;
    const statements = current
      ? [
        db.prepare("INSERT INTO revisions (file, revision, bytes, created, build) VALUES "
          + "(?1, ?2, (SELECT ?3 FROM files WHERE id = ?1 AND revision = ?4), ?5, ?6)")
          .bind(file, revision, documentBytes, current.revision, now, build?.build ?? null),
        db.prepare("UPDATE files SET revision = ?2, bytes = ?3, updated = ?4, made_by_build = ?5, made_by_module = ?6 "
          + "WHERE id = ?1 AND revision = ?7")
          .bind(file, revision, documentBytes, now, build?.build ?? null, build?.module ?? null, current.revision),
      ]
      : [
        db.prepare("INSERT INTO files (id, account, name, name_key, kind, revision, bytes, created, updated, made_by_build, "
          + "made_by_module) VALUES (?1, ?2, ?3, ?4, ?5, 1, ?6, ?7, ?7, ?8, ?9)")
          .bind(file, account, given.name, given.key, kind, documentBytes, now, build?.build ?? null, build?.module ?? null),
        db.prepare("INSERT INTO revisions (file, revision, bytes, created, build) VALUES (?1, 1, ?2, ?3, ?4)")
          .bind(file, documentBytes, now, build?.build ?? null),
      ];
    statements.push(db.prepare(
      "INSERT INTO revision_packs (file, revision, account, pack) SELECT ?1, ?2, ?3, "
      + "(SELECT p.id FROM packs p WHERE p.account = ?3 AND p.id = j.value) FROM json_each(?4) j",
    ).bind(file, revision, account, packs));
    try {
      await db.batch(statements);
    } catch (error) {
      await this.env.FILES.delete(kept ? [key, piecesKey] : key);
      if (!/constraint/i.test(String(error))) throw error;
      const gone = await this.missingPacks(account, [...checked.packs.keys()]);
      if (gone.length) return { ok: false, reason: "missing_packs", missing: gone };
      // A pack only its pieces named, swept meanwhile: the revision once more, without them (pieces never fail a
      // commit).
      if (kept && pieces && await this.missingPacks(account, [...kept.keys()]).then((lost) => lost.length > 0)) {
        return this.commit(account, name, manifest, expect, build);
      }
      return { ok: false, reason: "conflict" };
    }
    const row = await this.fileById(account, file);
    return { ok: true, created: !current, entry: this.entry(row!), pieces: !!kept };
  }

  /** The packs of `pieces` where it is kept with the revision of `manifest` (`commit`): of its shape, of the
   * manifest's own document, each pack held and each range inside it, and the account within `limit` with them;
   * else null. */
  private async piecesKept(account: string, pieces: PiecesIndex, manifest: Manifest, manifestPacks: Map<string, number>,
                           limit: number): Promise<Map<string, number> | null> {
    const checked = checkPieces(pieces);
    if ("problem" in checked || checked.index.document !== manifest.files[manifest.document.file].sha256) return null;
    const { results } = await this.env.DB.prepare(
      "SELECT id, bytes FROM packs WHERE account = ?1 AND id IN (SELECT value FROM json_each(?2))",
    ).bind(account, JSON.stringify([...checked.packs.keys()])).all<{ id: string; bytes: number }>();
    const sizes = new Map(results.map((row) => [row.id, row.bytes]));
    for (const [pack, end] of checked.packs) if (!(end <= (sizes.get(pack) ?? -1))) return null;
    const after = await this.storedAfter(account, [...new Set([...manifestPacks.keys(), ...checked.packs.keys()])]);
    return after > limit ? null : checked.packs;
  }

  async readManifest(account: string, file: string, revision?: number):
    Promise<{ manifest: Manifest; revision: number } | null> {
    const row = await this.env.DB.prepare(
      "SELECT r.revision FROM revisions r JOIN files f ON f.id = r.file WHERE f.account = ?1 AND f.id = ?2 "
      + "AND r.revision = COALESCE(?3, f.revision)",
    ).bind(account, file, revision ?? null).first<{ revision: number }>();
    if (!row) return null;
    const object = await this.env.FILES.get(at.manifest(account, file, row.revision));
    if (!object) return null;
    return { manifest: await object.json<Manifest>(), revision: row.revision };
  }

  async readPieces(account: string, file: string, revision: number): Promise<PiecesIndex | null> {
    return (await this.readPiecesSized(account, file, revision))?.index ?? null;
  }

  /** The pieces' index of a file's revision and its length as kept (what holding it costs, read); null where it has
   * none. */
  async readPiecesSized(account: string, file: string, revision: number):
    Promise<{ index: PiecesIndex; bytes: number } | null> {
    const object = await this.env.FILES.get(at.pieces(account, file, revision));
    return object ? { index: await object.json<PiecesIndex>(), bytes: object.size } : null;
  }

  /** A pack the account holds, as kept; null for none. */
  async readPack(account: string, pack: string): Promise<R2ObjectBody | null> {
    return this.env.FILES.get(at.pack(account, pack));
  }

  /** A pack's bytes, for a zip or a file's content: one that is not held fails the read. */
  packReader(account: string): (pack: string) => Promise<Uint8Array> {
    return async (pack) => {
      const object = await this.env.FILES.get(at.pack(account, pack));
      if (!object) throw new Error("A pack the manifest names is not held.");
      return new Uint8Array(await object.arrayBuffer());
    };
  }

  /** The bytes of a range of a pack the account holds, read alone: one not held, or shorter, fails the read. */
  rangeReader(account: string): (pack: string, offset: number, length: number) => Promise<Uint8Array> {
    return async (pack, offset, length) => {
      const object = await this.env.FILES.get(at.pack(account, pack), { range: { offset, length } });
      if (!object) throw new Error("A pack the index names is not held.");
      const bytes = new Uint8Array(await object.arrayBuffer());
      if (bytes.byteLength !== length) throw new Error("A range runs past the end of its pack.");
      return bytes;
    };
  }

  /** Deletes a file: every revision and every share of it at once, its manifests with it; its packs are the
   * sweep's. The number of shares it had. */
  async deleteFile(account: string, file: string): Promise<number> {
    const [shares] = await this.env.DB.batch([
      this.env.DB.prepare("SELECT count(*) AS n FROM shares WHERE account = ?1 AND file = ?2").bind(account, file),
      this.env.DB.prepare("DELETE FROM files WHERE account = ?1 AND id = ?2").bind(account, file),
    ]);
    await deleteUnder(this.env.FILES, at.manifests(account, file));
    return (shares.results[0] as { n: number }).n;
  }

  /** The clock's time, as the tables keep it. */
  time(): string {
    return new Date(this.now()).toISOString();
  }
}

/** Every object under `prefix`, deleted, in calls of up to 1000 keys (a list's page): listed again from the start
 * after each, until none is left. */
export async function deleteUnder(bucket: R2Bucket, prefix: string): Promise<number> {
  let deleted = 0;
  for (;;) {
    const page = await bucket.list({ prefix });
    if (!page.objects.length) return deleted;
    await bucket.delete(page.objects.map((object) => object.key));
    deleted += page.objects.length;
  }
}
