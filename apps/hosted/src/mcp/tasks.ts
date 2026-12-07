/** `cad_build`, and long builds: the 200 s answer, and MCP tasks (the 2025-11-25 tasks utility).
 *
 * - Called with no `task`, `cad_build` waits for its build's end up to 200 s (below the 240 s some hosts cut a call
 *   at). A build still running then answers `{"build", "state"}` and says to call `cad_build {"build": "<id>"}`,
 *   which waits up to 200 s more. No build runs past its 300 s cap, however it was called.
 * - Called with `task`, it answers `CreateTaskResult` at once: the task is the build, its id the build's. `tasks/get`
 *   reads the build's row in D1 (`queued` and `running` are `working`; `done`, `completed`; `failed`, `failed`;
 *   `cancelled`, `cancelled`); `tasks/result` waits for its end, held by the account's object, and answers the tool's
 *   result; `tasks/cancel` is `DELETE /v1/builds/<id>`; `tasks/list` is `GET /v1/builds`.
 *
 * The server keeps nothing of its own: a task is a build, read again at each ask. */

import { cancelBuild, getBuild, MAX_WAIT, startBuild } from "../api/builds";
import type { BuildResult } from "../objects/runs";
import { answered, INVALID_PARAMS, outcome, refused, routed, RpcError, type McpCall, type Structured, type ToolResult }
  from "./calls";
import { whoOpens } from "./views";

/** How long a call waits for a build's end, in seconds; a test shortens it. */
export const waiting = { seconds: MAX_WAIT };
/** How often a client is asked to poll a task, and how long one is kept (a build's row stays longer). */
export const POLL_MS = 2000;
export const TASK_TTL_MS = 60 * 60 * 1000;
/** The key of a result's `_meta` that names the task it is the result of. */
export const RELATED_TASK = "io.modelcontextprotocol/related-task";

const ENDED = new Set(["done", "failed", "cancelled"]);

/** A task as MCP says it. */
export interface Task {
  taskId: string;
  status: "working" | "completed" | "failed" | "cancelled";
  ttl: number;
  createdAt: string;
  lastUpdatedAt: string;
  pollInterval: number;
  statusMessage?: string;
}

interface BuildRow {
  id: string;
  state: BuildResult["state"];
  created: string;
  started: string | null;
  ended: string | null;
  result: string | null;
}

const STATUS: Record<BuildResult["state"], Task["status"]> = {
  queued: "working", running: "working", done: "completed", failed: "failed", cancelled: "cancelled",
};

function taskOf(row: BuildRow): Task {
  const task: Task = {
    taskId: row.id, status: STATUS[row.state], ttl: TASK_TTL_MS, createdAt: row.created,
    lastUpdatedAt: row.ended ?? row.started ?? row.created, pollInterval: POLL_MS,
  };
  if (row.state === "queued" || row.state === "running") task.statusMessage = row.state;
  if (row.state === "failed" && row.result) {
    const error = (JSON.parse(row.result) as BuildResult).error;
    if (error) task.statusMessage = `${error.reason}: ${error.message}`;
  }
  return task;
}

/** The caller's build of the task's id, or the error that there is none. */
async function rowOf(call: McpCall, params: Structured): Promise<BuildRow> {
  const id = params.taskId;
  const row = typeof id === "string" ? await call.env.DB.prepare(
    "SELECT id, state, created, started, ended, result FROM builds WHERE id = ?1 AND account = ?2",
  ).bind(id, call.caller.account).first<BuildRow>() : null;
  if (!row) throw new RpcError(INVALID_PARAMS, "Failed to retrieve task: Task not found");
  return row;
}

// ---- cad_build ---------------------------------------------------------------------------------------------------

/** The lines a build's result says: each model's line, then its document's link or why its file is not kept; each
 * other file it wrote, its link; what it left out; and why it failed. */
function lines(result: BuildResult): string {
  const said: string[] = [];
  const shown = new Set<string>();
  for (const model of result.models as { line?: string; document?: { name: string; link: string } | null;
                                          notice?: string | null; error?: { message?: string } | null }[]) {
    if (model.line) said.push(model.line);
    if (model.document) {
      said.push(`  ${model.document.link} (${whoOpens("document")})`);
      shown.add(model.document.name);
    }
    if (model.notice) said.push(`  ${model.notice}`);
    if (model.error?.message && !model.line?.includes(model.error.message)) said.push(`  ${model.error.message}`);
  }
  for (const file of result.files) {
    if (!shown.has(file.name)) said.push(`wrote ${file.name}: ${file.link}${file.link ? ` (${whoOpens("document")})` : ""}`);
  }
  for (const file of result.left_out) said.push(`left out ${file.name} (${file.reason})`);
  if (result.error) {
    said.push(`${result.state} (${result.error.reason}): ${result.error.message}`);
    const tail = result.stderr.trim().split("\n").slice(-20).join("\n");
    if (result.error.reason === "failed" && tail && !result.models.length) said.push(tail);
  }
  if (!said.length) said.push(`${result.state}: ${result.name} made no model`);
  return said.join("\n");
}

/** A build that ended, as the tool answers it: a failed or cancelled one is an error, as its task's status says. */
export function buildResult(result: BuildResult): ToolResult {
  const answer = answered(result as unknown as Structured, lines(result));
  if (result.state === "failed" || result.state === "cancelled") answer.isError = true;
  return answer;
}

function stillBuilding(build: string, state: string): ToolResult {
  return answered({ build, state }, `still building: call cad_build with ${JSON.stringify({ build })} to wait for it`);
}

/** A build's answer as the tool gives it: its result once it ended, else its id to wait on. */
function afterWait(body: Structured): ToolResult {
  const state = String(body.state);
  if (ENDED.has(state)) return buildResult(body as unknown as BuildResult);
  return stillBuilding(String(body.build), state);
}

/** `cad_build`: a build started, or one waited on; with `task`, its task at once. */
export async function cadBuild(call: McpCall, args: Structured, task: boolean): Promise<ToolResult | { task: Task }> {
  if (args.build !== undefined) {
    if (args.name !== undefined || args.code !== undefined || args.inputs !== undefined) {
      return refused({ error: "bad_request", hint: 'cad_build takes {"build": "<id>"} alone to wait for a build, or '
        + '{"name", "code"?, "inputs"?} to start one.' });
    }
    const id = String(args.build);
    if (task) {
      const row = await call.env.DB.prepare("SELECT id, state, created, started, ended, result FROM builds "
        + "WHERE id = ?1 AND account = ?2").bind(id, call.caller.account).first<BuildRow>();
      return row ? { task: taskOf(row) } : refused({ error: "not_found", hint: "This account has no build of this id." });
    }
    const got = await outcome(await routed(call, getBuild, "GET", `/v1/builds/${encodeURIComponent(id)}?wait=${waiting.seconds}`,
                                           undefined, { id }));
    return "refusal" in got ? got.refusal : afterWait(got.body);
  }
  if (args.name === undefined) {
    return refused({ error: "bad_request", hint: 'cad_build needs the module\'s name: {"name": "parts/bracket.py", "code": "..."}.' });
  }
  const body: Structured = { name: args.name };
  if (args.code !== undefined) body.code = args.code;
  if (args.inputs !== undefined) body.inputs = args.inputs;
  const started = await outcome(await routed(call, startBuild, "POST", `/v1/builds?wait=${task ? 0 : waiting.seconds}`, body));
  if ("refusal" in started) return started.refusal;
  if (task) return { task: taskOf(await rowOf(call, { taskId: started.body.build })) };
  return afterWait(started.body);
}

// ---- tasks/* -----------------------------------------------------------------------------------------------------

/** `tasks/get`. */
export async function getTask(call: McpCall, params: Structured): Promise<Task> {
  return taskOf(await rowOf(call, params));
}

/** `tasks/result`: the build's result once it ends, however long that is, as `cad_build` answers it. */
export async function taskResult(call: McpCall, params: Structured): Promise<ToolResult> {
  let row = await rowOf(call, params);
  while (!ENDED.has(row.state)) {
    const asked = Date.now();
    await routed(call, getBuild, "GET", `/v1/builds/${row.id}?wait=${waiting.seconds}`, undefined, { id: row.id });
    // The object holds no wait for a build it does not hold (a moment before its row says so): ask again shortly.
    if (Date.now() - asked < 1000) await new Promise((resolve) => setTimeout(resolve, 250));
    row = await rowOf(call, params);
  }
  const result = buildResult(JSON.parse(row.result!) as BuildResult);
  result._meta = { [RELATED_TASK]: { taskId: row.id } };
  return result;
}

/** `tasks/cancel`: the build stopped. One that ended cannot be. */
export async function cancelTask(call: McpCall, params: Structured): Promise<Task> {
  const row = await rowOf(call, params);
  if (ENDED.has(row.state)) {
    throw new RpcError(INVALID_PARAMS, `Cannot cancel task: already in terminal status '${STATUS[row.state]}'`);
  }
  const stopped = await routed(call, cancelBuild, "DELETE", `/v1/builds/${row.id}`, undefined, { id: row.id });
  if (stopped.status === 409) {
    const ended = await rowOf(call, params);
    throw new RpcError(INVALID_PARAMS, `Cannot cancel task: already in terminal status '${STATUS[ended.state]}'`);
  }
  // Stopped: its row says so once its machine has stopped it.
  const { statusMessage: _working, ...task } = taskOf(await rowOf(call, params));
  return { ...task, status: "cancelled", lastUpdatedAt: new Date().toISOString() };
}

/** `tasks/list`: the account's builds, the newest first, 50 at most. */
export async function listTasks(call: McpCall): Promise<{ tasks: Task[] }> {
  const { results } = await call.env.DB.prepare(
    "SELECT id, state, created, started, ended, result FROM builds WHERE account = ?1 ORDER BY created DESC, id LIMIT 50",
  ).bind(call.caller.account).all<BuildRow>();
  return { tasks: results.map(taskOf) };
}
