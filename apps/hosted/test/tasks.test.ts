import { afterEach, describe, expect, it } from "vitest";

import { MAX_WAIT } from "../src/api/builds";
import { POLL_MS, RELATED_TASK, TASK_TTL_MS, waiting } from "../src/mcp/tasks";
import { ORIGIN, pushed } from "./hosted";
import { fresh, machine, until } from "./machine";
import { ran } from "./main";
import { post, refusedAs, rpc, rpcError, text, tool, tokenOf, type Result } from "./mcp";

afterEach(() => {
  waiting.seconds = MAX_WAIT;
});

const MODEL = {
  model: "bracket.py::bracket", ok: true, state: "built", line: "built bracket.py::bracket cold in 2.76s: 1 part",
  summary: { parts: 1 }, delta: null, xbf: "bracket.xbf", files: ["bracket.xbf"], sources: ["bracket.py"], notice: null,
  error: null,
};

async function builder(scopes?: string[]) {
  const ada = await fresh();
  return { ada, token: await tokenOf(ada, scopes) };
}

/** A tool call made as a task: its `CreateTaskResult`. */
function asTask(token: string, name: string, args: Record<string, unknown>) {
  return rpc<{ task: Record<string, any> }>(token, "tools/call", { name, arguments: args, task: { ttl: 60000 } });
}

describe("cad_build", () => {
  it("waits for its build's end and answers each model's line and its link, and the result", async () => {
    const { ada, token } = await builder();
    await pushed(ada, "plate.step", [["plate.step", "plate"]]);
    await machine(ada).plan({ report: ran({ models: [MODEL] }), files: { "bracket.xbf": "the bracket's model" } });
    const built = await tool(token, "cad_build", { name: "bracket.py", code: "print('bracket')", inputs: ["plate.step"] });
    expect(built.isError).toBeUndefined();
    const result = built.structuredContent!;
    expect(result).toMatchObject({ state: "done", name: "bracket.py", revision: 1, error: null });
    const link = result.files[0].link;
    expect(link).toMatch(new RegExp(`^${ORIGIN}/p/[A-Za-z0-9_-]{22}$`));
    expect(result.models[0].document.link).toBe(link);
    expect(text(built)).toBe(`${MODEL.line}\n  ${link} (your own document: only you, signed in)`);
    const [sent] = await machine(ada).requests();
    expect(sent.files).toEqual({ "bracket.py": "print('bracket')", "plate.step": "plate" });
  });

  it("says of a model whose file was written outside the project that it is not kept", async () => {
    const { ada, token } = await builder();
    const notice = "bracket.py::bracket's file was written outside the project and is not kept: give it a path "
      + "inside the project, or none";
    await machine(ada).plan({ report: ran({ models: [{ ...MODEL, xbf: null, files: [], notice }] }) });
    const built = await tool(token, "cad_build", { name: "bracket.py", code: "print('bracket')" });
    expect(built.structuredContent).toMatchObject({ state: "done", files: [], models: [{ document: null, notice }] });
    expect(text(built)).toBe(`${MODEL.line}\n  ${notice}`);
  });

  it("answers a failed build as an error, saying why", async () => {
    const { ada, token } = await builder();
    await machine(ada).plan({ report: ran({ exit: 1, stderr: "Traceback\nValueError: no\n",
                                            error: { reason: "failed", message: "the module raised ValueError" } }) });
    const failed = await tool(token, "cad_build", { name: "a.py", code: "raise ValueError('no')" });
    expect(failed.isError).toBe(true);
    expect(failed.structuredContent).toMatchObject({ state: "failed", error: { reason: "failed" } });
    expect(text(failed)).toBe("failed (failed): the module raised ValueError\nTraceback\nValueError: no");
  });

  it("answers a build still running after its wait with its id, and waits again for {\"build\"}", async () => {
    const { ada, token } = await builder();
    waiting.seconds = 0.2;
    await machine(ada).plan({ hold: true });
    const first = await tool(token, "cad_build", { name: "a.py", code: "x" });
    expect(first.isError).toBeUndefined();
    const { build } = first.structuredContent!;
    expect(first.structuredContent).toEqual({ build, state: expect.stringMatching(/^(queued|running)$/) });
    await until(() => machine(ada).holding());
    expect(text(first)).toBe(`still building: call cad_build with {"build":"${build}"} to wait for it`);
    expect((await tool(token, "cad_build", { build })).structuredContent).toEqual({ build, state: "running" });

    await machine(ada).release({ report: ran({ models: [MODEL] }), files: { "bracket.xbf": "model" } });
    waiting.seconds = 10;
    const ended = await tool(token, "cad_build", { build });
    expect(ended.structuredContent).toMatchObject({ build, state: "done" });
    expect(text(ended)).toContain(MODEL.line);
  });

  it("is refused what a build is refused, and needs the build scope", async () => {
    const { token } = await builder();
    refusedAs(await tool(token, "cad_build", { name: "a.step", code: "x" }), "bad_request");
    refusedAs(await tool(token, "cad_build", { name: "never.py" }), "not_found");
    refusedAs(await tool(token, "cad_build", { code: "x" }), "bad_request");
    refusedAs(await tool(token, "cad_build", { build: "AAAAAAAAAAAAAAAAAAAAAA", name: "a.py" }), "bad_request");
    refusedAs(await tool(token, "cad_build", { build: "AAAAAAAAAAAAAAAAAAAAAA" }), "not_found");
    refusedAs(await tool(token, "cad_build", { name: "a.py", inputs: "plate.step" }), "bad_request");

    const reader = await builder(["cad:read"]);
    const answer = await post(reader.token, { jsonrpc: "2.0", id: 1, method: "tools/call",
                                              params: { name: "cad_build", arguments: { name: "a.py", code: "x" } } });
    expect(answer.status).toBe(403);
    const challenge = answer.headers.get("WWW-Authenticate")!;
    expect(challenge).toContain('error="insufficient_scope"');
    expect(challenge).toContain('scope="cad:read cad:build"');
    expect(challenge).toContain('resource_metadata="https://mcp.cad.fun/.well-known/oauth-protected-resource/mcp"');
    expect(await machine(reader.ada).requests()).toEqual([]);
  });
});

describe("a build as a task", () => {
  it("answers its task at once, polled by tasks/get and listed, and its result by tasks/result", async () => {
    const { ada, token } = await builder();
    await machine(ada).plan({ hold: true });
    const { task } = await asTask(token, "cad_build", { name: "bracket.py", code: "x" });
    expect(task).toEqual({ taskId: expect.any(String), status: "working", ttl: TASK_TTL_MS, pollInterval: POLL_MS,
                           createdAt: expect.any(String), lastUpdatedAt: expect.any(String),
                           statusMessage: expect.stringMatching(/^(queued|running)$/) });
    await until(() => machine(ada).holding());
    expect(await rpc(token, "tasks/get", { taskId: task.taskId })).toMatchObject({ status: "working", statusMessage: "running" });
    expect((await rpc(token, "tasks/list")).tasks.map((each: { taskId: string }) => each.taskId)).toEqual([task.taskId]);

    // The result waits for the end, which comes as it waits.
    const result = rpc<Result>(token, "tasks/result", { taskId: task.taskId });
    await machine(ada).release({ report: ran({ models: [MODEL] }), files: { "bracket.xbf": "model" } });
    const answered = await result;
    expect(answered.structuredContent).toMatchObject({ build: task.taskId, state: "done" });
    expect(answered._meta).toEqual({ [RELATED_TASK]: { taskId: task.taskId } });
    expect(text(answered)).toContain(MODEL.line);
    expect(await rpc(token, "tasks/get", { taskId: task.taskId })).toMatchObject({ status: "completed" });

    // An earlier build waited on as a task is that build's task.
    expect((await asTask(token, "cad_build", { build: task.taskId })).task).toMatchObject({ taskId: task.taskId, status: "completed" });
  });

  it("is cancelled by tasks/cancel, its result saying so, and never once it ended", async () => {
    const { ada, token } = await builder();
    await machine(ada).plan({ hold: true });
    const { task } = await asTask(token, "cad_build", { name: "a.py", code: "x" });
    await until(() => machine(ada).holding());
    expect(await rpc(token, "tasks/cancel", { taskId: task.taskId })).toMatchObject({ taskId: task.taskId, status: "cancelled" });
    const result = await rpc<Result>(token, "tasks/result", { taskId: task.taskId });
    expect(result.isError).toBe(true);
    expect(result.structuredContent).toMatchObject({ state: "cancelled", error: { reason: "cancelled" } });
    expect(await rpc(token, "tasks/get", { taskId: task.taskId })).toMatchObject({ status: "cancelled" });
    expect(await rpcError(token, "tasks/cancel", { taskId: task.taskId })).toMatchObject({ code: -32602 });

    // A failed build's task failed, saying why.
    await machine(ada).plan({ report: ran({ exit: 1, error: { reason: "failed", message: "the module raised" } }) });
    const failed = (await asTask(token, "cad_build", { name: "a.py" })).task;
    const answered = await rpc<Result>(token, "tasks/result", { taskId: failed.taskId });
    expect(answered.isError).toBe(true);
    expect(await rpc(token, "tasks/get", { taskId: failed.taskId }))
      .toMatchObject({ status: "failed", statusMessage: "failed: the module raised" });
  });

  it("is the account's own, and its methods need their scopes", async () => {
    const { ada, token } = await builder();
    const { task } = await asTask(token, "cad_build", { name: "a.py", code: "x" });
    const other = await tokenOf(await fresh());
    for (const method of ["tasks/get", "tasks/result", "tasks/cancel"]) {
      expect(await rpcError(other, method, { taskId: task.taskId })).toMatchObject({ code: -32602 });
    }
    expect((await rpc(other, "tasks/list")).tasks).toEqual([]);
    const reader = await tokenOf(ada, ["cad:read"]);
    expect((await rpc(reader, "tasks/get", { taskId: task.taskId })).taskId).toBe(task.taskId);
    const cancel = await post(reader, { jsonrpc: "2.0", id: 1, method: "tasks/cancel", params: { taskId: task.taskId } });
    expect(cancel.status).toBe(403);
    expect(cancel.headers.get("WWW-Authenticate")).toContain('scope="cad:read cad:build"');
  });

  it("is made only by cad_build, and not for a build refused", async () => {
    const { ada, token } = await builder();
    await pushed(ada, "parts/bracket.xbf", [["parts/bracket.xbf", "model"]]);
    expect(await rpcError(token, "tools/call", { name: "cad_inspect", arguments: { source: "parts/bracket.xbf" }, task: {} }))
      .toMatchObject({ code: -32601 });
    expect(await rpcError(token, "tools/call", { name: "cad_build", arguments: { name: "a.step", code: "x" }, task: {} }))
      .toMatchObject({ code: -32602, data: { error: "bad_request" } });
    expect((await rpc(token, "tasks/list")).tasks).toEqual([]);
  });
});
