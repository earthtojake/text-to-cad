import { runDurableObjectAlarm } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { afterEach, describe, expect, it } from "vitest";

import { once } from "../src/api/builds";
import { MAX_WAITING, timing } from "../src/objects/account";
import type { BuildJob } from "../src/objects/runs";
import { call, ORIGIN, pushed, refusal } from "./hosted";
import { build, ended, fresh, machine, object, resetTiming, until } from "./machine";
import { ran } from "./main";

afterEach(resetTiming);

const MODEL = {
  model: "bracket", ok: true, state: "built", line: "bracket: built", summary: { parts: 1 }, delta: null,
  xbf: "bracket.xbf", files: ["bracket.xbf"], sources: ["bracket.py", "plate.step"], error: null,
};

describe("a build", () => {
  it("runs its module on the account's machine with its inputs, and commits what it wrote", async () => {
    const ada = await fresh();
    await pushed(ada, "plate.step", [["plate.step", "ISO-10303-21; plate"]]);
    await machine(ada).plan({ report: ran({ models: [MODEL] }), files: { "bracket.xbf": "the bracket's model" } });
    const answer = await build(ada, { name: "bracket.py", code: "print('bracket')", inputs: ["plate.step"] }, 10);
    expect(answer.status).toBe(200);
    const result = await answer.json<Record<string, any>>();
    expect(result).toMatchObject({ state: "done", name: "bracket.py", revision: 1, exit: 0, error: null });
    // Each file and each model's document named by its path and its link: no bare id.
    expect(result.files).toEqual([{ name: "bracket.xbf", kind: "xbf", revision: 1,
                                    link: expect.stringMatching(new RegExp(`^${ORIGIN}/p/[A-Za-z0-9_-]{22}$`)) }]);
    const id = result.files[0].link.split("/p/")[1];
    expect(result.models).toEqual([{ model: "bracket", ok: true, state: "built", line: "bracket: built",
                                     summary: { parts: 1 }, delta: null, error: null,
                                     document: { name: "bracket.xbf", revision: 1, link: result.files[0].link } }]);

    const [sent] = await machine(ada).requests();
    expect(sent.path).toBe("/run");
    expect(sent.request).toMatchObject({ module: "bracket.py", seconds: 300 });
    expect(sent.files).toEqual({ "bracket.py": "print('bracket')", "plate.step": "ISO-10303-21; plate" });

    // The model's document names its source: the module and the input its build read.
    const manifest = await (await call(`/v1/documents/${id}/manifest`, { as: ada })).json<any>();
    expect(Object.keys(manifest.source).sort()).toEqual(["bracket.py", "plate.step"]);
    const file = await (await call("/v1/files/bracket.xbf", { as: ada })).json<any>();
    expect(file.made_by).toMatchObject({ module: "bracket.py", build: result.build });

    // Built again with no code: the module's revision as it is, and what its last build wrote placed beside it.
    const again = await (await build(ada, { name: "bracket.py" }, 10)).json<Record<string, any>>();
    expect(again).toMatchObject({ state: "done", revision: 1 });
    const second = (await machine(ada).requests())[1];
    expect(Object.keys(second.files).sort()).toEqual(["bracket.py", "bracket.xbf"]);
  });

  it("is refused what it may not run", async () => {
    const ada = await fresh();
    await pushed(ada, "plate.step", [["plate.step", "plate"]]);
    await refusal(await build(ada, { name: "bracket.step", code: "x" }), 400, "bad_request");
    await refusal(await build(ada, { name: "bracket.py", code: 7 }), 400, "bad_request");
    await refusal(await build(ada, { name: "bracket.py", inputs: "plate.step" }), 400, "bad_request");
    await refusal(await build(ada, { name: "bracket.py", code: "x", inputs: ["other.py"] }), 400, "bad_request");
    await refusal(await build(ada, { name: "bracket.py", code: "x", inputs: ["missing.step"] }), 404, "not_found");
    await refusal(await build(ada, { name: "never.py" }), 404, "not_found");
    await refusal(await call("/v1/builds?wait=500", { method: "POST", as: ada, body: { name: "a.py", code: "" } }),
                  400, "bad_request");
    await refusal(await build(`${ada} cad:read`, { name: "bracket.py", code: "x" }), 403, "forbidden");
    expect(await machine(ada).requests()).toEqual([]);
  });

  it("keeps none of what a run wrote past its cap, and says which unnamed files of the account it read", async () => {
    const ada = await fresh();
    await pushed(ada, "plate.step", [["plate.step", "plate"]]);
    await machine(ada).plan({
      report: ran({ exit: 1, error: { reason: "failed", message: "the module raised FileNotFoundError" },
                    missing: ["plate.step", "elsewhere.step"] }),
      files: { "half.xbf": "written before it failed" },
    }, { report: ran({ exit: null, error: { reason: "timeout", message: "the build ran past its 300 s" } }),
         files: { "late.xbf": "written as it was stopped" } });
    const failed = await (await build(ada, { name: "a.py", code: "x" }, 10)).json<Record<string, any>>();
    expect(failed.state).toBe("failed");
    expect(failed.error.message).toBe("the module raised FileNotFoundError; plate.step is in your account: name it in inputs");
    // A module that raised keeps what it wrote before.
    expect(failed.files.map((file: { name: string }) => file.name)).toEqual(["half.xbf"]);
    const stopped = await (await build(ada, { name: "a.py" }, 10)).json<Record<string, any>>();
    expect(stopped).toMatchObject({ state: "failed", files: [], error: { reason: "timeout" } });
    await refusal(await call("/v1/files/late.xbf", { as: ada }), 404, "not_found");
  });

  it("is listed, the newest first", async () => {
    const ada = await fresh();
    const first = await (await build(ada, { name: "a.py", code: "x" }, 10)).json<{ build: string }>();
    const second = await (await build(ada, { name: "b.py", code: "x" }, 10)).json<{ build: string }>();
    const listed = await (await call("/v1/builds", { as: ada })).json<{ builds: { build: string; state: string }[] }>();
    expect(listed.builds.map((row) => row.build)).toEqual([second.build, first.build]);
    await refusal(await call("/v1/builds?limit=51", { as: ada }), 400, "bad_request");
    await refusal(await call(`/v1/builds/${first.build}`, { as: await fresh() }), 404, "not_found");
  });
});

describe("the queue", () => {
  it("runs an account's builds one at a time, first in first out", async () => {
    const ada = await fresh();
    await machine(ada).plan({ hold: true });
    const ids: string[] = [];
    for (const name of ["a.py", "b.py", "c.py"]) {
      const answer = await build(ada, { name, code: name });
      expect(answer.status).toBe(202);
      ids.push((await answer.json<{ build: string; state: string }>()).build);
      if (name === "a.py") await until(() => machine(ada).holding());
    }
    expect(await (await call(`/v1/builds/${ids[0]}`, { as: ada })).json()).toMatchObject({ state: "running" });
    expect(await (await call(`/v1/builds/${ids[2]}`, { as: ada })).json()).toMatchObject({ state: "queued" });
    // One request at a time: the machine has had the first only.
    expect((await machine(ada).requests()).length).toBe(1);
    await machine(ada).release({ report: ran() });
    expect(await ended(ada, ids[2])).toMatchObject({ state: "done" });
    expect((await machine(ada).requests()).map((seen) => seen.request.module)).toEqual(["a.py", "b.py", "c.py"]);
  });

  it(`holds ${MAX_WAITING} waiting behind the one running, and refuses one more as busy`, async () => {
    const ada = await fresh();
    await machine(ada).plan({ hold: true });
    expect((await build(ada, { name: "a.py", code: "x" })).status).toBe(202);
    await until(() => machine(ada).holding());
    for (let n = 0; n < MAX_WAITING; n += 1) expect((await build(ada, { name: "a.py" })).status).toBe(202);
    const busy = await build(ada, { name: "a.py" });
    expect(busy.headers.get("Retry-After")).toBe("30");
    await refusal(busy, 429, "busy");
    // Another account's queue is its own.
    expect((await build(await fresh(), { name: "a.py", code: "x" })).status).toBe(202);
    await machine(ada).release({ report: ran() });
  });

  it("drops a second submit of a build it holds or ran (a retry of one whose answer was lost)", async () => {
    const ada = await fresh();
    await machine(ada).plan({ hold: true });
    const { build: id } = await (await build(ada, { name: "a.py", code: "x" })).json<{ build: string }>();
    await until(() => machine(ada).holding());
    const job: BuildJob = { kind: "build", id, account: ada, origin: ORIGIN, name: "a.py", revision: 1, inputs: [],
                            seconds: 300 };
    expect(await object(ada).submit(job)).toEqual({ build: id, state: "running" });
    await machine(ada).release({ report: ran() });
    expect(await ended(ada, id)).toMatchObject({ state: "done" });
    expect(await object(ada).submit(job)).toEqual({ build: id, state: "done" });
    expect((await machine(ada).requests()).length).toBe(1);
    const { results } = await env.DB.prepare("SELECT id FROM builds WHERE account = ?1").bind(ada).all();
    expect(results.length).toBe(1);
  });

  it("sends a call to the object once more where it was lost, and no more", async () => {
    let calls = 0;
    expect(await once(async () => {
      calls += 1;
      if (calls === 1) throw new Error("Network connection lost.");
      return "answered";
    })).toBe("answered");
    expect(calls).toBe(2);
    calls = 0;
    await expect(once(async () => {
      calls += 1;
      throw new Error("Network connection lost.");
    })).rejects.toThrow("Network connection lost.");
    expect(calls).toBe(2);
  });
});

describe("the cap", () => {
  it("destroys a machine whose answer has not begun past the cap, fails the build timeout, and runs the next", async () => {
    timing.answerMs = 50;
    const ada = await fresh();
    await machine(ada).plan({ hold: true });
    const capped = { ...env, BUILD_SECONDS: "0.2" };
    const answer = await build(ada, { name: "a.py", code: "x" }, 5, capped);
    expect(answer.status).toBe(200);
    expect(await answer.json()).toMatchObject({ state: "failed", error: { reason: "timeout" }, files: [] });
    expect(await machine(ada).destructions()).toBe(1);
    expect(await (await build(ada, { name: "a.py" }, 10)).json()).toMatchObject({ state: "done" });
  });

  it("stops a build that is cancelled: one waiting leaves the queue, the one running is stopped on its machine", async () => {
    const ada = await fresh();
    await machine(ada).plan({ hold: true });
    const running = (await (await build(ada, { name: "a.py", code: "x" })).json<{ build: string }>()).build;
    await until(() => machine(ada).holding());
    const waiting = (await (await build(ada, { name: "b.py", code: "x" })).json<{ build: string }>()).build;

    const dropped = await call(`/v1/builds/${waiting}`, { method: "DELETE", as: ada });
    expect(dropped.status).toBe(202);
    expect(await ended(ada, waiting)).toMatchObject({ state: "cancelled", error: { reason: "cancelled" } });
    expect((await call(`/v1/builds/${running}`, { method: "DELETE", as: ada })).status).toBe(202);
    expect(await ended(ada, running)).toMatchObject({ state: "cancelled", error: { reason: "cancelled" } });
    // The runner stopped it: the machine stays.
    expect(await machine(ada).destructions()).toBe(0);
    expect((await machine(ada).requests()).map((seen) => seen.request.module)).toEqual(["a.py"]);
    await refusal(await call(`/v1/builds/${running}`, { method: "DELETE", as: ada }), 409, "conflict");
  });

  it("fails a build whose machine answers other than its runner does", async () => {
    const ada = await fresh();
    await machine(ada).plan({ status: 503 });
    expect(await (await build(ada, { name: "a.py", code: "x" }, 10)).json())
      .toMatchObject({ state: "failed", error: { reason: "machine" } });
  });
});

describe("the meter", () => {
  const month = () => new Date(timing.now()).toISOString().slice(0, 7);
  const accountUsage = (id: string) => call("/v1/account", { as: id })
    .then((answer) => answer.json<{ usage: { month: string; builder_seconds: number } }>())
    .then(({ usage }) => ({ month: usage.month, builder_seconds: usage.builder_seconds }));
  const usage = (id: string) => env.DB.prepare("SELECT month, builder_seconds AS seconds FROM usage WHERE account = ?1 "
    + "ORDER BY month").bind(id).all<{ month: string; seconds: number }>().then(({ results }) => results);

  it("counts the machine awake from a run's start to its idle time's end, each month its own", async () => {
    let now = Date.UTC(2026, 11, 31, 23, 59, 0);
    timing.now = () => now;
    const ada = await fresh();
    await machine(ada).plan({ hold: true });
    const { build: id } = await (await build(ada, { name: "a.py", code: "x" })).json<{ build: string }>();
    await until(() => machine(ada).holding());
    now += 10_000;
    await machine(ada).release({ report: ran() });
    await ended(ada, id);
    expect(await usage(ada)).toEqual([{ month: "2026-12", seconds: 10 }]);
    // Still awake: its idle time is counted as it goes, and the account says so, with nothing written to say it.
    now += 30_000;
    expect(await object(ada).usage()).toEqual({ month: "2026-12", used: 40, limit: 18000 });
    expect(await accountUsage(ada)).toEqual({ month: "2026-12", builder_seconds: 40 });
    expect(await usage(ada)).toEqual([{ month: "2026-12", seconds: 10 }]);
    // Into the next month, still awake: what came before its start is the month before's.
    now += 40_000;
    expect(await accountUsage(ada)).toEqual({ month: "2027-01", builder_seconds: 20 });
    // Asleep 90 s after the run's end, 40 s into the next month.
    now += 60_000;
    expect(await runDurableObjectAlarm(env.ACCOUNT.get(env.ACCOUNT.idFromName(ada)))).toBe(true);
    expect(await usage(ada)).toEqual([{ month: "2026-12", seconds: 60 }, { month: "2027-01", seconds: 40 }]);
    expect(await object(ada).usage()).toEqual({ month: "2027-01", used: 40, limit: 18000 });
    expect(await accountUsage(ada)).toEqual({ month: "2027-01", builder_seconds: 40 });
  });

  it("answers the account's usage from D1 for an account whose machine has never run", async () => {
    const ada = await fresh();
    await env.DB.prepare("INSERT INTO usage (account, month, builder_seconds) VALUES (?1, ?2, 120)")
      .bind(ada, month()).run();
    expect(await accountUsage(ada)).toEqual({ month: month(), builder_seconds: 120 });
  });

  it("refuses builds past the month's machine time, and fails one that waited when its turn comes", async () => {
    const ada = await fresh();
    await env.DB.prepare("INSERT INTO usage (account, month, builder_seconds) VALUES (?1, ?2, 18000)")
      .bind(ada, month()).run();
    const refused = await refusal(await build(ada, { name: "a.py", code: "x" }), 403, "quota_exceeded");
    expect(refused).toMatchObject({ used: 18000, limit: 18000 });

    const bob = await fresh();
    await machine(bob).plan({ hold: true });
    await build(bob, { name: "a.py", code: "x" });
    await until(() => machine(bob).holding());
    const { build: waiting } = await (await build(bob, { name: "b.py", code: "x" })).json<{ build: string }>();
    await env.DB.prepare("INSERT INTO usage (account, month, builder_seconds) VALUES (?1, ?2, 18000)")
      .bind(bob, month()).run();
    await machine(bob).release({ report: ran() });
    expect(await ended(bob, waiting)).toMatchObject({ state: "failed", error: { reason: "quota_exceeded" } });
    expect((await machine(bob).requests()).length).toBe(1);
  });
});
