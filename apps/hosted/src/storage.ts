/** Where an account's files are kept: the one interface the routes, the builds and the shares commit and read
 * through. A file's revision is a manifest (`cad-file/1`: the share manifest's members, unsealed) and the packs it
 * names; packs are an account's, named by their SHA-256, shared by every revision that names them. */

/** One file of a manifest: its bytes' SHA-256, its length, and where they lie: ranges of packs. */
export interface ManifestFile {
  sha256: string;
  bytes: number;
  at: [pack: string, offset: number, length: number][];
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
  | { ok: true; created: boolean; entry: Entry }
  | { ok: false; reason: "missing_packs"; missing: string[] }
  | { ok: false; reason: "conflict" }
  | { ok: false; reason: "too_large"; bytes: number; limit: number }
  | { ok: false; reason: "quota_exceeded"; used: number; limit: number };

export interface Storage {
  /** The packs of `packs` the account holds no copy of. */
  missingPacks(account: string, packs: string[]): Promise<string[]>;
  /** Keeps a pack whose bytes' SHA-256 is `pack`; refuses (null) bytes of another digest. */
  putPack(account: string, pack: string, body: ReadableStream | ArrayBuffer, bytes: number):
    Promise<{ pack: string; bytes: number } | null>;
  /** Commits `manifest` as the next revision of the file `name` (made where there is none), as one compare and
   * set of the file's revision, once every pack it names is held. `build` names the build that made it. */
  commit(account: string, name: string, manifest: Manifest, expect: Expect, build?: { build: string; module: string }):
    Promise<Committed>;
  /** A file's manifest at `revision`, its current one by default; null where there is none. */
  readManifest(account: string, file: string, revision?: number): Promise<{ manifest: Manifest; revision: number } | null>;
}
