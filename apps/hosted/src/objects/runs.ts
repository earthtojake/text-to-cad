/** What a run on the machine sends and keeps: the files a build or a read places, as the runner's request tar; and
 * from its answer, a build's outputs committed as revisions of the account's files and its result, or a read's
 * files. The account's object runs these one at a time (`account.ts`). */

import { DOCUMENT_KINDS, FORMAT } from "../api/manifest";
import { kindOf, named } from "../api/names";
import { packFile } from "../api/uploads";
import { contentOf } from "../api/zip";
import type { Env } from "../env";
import { hex } from "../ids";
import { HostedStorage, limitsOf, type Manifest, type ManifestFile } from "../storage";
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

/** The machine's answer to `path`: its report, and each file it sent, as `keep` takes it (in order). A machine that
 * answers anything else throws. */
async function exchange(machine: Machine, path: string, body: ReadableStream<Uint8Array>,
                        keep: (name: string, bytes: number, body: ReadableStream<Uint8Array>,
                               report: Record<string, unknown>) => Promise<void>,
                        answered: (response: Response) => void): Promise<Record<string, unknown>> {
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
    "SELECT id, name FROM files WHERE account = ?1 AND made_by_module = ?2 AND kind != 'py' ORDER BY name",
  ).bind(job.account, module.name).all<{ id: string; name: string }>();
  for (const row of made) {
    if (placed.some((file) => file.name === row.name)) continue;
    const entry = await documentEntry(storage, job.account, row.id);
    if (entry) placed.push({ name: row.name, entry, holder: job.account });
  }

  const limits = limitsOf(env);
  const written = new Map<string, ManifestFile>();
  const report = await exchange(machine, "/run", request(storage, {
    module: module.name, seconds: job.seconds, max_bytes: limits.commitBytes,
  }, placed), async (name, bytes, body, said) => {
    if (KEEPS_NOTHING.has((said as unknown as RunReport).error?.reason ?? "")) {
      await body.cancel();
      return;
    }
    const packed = await packFile(storage, job.account, body, limits.commitBytes);
    if ("problem" in packed || packed.entry.bytes !== bytes) throw new MachineError(`the machine sent ${name} short`);
    written.set(name, packed.entry);
  }, answered) as unknown as RunReport;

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
    const done = await storage.commit(job.account, name, manifest, null, { build: job.id, module: module.name });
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
