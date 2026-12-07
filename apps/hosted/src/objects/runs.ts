/** What a run on the machine sends and keeps: the files a build or a read places, as the runner's request tar; and
 * from its answer, a build's outputs committed as revisions of the account's files and its result, with what a page
 * reads of each .xbf it built (its pieces), or a read's files. The account's object runs these one at a time
 * (`account.ts`). */

import makers from "../../builder/pieces.generated.json";
import { DOCUMENT_KINDS, FORMAT, MEMBER_LEAST, memberMost, PIECE_ID_LENGTH, PIECE_KINDS, PIECES_FORMAT, PIECES_MOST }
  from "../api/manifest";
import { kindOf, named } from "../api/names";
import { PACK_BYTES, packFile } from "../api/uploads";
import { contentOf } from "../api/zip";
import type { Env } from "../env";
import { hex, sha256Hex } from "../ids";
import { HostedStorage, limitsOf, type Manifest, type ManifestFile, type PiecesIndex } from "../storage";
import { readTar, tarStream, type TarFile } from "../tar";
import type { Machine } from "./builder";

/** A build as its object keeps it: the module's revision committed for it, the inputs named, its cap. */
export interface BuildJob {
  kind: "build";
  id: string;
  account: string;
  /** The origin its documents' links name. */
  origin: string;
  name: string;
  revision: number;
  inputs: string[];
  seconds: number;
}

/** A read: the command's words after `cad`, the document it places (its owner's file at a revision, placed at
 * `as`), and what becomes of the files it writes: their bytes in the answer, or an export kept in R2. */
export interface ReadJob {
  kind: "read";
  id: string;
  account: string;
  argv: string[];
  place: { owner: string; file: string; revision: number; as: string } | null;
  keep: { inline: { files: number; bytes: number } } | { export: { id: string; name: string; format: string } };
  seconds: number;
}

export type Job = BuildJob | ReadJob;

export interface BuildError {
  reason: "timeout" | "failed" | "too_large" | "quota_exceeded" | "machine" | "cancelled";
  message: string;
}

/** A build's result (docs/design/hosted.md, "Builds"). */
export interface BuildResult {
  build: string;
  state: "queued" | "running" | "done" | "failed" | "cancelled";
  name: string;
  revision: number | null;
  seconds: number | null;
  warm: boolean | null;
  exit: number | null;
  models: unknown[];
  files: { name: string; kind: string; revision: number; link: string }[];
  left_out: { name: string; reason: string }[];
  stdout: string;
  stderr: string;
  error: BuildError | null;
}

/** A read's outcome: the command's exit, output and JSON, and the files it wrote that were kept. */
export interface ReadResult {
  exit: number | null;
  seconds: number;
  stdout: string;
  stderr: string;
  json: unknown;
  files: { name: string; bytes: number; sha256: string; data?: Uint8Array }[];
  error: BuildError | null;
}

/** A build that ended before its machine answered (refused, stopped, lost). */
export function endedEarly(job: BuildJob, state: "failed" | "cancelled", error: BuildError): BuildResult {
  return { build: job.id, state, name: job.name, revision: job.revision, seconds: null, warm: null, exit: null,
           models: [], files: [], left_out: [], stdout: "", stderr: "", error };
}

/** A file placed on the machine: its name there, and its bytes, read from the packs of the account that holds them. */
interface Placed {
  name: string;
  entry: ManifestFile;
  holder: string;
}

/** The runner's request: `request.json`, then each file at `in/<name>`. */
function request(storage: HostedStorage, body: Record<string, unknown>, placed: Placed[]): ReadableStream<Uint8Array> {
  const json = new TextEncoder().encode(JSON.stringify(body));
  const files: TarFile[] = [{ name: "request.json", bytes: json.byteLength, body: () => json }];
  for (const file of placed) {
    files.push({ name: `in/${file.name}`, bytes: file.entry.bytes,
                 body: () => contentOf(file.entry, storage.packReader(file.holder)) });
  }
  return tarStream(files);
}

/** A file's own document entry at its current revision, or at `revision`. */
async function documentEntry(storage: HostedStorage, account: string, file: string, revision?: number):
  Promise<ManifestFile | null> {
  const read = await storage.readManifest(account, file, revision);
  return read ? read.manifest.files[read.manifest.document.file] ?? null : null;
}

/** The machine's answer to `path`: its report, and each file it sent, as `keep` takes it (in order), and after them
 * each piece's member, as `piece` takes it (`pieces/<n>`; a body neither reads is skipped). A machine that answers
 * anything else throws. */
async function exchange(machine: Machine, path: string, body: ReadableStream<Uint8Array>,
                        keep: (name: string, bytes: number, body: ReadableStream<Uint8Array>,
                               report: Record<string, unknown>) => Promise<void>,
                        answered: (response: Response) => void,
                        piece?: (entry: string, bytes: number, body: ReadableStream<Uint8Array>,
                                 report: Record<string, unknown>) => Promise<void>):
  Promise<Record<string, unknown>> {
  const response = await machine.fetch(new Request(`http://machine${path}`, { method: "POST", body }));
  answered(response);
  if (response.status !== 200 || !response.body) {
    throw new MachineError(`the machine answered ${response.status}: ${(await response.text()).slice(0, 300)}`);
  }
  let report: Record<string, unknown> | null = null;
  for await (const file of readTar(response.body)) {
    if (report === null) {
      if (file.name !== "report.json") throw new MachineError("the machine's answer holds no report first");
      report = JSON.parse(await new Response(file.body).text()) as Record<string, unknown>;
    } else if (file.name.startsWith("out/")) {
      await keep(file.name.slice("out/".length), file.bytes, file.body, report);
    } else if (piece && file.name.startsWith("pieces/")) {
      await piece(file.name, file.bytes, file.body, report);
    }
  }
  if (report === null) throw new MachineError("the machine's answer was empty");
  return report;
}

/** The machine answered other than its runner answers. */
export class MachineError extends Error {}

/** A model's report as the runner gives it. */
interface ModelReport {
  model: string;
  ok: boolean;
  state: string;
  line: string;
  summary: unknown;
  delta: string | null;
  xbf: string | null;
  files: string[];
  sources: string[];
  /** The one line a model's report adds: its own document was written outside the project, and not kept. */
  notice: string | null;
  error: unknown;
}

interface RunReport {
  exit: number | null;
  seconds: number;
  warm: boolean;
  models: ModelReport[];
  outputs: { name: string; kind: string; bytes: number; sha256: string }[];
  left_out: { name: string; reason: string }[];
  stdout: string;
  stderr: string;
  error: BuildError | null;
  missing: string[];
  /** What a page reads of each .xbf it kept, where the request asked (`builder/runner.py`). */
  pieces?: unknown;
}

/** A run that was stopped (past its cap, cancelled) or wrote too much: nothing it wrote is kept. A module that
 * raised keeps what it wrote before. */
const KEEPS_NOTHING = new Set(["timeout", "cancelled", "too_large"]);

/** Runs `job` on `machine`: places the module, its inputs and what its last build wrote; commits each document the
 * run wrote or changed as its file's next revision (none where the account would keep more than its stored bytes, or
 * the run was stopped); answers the build's result. `answered` is told once the machine's answer has begun. */
export async function runBuild(env: Env, machine: Machine, job: BuildJob, answered: () => void): Promise<BuildResult> {
  const storage = new HostedStorage(env, job.origin);
  const placed: Placed[] = [];
  const module = await storage.file(job.account, job.name);
  const moduleEntry = module && await documentEntry(storage, job.account, module.id, job.revision);
  if (!module || !moduleEntry) {
    return endedEarly(job, "failed", { reason: "failed", message: `${job.name} is not in your account any longer` });
  }
  placed.push({ name: module.name, entry: moduleEntry, holder: job.account });
  for (const name of job.inputs) {
    const row = await storage.file(job.account, name);
    const entry = row && await documentEntry(storage, job.account, row.id);
    if (!row || !entry) {
      return endedEarly(job, "failed", { reason: "failed", message: `${name} is not in your account any longer` });
    }
    placed.push({ name: row.name, entry, holder: job.account });
  }
  // What the module's last build wrote, so a model whose key holds takes its .xbf (as locally).
  const { results: made } = await env.DB.prepare(
    "SELECT id, name, revision FROM files WHERE account = ?1 AND made_by_module = ?2 AND kind != 'py' ORDER BY name",
  ).bind(job.account, module.name).all<{ id: string; name: string; revision: number }>();
  for (const row of made) {
    if (placed.some((file) => file.name === row.name)) continue;
    const entry = await documentEntry(storage, job.account, row.id);
    if (entry) placed.push({ name: row.name, entry, holder: job.account });
  }

  // The pieces a page reads, asked for where the Worker serves a page and the account has room for them: the meshes
  // this module's documents' last revisions hold as its machine meshes (PIECES_MOST of them at most), whatever module
  // they were made beside, which it names and need not make again; and no more bytes of members than the account's
  // stored bytes have left, MAX_PIECES_BYTES at most.
  const limits = limitsOf(env);
  let producer = await pageModule(env);
  const room = producer ? Math.min(limits.pieceBytes, limits.storedBytes - await storage.storedBytes(job.account)) : 0;
  if (room <= 0) producer = null;
  const before = new Map<string, ManifestFile>();
  if (producer) {
    for (const row of made) {
      if (kindOf(row.name) !== "xbf" || before.size >= PIECES_MOST) continue;
      const index = await storage.readPieces(job.account, row.id, row.revision);
      if (index?.mesher !== MESHER) continue;
      for (const [id, entry] of Object.entries(index.pieces.mesh ?? {})) {
        // One an index kept under other bounds (an earlier release's) is not named: the new index would not keep it.
        if (before.size < PIECES_MOST && heldable(id, entry)) before.set(id, entry);
      }
    }
  }

  const written = new Map<string, ManifestFile>();
  const pieces = new Pieces(storage, job.account, producer, before, room);
  const report = await exchange(machine, "/run", request(storage, {
    module: module.name, seconds: job.seconds, max_bytes: limits.commitBytes,
    ...(producer ? { pieces: { held: [...before.keys()].sort(), max_bytes: room } } : {}),
  }, placed), async (name, bytes, body, said) => {
    if (KEEPS_NOTHING.has((said as unknown as RunReport).error?.reason ?? "")) {
      await body.cancel();
      return;
    }
    const packed = await packFile(storage, job.account, body, limits.commitBytes);
    if ("problem" in packed || packed.entry.bytes !== bytes) throw new MachineError(`the machine sent ${name} short`);
    written.set(name, packed.entry);
  }, answered, async (entry, bytes, body, said) => {
    const reported = said as unknown as RunReport;
    if (KEEPS_NOTHING.has(reported.error?.reason ?? "")) {
      await body.cancel();
      return;
    }
    pieces.said(reported.pieces);
    await pieces.take(entry, bytes, body);
  }) as unknown as RunReport;
  // A report whose pieces are all held sent no member: it is read here.
  if (!KEEPS_NOTHING.has(report.error?.reason ?? "")) pieces.said(report.pieces);
  await pieces.close();

  const result: BuildResult = {
    build: job.id, state: report.error ? "failed" : "done", name: module.name, revision: job.revision,
    seconds: report.seconds, warm: report.warm, exit: report.exit, models: [], files: [],
    left_out: [...report.left_out], stdout: report.stdout, stderr: report.stderr, error: report.error,
  };
  if (report.error?.reason === "cancelled") result.state = "cancelled";

  // The account's own files a failed run read without naming them as inputs.
  if (report.error && report.missing?.length) {
    const held = [];
    for (const name of report.missing) if (await storage.file(job.account, name)) held.push(name);
    if (held.length) {
      result.error = { ...report.error, message: `${report.error.message}; ${held.map((name) => `${name} is in your `
        + "account: name it in inputs").join("; ")}` };
    }
  }

  // The documents, committed together or not at all: past the stored bytes, none.
  const outputs = [...written.entries()].filter(([name]) => {
    if ("problem" in named(name)) {
      result.left_out.push({ name, reason: "name" });
      return false;
    }
    return true;
  });
  const byName = new Map(placed.map((file) => [file.name, file.entry]));
  const manifests = outputs.map(([name, entry]) => [name, manifestOf(name, entry, report.models, module.name, byName)] as const);
  const packs = new Set<string>();
  for (const [, manifest] of manifests) {
    for (const map of [manifest.files, manifest.source ?? {}]) for (const file of Object.values(map)) {
      for (const [pack] of file.at) packs.add(pack);
    }
  }
  if (manifests.length) {
    const after = await storage.storedAfter(job.account, [...packs]);
    if (after > limits.storedBytes) {
      result.state = "failed";
      result.error = { reason: "quota_exceeded", message: `this account would keep ${after} bytes, past its `
        + `${limits.storedBytes}: nothing the build wrote was kept; delete files you no longer need` };
      manifests.length = 0;
    }
  }
  const committed = new Map<string, { id: string; revision: number; link: string | null; kind: string }>();
  for (const [name, manifest] of manifests) {
    const done = await storage.commit(job.account, name, manifest, null, { build: job.id, module: module.name },
                                      pieces.of(name, manifest.files[name].sha256));
    if (done.ok) {
      committed.set(name, done.entry as { id: string; revision: number; link: string | null; kind: string });
      result.files.push({ name: done.entry.name, kind: done.entry.kind, revision: done.entry.revision,
                          link: done.entry.link! });
    } else {
      result.left_out.push({ name, reason: done.reason });
    }
  }

  // Each model, with its document: the revision this build committed, or the one it took as it was.
  for (const model of report.models) {
    let document = null;
    if (model.xbf) {
      const found = committed.get(model.xbf) ?? await storage.file(job.account, model.xbf).then(
        (row) => row && { id: row.id, revision: row.revision, link: `${job.origin}/p/${row.id}`, kind: row.kind });
      if (found) document = { name: model.xbf, revision: found.revision, link: found.link };
    }
    const { xbf: _xbf, files: _files, sources: _sources, ...said } = model;
    result.models.push({ ...said, document });
  }
  return result;
}

/** What makes the meshes of the pieces the Worker keeps, as the machine's image names it (cad's
 * `kept.mesher_folder("native")`, which `scripts/generated/regenerate.py` writes in the builder's
 * `pieces.generated.json` and the image carries): what decides their bytes, which changes with cad's meshing, not with
 * the page's module. */
export const MESHER: string = makers.mesher;
/** What makes the structures of the pieces the Worker keeps, named alike (cad's `kept.structurer_folder()`): what
 * decides their bytes (`mesh_format.STRUCTURE`, the OCCT release and the tessellation), which the page's module makes
 * alike, so a page of a later deploy reads the structures kept beside an earlier one's while the two are the same. */
export const STRUCTURER: string = makers.structurer;

/** The SHA-256 of the module the Worker's page reads documents with (its view core's `libcad/manifest.json`), which
 * the pieces it keeps must be made for; null where it serves none. Kept for the isolate once found. */
const modules = new WeakMap<object, Promise<string | null>>();
let unserved = false;
export function pageModule(env: Env): Promise<string | null> {
  let found = modules.get(env.ASSETS);
  if (!found) {
    found = (async () => {
      const answer = await env.ASSETS.fetch(new Request(new URL("/libcad/manifest.json", env.ORIGIN)));
      if (!answer.ok) {
        await answer.body?.cancel();
        // Said once an isolate: without it, no build's pieces are asked for and every read of them is refused.
        if (!unserved) console.warn(`builds keep none of the artifacts the viewer needs to draw the document: /libcad/manifest.json answered ${answer.status}`);
        unserved = true;
        return null;
      }
      const named = (await answer.json<{ module?: { sha256?: unknown } }>())?.module?.sha256;
      return typeof named === "string" && /^[0-9a-f]{64}$/.test(named) ? named : null;
    })().catch(() => null);
    modules.set(env.ASSETS, found);
    void found.then((module) => { if (!module) modules.delete(env.ASSETS); });
  }
  return found;
}

// A piece's member as the machine makes it (`cad._internal.pieces.joinable`): a gzip header of no name, time or
// flags, and a deflate stream that ends on a byte, then an empty last block, before its 8-byte trailer.
const MEMBER_HEADER = [0x1f, 0x8b, 0x08, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xff];
const MEMBER_END = [0x00, 0x00, 0xff, 0xff, 0x03, 0x00];

/** One piece as the runner's report says it. */
interface SaidPiece {
  kind: keyof typeof PIECE_KINDS;
  id: string;
  held?: true;
  entry?: string;
  bytes?: number;
  sha256?: string;
  stored?: number;
}

/** The pieces a build's machine sent, as its answer comes: each member said by the report, its meshes and structures
 * made as the Worker's own machine makes them (`MESHER`, `STRUCTURER`), packed as it is into the
 * account's packs back to back (`PACK_BYTES` each, a member across two where it falls so), never inflated or compressed
 * again; a document's index once its file is committed. A piece the report does not say, or whose member is not as
 * said, is not kept, and with it nothing of its document: the page derives what it lacks. */
class Pieces {
  /** Each sent piece's place, by its entry: its document, kind, id and what the report says of it. */
  private readonly entries = new Map<string, { document: string; piece: SaidPiece }>();
  /** Each document's report: its file's SHA-256, its pieces as kept so far, and whether one went wrong. */
  private readonly documents = new Map<string, { sha256: string; kept: Map<string, [string, ManifestFile]>;
                                                 broken: boolean }>();
  private reported = false;
  /** The bytes of members packed so far. */
  private packed = 0;
  private pack = new Uint8Array(PACK_BYTES);
  private used = 0;
  /** The ranges of the open pack that its members wait for, filled with its id when it closes. */
  private waiting: [string, number, number][] = [];

  constructor(private readonly storage: HostedStorage, private readonly account: string,
              private readonly producer: string | null, private readonly before: Map<string, ManifestFile>,
              private readonly most: number) {}

  /** The report's `pieces`, read once: the documents, in order, as long as their members
   * come to `most` bytes at most together; past it, a document has none, as one of more than PIECES_MOST pieces, or
   * one a piece of which is not as a piece is said. A piece past its kind's most is left out alone (the page derives
   * it). */
  said(given: unknown): void {
    if (this.reported) return;
    this.reported = true;
    if (!this.producer || !isRecord(given) || given.mesher !== MESHER || !Array.isArray(given.documents)) return;
    // An image whose library makes other structures than the Worker's page reads: its meshes alone.
    const structures = given.structurer === STRUCTURER;
    let stored = 0;
    for (const document of given.documents) {
      if (!isRecord(document) || typeof document.name !== "string" || typeof document.sha256 !== "string"
          || kindOf(document.name) !== "xbf" || this.documents.has(document.name) || !Array.isArray(document.pieces)) {
        continue;
      }
      const listed = document.pieces.filter(saidPiece);
      if (listed.length !== document.pieces.length || listed.length > PIECES_MOST) continue;
      const pieces = listed.filter((piece) => (structures || piece.kind !== "structure")
        && (piece.held || piece.bytes! <= PIECE_KINDS[piece.kind]));
      const bytes = pieces.reduce((sum, piece) => sum + (piece.stored ?? 0), 0);
      if (stored + bytes > this.most) continue;
      stored += bytes;
      const kept = new Map<string, [string, ManifestFile]>();
      this.documents.set(document.name, { sha256: document.sha256, kept, broken: false });
      for (const piece of pieces) {
        if (piece.held) {
          const entry = piece.kind === "mesh" ? this.before.get(piece.id) : undefined;
          if (entry) kept.set(`${piece.kind}\n${piece.id}`, [piece.kind, entry]);
        } else if (!this.entries.has(piece.entry!)) {
          this.entries.set(piece.entry!, { document: document.name, piece });
        }
      }
    }
  }

  /** A piece's member, at `entry`: packed where the report said it, `bytes` long and of a member's form, once (an
   * entry sent again is none's), the members packed `most` bytes at most together. */
  async take(entry: string, bytes: number, body: ReadableStream<Uint8Array>): Promise<void> {
    const place = this.entries.get(entry);
    this.entries.delete(entry);
    const document = place && this.documents.get(place.document);
    if (!place || !document || document.broken || bytes !== place.piece.stored || this.packed + bytes > this.most) {
      if (document) document.broken = true;
      await body.cancel();
      return;
    }
    this.packed += bytes;
    const start: number[] = [];
    let end: number[] = [];
    const ranges: [string, number, number][] = [];
    let open: [string, number, number] | null = null;
    for await (const chunk of body as unknown as AsyncIterable<Uint8Array>) {
      for (const byte of chunk.subarray(0, Math.max(0, MEMBER_HEADER.length - start.length))) start.push(byte);
      end = [...end, ...chunk.subarray(Math.max(0, chunk.byteLength - 14))].slice(-14);
      for (let from = 0; from < chunk.byteLength;) {
        if (!open) {
          open = ["", this.used, 0];
          ranges.push(open);
          this.waiting.push(open);
        }
        const taken = Math.min(chunk.byteLength - from, PACK_BYTES - this.used);
        this.pack.set(chunk.subarray(from, from + taken), this.used);
        this.used += taken;
        open[2] += taken;
        from += taken;
        if (this.used === PACK_BYTES) {
          await this.closePack();
          open = null;
        }
      }
    }
    const size = end.length === 14 ? (end[10] | end[11] << 8 | end[12] << 16 | end[13] << 24) >>> 0 : -1;
    const formed = start.every((byte, at) => byte === MEMBER_HEADER[at]) && start.length === MEMBER_HEADER.length
      && MEMBER_END.every((byte, at) => end[at] === byte) && size === (place.piece.bytes! % 2 ** 32);
    if (!formed) {
      document.broken = true;
      return;
    }
    document.kept.set(`${place.piece.kind}\n${place.piece.id}`, [place.piece.kind,
      { sha256: place.piece.sha256!, bytes: place.piece.bytes!, at: ranges }]);
  }

  /** The last pack, closed. */
  async close(): Promise<void> {
    if (this.used) await this.closePack();
  }

  /** The pieces' index of the document committed at `name`, of the file whose SHA-256 is `sha256`: undefined where
   * the build sent none of it, or one went wrong. */
  of(name: string, sha256: string): PiecesIndex | undefined {
    const document = this.documents.get(name);
    if (!this.producer || !document || document.broken || document.sha256 !== sha256 || !document.kept.size) {
      return undefined;
    }
    // Of no prototype: a piece's id is any name, `__proto__` too.
    const pieces: PiecesIndex["pieces"] = Object.create(null);
    for (const [key, [kind, entry]] of document.kept) {
      (pieces[kind as keyof typeof PIECE_KINDS] ??= Object.create(null))[key.slice(kind.length + 1)] = entry;
    }
    return { format: PIECES_FORMAT, structurer: STRUCTURER, mesher: MESHER, document: sha256, pieces };
  }

  private async closePack(): Promise<void> {
    const data = this.pack.slice(0, this.used).buffer;
    const id = await sha256Hex(data);
    await this.storage.putPack(this.account, id, data, this.used);
    for (const range of this.waiting) range[0] = id;
    this.waiting = [];
    this.pack = new Uint8Array(PACK_BYTES);
    this.used = 0;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Whether `value` is a piece as the runner says one: of a kind a page reads, by a name it asks for, held or sent at
 * an entry, its member as long as one of its bytes may be (`MEMBER_LEAST` to `memberMost`). */
function saidPiece(value: unknown): value is SaidPiece {
  if (!isRecord(value) || typeof value.kind !== "string" || !Object.hasOwn(PIECE_KINDS, value.kind)
      || typeof value.id !== "string" || !value.id || [...value.id].length > PIECE_ID_LENGTH) {
    return false;
  }
  if (value.held === true) return true;
  return typeof value.entry === "string" && value.entry.startsWith("pieces/")
    && Number.isSafeInteger(value.bytes) && (value.bytes as number) >= 0
    && typeof value.sha256 === "string" && /^[0-9a-f]{64}$/.test(value.sha256)
    && Number.isSafeInteger(value.stored) && (value.stored as number) >= MEMBER_LEAST
    && (value.stored as number) <= memberMost(value.bytes as number);
}

/** A document's manifest as a build commits it: the file at its name; beside a model's .xbf, its source, the module
 * and each file its build record names that was placed, each at its name. */
function manifestOf(name: string, entry: ManifestFile, models: ModelReport[], module: string,
                    placed: Map<string, ManifestFile>): Manifest {
  const kind = kindOf(name)!;
  const base = name.split("/").at(-1)!;
  const manifest: Manifest = {
    format: FORMAT,
    name: [...(kind === "xbf" ? base.slice(0, -".xbf".length) : base)].slice(0, 200).join(""),
    document: { kind: DOCUMENT_KINDS[kind], name: base, file: name },
    files: { [name]: entry },
  };
  if (kind === "xbf") {
    const source: Record<string, ManifestFile> = { [module]: placed.get(module)! };
    for (const model of models) {
      if (model.xbf !== name) continue;
      for (const path of model.sources) {
        const found = placed.get(path);
        if (found && path !== name) source[path] = found;
      }
    }
    manifest.source = source;
  }
  return manifest;
}

/** Runs a read on `machine`: places its document, runs the command, and keeps what it wrote as the job says. */
export async function runRead(env: Env, machine: Machine, job: ReadJob, answered: () => void): Promise<ReadResult> {
  const storage = new HostedStorage(env, env.ORIGIN);
  const placed: Placed[] = [];
  if (job.place) {
    const entry = await documentEntry(storage, job.place.owner, job.place.file, job.place.revision);
    if (!entry) {
      return { exit: null, seconds: 0, stdout: "", stderr: "", json: null, files: [],
               error: { reason: "failed", message: "the document is not there any longer" } };
    }
    placed.push({ name: job.place.as, entry, holder: job.place.owner });
  }
  const limits = limitsOf(env);
  const files: ReadResult["files"] = [];
  const report = await exchange(machine, "/verb", request(storage, {
    argv: job.argv, seconds: job.seconds, max_bytes: limits.commitBytes,
  }, placed), async (name, bytes, body) => {
    if ("inline" in job.keep) {
      if (files.length >= job.keep.inline.files || bytes > job.keep.inline.bytes) {
        await body.cancel();
        return;
      }
      const data = new Uint8Array(await new Response(body).arrayBuffer());
      files.push({ name, bytes, sha256: hex(new Uint8Array(await crypto.subtle.digest("SHA-256", data))), data });
      return;
    }
    // An export: its one file, kept in R2 for a day, named in the exports' table.
    const target = job.keep.export;
    if (files.length || !name.endsWith(`.${target.format}`)) {
      await body.cancel();
      return;
    }
    const digest = new crypto.DigestStream("SHA-256");
    const [toBucket, toDigest] = body.tee();
    const hashing = toDigest.pipeTo(digest);
    const sized = new FixedLengthStream(bytes);
    const copying = toBucket.pipeTo(sized.writable);
    await env.FILES.put(`x/${target.id}/${target.name}`, sized.readable, {
      httpMetadata: { contentType: "application/octet-stream" },
    });
    await Promise.all([copying, hashing]);
    const sha256 = hex(new Uint8Array(await digest.digest));
    await env.DB.prepare("INSERT INTO exports (id, account, name, format, bytes, sha256, created) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)")
      .bind(target.id, job.account, target.name, target.format, bytes, sha256, new Date().toISOString()).run();
    files.push({ name, bytes, sha256 });
  }, answered);
  return {
    exit: report.exit as number | null, seconds: report.seconds as number, stdout: report.stdout as string,
    stderr: report.stderr as string, json: report.json, files, error: report.error as BuildError | null,
  };
}

/** Whether a mesh of an earlier revision's index may be named held in a new one: of the bounds an index is kept under
 * now (`checkPieces`), its id's length, its bytes within its kind's most, its member as long as one of them may be. */
function heldable(id: string, entry: ManifestFile): boolean {
  const stored = entry.at.reduce((sum, [, , length]) => sum + length, 0);
  return id.length > 0 && [...id].length <= PIECE_ID_LENGTH && entry.bytes <= PIECE_KINDS.mesh
    && stored >= MEMBER_LEAST && stored <= memberMost(entry.bytes);
}
