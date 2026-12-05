/** Builds: one run of one module on the account's machine, code in, documents out (`/v1/builds`). The Worker checks
 * the build and commits its code; the account's object queues it, runs it and keeps its state in D1's `builds`. */

import type { Env } from "../env";
import { json, readAtMost, refuse } from "../http";
import { newId } from "../ids";
import { machineLimits, type Refused, type Submitted } from "../objects/account";
import type { BuildJob, BuildResult, ReadJob, ReadResult } from "../objects/runs";
import { limitsOf } from "../storage";
import type { Context } from "../worker";
import { accountOf, committed, storageOf } from "./common";
import { named } from "./names";
import { oneFile, packFile } from "./uploads";

/** The longest module's code, in characters. */
export const MAX_CODE = 1_000_000;
/** The most inputs a build names. */
export const MAX_INPUTS = 64;
/** The longest wait a call holds, in seconds. */
export const MAX_WAIT = 200;
/** The most builds the list answers. */
const LIST = 50;

interface BuildRow {
  id: string;
  account: string;
  name: string;
  revision: number | null;
  state: BuildResult["state"];
  created: string;
  started: string | null;
  ended: string | null;
  seconds: number | null;
  result: string | null;
}

/** What the Worker asks of an account's object (`src/objects/account.ts`), over RPC. */
export interface AccountCalls {
  submit(job: BuildJob): Promise<Submitted>;
  read(job: ReadJob): Promise<ReadResult | Refused>;
  wait(id: string, seconds: number): Promise<void>;
  cancel(id: string): Promise<boolean>;
  usage(account?: string): Promise<{ month: string; used: number; limit: number }>;
}

/** The account's object. */
export function accountObject(env: Env, account: string): AccountCalls {
  return env.ACCOUNT.get(env.ACCOUNT.idFromName(account)) as unknown as AccountCalls;
}

/** `fn` once more where it throws (a call to the object can be lost: "Network connection lost"). */
export async function once<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch {
    return fn();
  }
}

/** A refusal of the object's as the API answers it. */
export function refusedAnswer(refused: Refused): Response {
  if (refused.refused === "busy") {
    return refuse("busy", `This account's machine has ${refused.waiting} runs waiting, the most it holds: wait for one `
      + "to end.", {}, { "Retry-After": "30" });
  }
  return refuse("quota_exceeded", `This account's machine was awake ${refused.used} s this month, its `
    + `${refused.limit}: builds and reads wait for next month.`, { used: refused.used, limit: refused.limit });
}

/** `?wait=S`: 0 to 200 seconds, 0 where none is given; null for anything else. */
export function waitOf(url: URL): number | null {
  const text = url.searchParams.get("wait");
  if (text === null || text === "") return 0;
  const seconds = Number(text);
  return Number.isFinite(seconds) && seconds >= 0 && seconds <= MAX_WAIT ? seconds : null;
}

/** A build's answer: its result once it ended, else its state so far. */
function resultOf(row: BuildRow): BuildResult {
  if (row.result) return JSON.parse(row.result) as BuildResult;
  return { build: row.id, state: row.state, name: row.name, revision: row.revision, seconds: null, warm: null, exit: null,
           models: [], files: [], left_out: [], stdout: "", stderr: "", error: null };
}

function rowOf(env: Env, account: string, id: string): Promise<BuildRow | null> {
  return env.DB.prepare("SELECT * FROM builds WHERE id = ?1 AND account = ?2").bind(id, account).first<BuildRow>();
}

const ENDED = new Set(["done", "failed", "cancelled"]);

/** `POST /v1/builds?wait=S {"name", "code"?, "inputs"?}`: `202 {"build", "state"}`, or `200` its result where it
 * ends within S seconds. */
export async function startBuild(context: Context): Promise<Response> {
  const { env, request, url } = context;
  const account = accountOf(context);
  const wait = waitOf(url);
  if (wait === null) return refuse("bad_request", `wait is 0 to ${MAX_WAIT} seconds.`);
  const { success } = await env.LIMIT_BUILDS.limit({ key: account });
  if (!success) return refuse("rate_limited", "Too many builds this minute. Wait a minute.", {}, { "Retry-After": "60" });
  const raw = await readAtMost(request, 4 * MAX_CODE + 65536, 4 * MAX_CODE + 65536);
  let body: { name?: unknown; code?: unknown; inputs?: unknown } | null = null;
  try {
    body = raw ? JSON.parse(new TextDecoder("utf-8", { fatal: true, ignoreBOM: false }).decode(raw)) : null;
  } catch {
    body = null;
  }
  const shape = 'The body is {"name": "<the module\'s name, a .py>", "code"?: "<its code>", "inputs"?: ["<a file\'s name>"]}.';
  if (!body || typeof body !== "object" || typeof body.name !== "string") return refuse("bad_request", shape);
  const given = named(body.name);
  if ("problem" in given) return refuse("bad_request", given.problem);
  if (given.kind !== "py") return refuse("bad_request", `A build runs a module, a .py: ${given.name} is not one.`);
  if (body.code !== undefined && (typeof body.code !== "string" || [...body.code].length > MAX_CODE)) {
    return refuse("bad_request", `code is the module's text, ${MAX_CODE} characters at most.`);
  }
  const inputs = body.inputs ?? [];
  if (!Array.isArray(inputs) || inputs.length > MAX_INPUTS || !inputs.every((input) => typeof input === "string")) {
    return refuse("bad_request", `inputs is a list of your files' names, ${MAX_INPUTS} at most.`);
  }

  const storage = storageOf(context);
  const names: string[] = [];
  let bytes = 0;
  for (const input of inputs as string[]) {
    const name = named(input);
    if ("problem" in name) return refuse("bad_request", `${JSON.stringify(input)}: ${name.problem}`);
    if (name.kind === "py") {
      return refuse("bad_request", `${name.name} is a module: a build runs one module, so put its code in ${given.name}.`);
    }
    const row = await storage.file(account, name.name);
    if (!row) return refuse("not_found", `This account has no file ${JSON.stringify(name.name)}: push it first.`);
    if (!names.includes(row.name)) names.push(row.name);
    bytes += row.bytes;
  }
  const limits = limitsOf(env);
  if (bytes > limits.commitBytes) {
    return refuse("too_large", `The inputs hold ${bytes} bytes; a build reads ${limits.commitBytes} at most.`);
  }

  // The code, committed as the module's next revision first; with none, its current revision runs.
  let module = await storage.file(account, given.name);
  if (typeof body.code === "string") {
    const code = new TextEncoder().encode(body.code);
    const packed = await packFile(storage, account, new Blob([code]).stream(), limits.commitBytes);
    if ("problem" in packed) return refuse(packed.problem, packed.hint);
    const done = await storage.commit(account, given.name, oneFile(given.name, "py", packed.entry), null);
    if (!done.ok) return committed(done);
    module = await storage.file(account, given.name);
  }
  if (!module) {
    return refuse("not_found", `This account has no module ${JSON.stringify(given.name)}: send its code.`);
  }

  const job: BuildJob = {
    kind: "build", id: newId(), account, origin: url.origin, name: module.name, revision: module.revision,
    inputs: names, seconds: machineLimits(env).buildSeconds,
  };
  const object = accountObject(env, account);
  // A submit whose answer was lost is sent again with the same id; the object drops a second one it holds.
  const submitted: Submitted = await once(() => object.submit(job));
  if ("refused" in submitted) return refusedAnswer(submitted);
  return answerAfter(context, job.id, wait, submitted.state);
}

/** The build's result where it ends within `wait` seconds (`200`), else `202 {"build", "state"}`. */
async function answerAfter(context: Context, id: string, wait: number, state: string): Promise<Response> {
  const { env } = context;
  const account = accountOf(context);
  if (wait > 0) await once(() => accountObject(env, account).wait(id, wait));
  const row = await rowOf(env, account, id);
  if (row && ENDED.has(row.state)) return json(200, resultOf(row));
  return json(202, { build: id, state: row?.state ?? state });
}

/** `GET /v1/builds/<id>?wait=S`: the build's result, or its state so far where it has not ended within S seconds. */
export async function getBuild(context: Context): Promise<Response> {
  const { env, url, params } = context;
  const account = accountOf(context);
  const wait = waitOf(url);
  if (wait === null) return refuse("bad_request", `wait is 0 to ${MAX_WAIT} seconds.`);
  let row = await rowOf(env, account, params.id);
  if (!row) return refuse("not_found", "This account has no build of this id.");
  if (!ENDED.has(row.state) && wait > 0) {
    await once(() => accountObject(env, account).wait(row!.id, wait));
    row = (await rowOf(env, account, params.id))!;
  }
  return json(200, resultOf(row));
}

/** `DELETE /v1/builds/<id>`: `202`, the run stopped (its result says `cancelled`); `409` for one that has ended. */
export async function cancelBuild(context: Context): Promise<Response> {
  const { env, params } = context;
  const account = accountOf(context);
  const row = await rowOf(env, account, params.id);
  if (!row) return refuse("not_found", "This account has no build of this id.");
  if (ENDED.has(row.state)) return refuse("conflict", `This build has ended (${row.state}).`);
  await once(() => accountObject(env, account).cancel(row.id));
  return json(202, { build: row.id, state: "cancelled" });
}

/** `GET /v1/builds?limit=`: the account's builds, the newest first, 50 at most. */
export async function listBuilds(context: Context): Promise<Response> {
  const { env, url } = context;
  const text = url.searchParams.get("limit");
  const limit = text === null || text === "" ? LIST : Number(text);
  if (!Number.isInteger(limit) || limit < 1 || limit > LIST) return refuse("bad_request", `limit is 1 to ${LIST}.`);
  const { results } = await env.DB.prepare(
    "SELECT id, name, state, started, seconds FROM builds WHERE account = ?1 ORDER BY created DESC, id LIMIT ?2",
  ).bind(accountOf(context), limit).all<{ id: string; name: string; state: string; started: string | null; seconds: number | null }>();
  return json(200, { builds: results.map((row) => ({ build: row.id, name: row.name, state: row.state,
                                                     started: row.started, seconds: row.seconds })) });
}
