import { DurableObject } from "cloudflare:workers";

import type { Env } from "../env";
import { finished, refuse } from "../http";
import { Views, type Shown } from "../mcp/views";
import { machineOf, type Machine } from "./builder";
import { endedEarly, MachineError, runBuild, runRead, type BuildError, type BuildJob, type BuildResult, type Job,
         type ReadJob, type ReadResult } from "./runs";

/** The most jobs that wait behind the one running; one more is `busy`. */
export const MAX_WAITING = 8;

/** The clock and the margins the object keeps, which a test may shorten: how long past a run's cap it waits for its
 * machine's answer to begin (the runner's own stop, 5 s, and the answer's way back) before it destroys the machine;
 * and how long it waits for the machine to stop a run it was asked to stop. */
export const timing = {
  now: () => Date.now(),
  answerMs: 15_000,
  stopMs: 10_000,
};

/** A job refused before it waits. */
export type Refused =
  | { refused: "busy"; waiting: number }
  | { refused: "quota_exceeded"; used: number; limit: number };

export type Submitted = { build: string; state: string } | Refused;

/** The free plan's machine limits, from the Worker's variables (a value that is no positive number is the default). */
export function machineLimits(env: Env) {
  const positive = (value: string | undefined, fallback: number) => {
    const number = Number(value);
    return Number.isFinite(number) && number > 0 ? number : fallback;
  };
  return {
    builderSeconds: positive(env.FREE_BUILDER_SECONDS, 18000),
    buildSeconds: positive(env.BUILD_SECONDS, 300),
    idleSeconds: positive(env.IDLE_SECONDS, 90),
  };
}

interface JobRow {
  id: string;
  seq: number;
  kind: string;
  state: string;
  job: string;
  [column: string]: SqlStorageValue;
}

/** An account's object, one an account by its id: its build queue, its machine's lease, the meter of its machine's
 * awake time, and the waits for its builds.
 *
 * - **The queue**: builds and reads, first in first out, one running at a time (the machine's lease: the object
 *   never sends its machine two requests), `MAX_WAITING` waiting behind it at most.
 * - **The meter**: the machine is awake from the first run that finds it asleep to `IDLE_SECONDS` after the last
 *   run's end, when it sleeps (the container's own `sleepAfter`), or to its destruction. That time is added to the
 *   month's `usage` in D1 at each run's end and at sleep. Past `FREE_BUILDER_SECONDS` a month, new builds and reads
 *   are refused, and one waiting fails when its turn comes; one running finishes within its cap.
 * - **The cap**: the runner stops a run past its cap itself; a machine whose answer has not begun `timing.answerMs`
 *   after the cap is destroyed, and its run fails `timeout`.
 * - **The views**: the CAD pages the account has open, for `cad_show` (`src/mcp/views.ts`).
 *
 * A build's row in D1 (`builds`) is its state as anyone reads it; the object writes it. A job the object held as it
 * went (a deploy) is lost with its machine's answer: a build that was running fails `machine` when the object starts
 * again, and the reads, whose callers went with it, are dropped. */
export class Account extends DurableObject<Env> {
  private sql: SqlStorage;
  /** The job running, and how to stop it. */
  private current: { id: string; stop: (error: BuildError) => void; machine: Machine; stopping: boolean } | null = null;
  private pumping: Promise<void> | null = null;
  /** Who waits for a job's end. */
  private waiters = new Map<string, Set<() => void>>();
  /** A read's outcome, for its caller. */
  private outcomes = new Map<string, ReadResult | Refused>();
  /** The CAD pages the account has open (`src/mcp/views.ts`). */
  private views = new Views();

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    ctx.blockConcurrencyWhile(async () => {
      this.sql.exec("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, seq INTEGER NOT NULL, kind TEXT NOT NULL, "
        + "state TEXT NOT NULL, job TEXT NOT NULL)");
      this.sql.exec("CREATE TABLE IF NOT EXISTS meter (key TEXT PRIMARY KEY, value REAL NOT NULL)");
      for (const row of this.sql.exec<JobRow>("SELECT * FROM jobs WHERE state != 'queued' OR kind = 'read'").toArray()) {
        const job = JSON.parse(row.job) as Job;
        if (job.kind === "build" && row.state === "running") {
          await this.record(endedEarly(job, "failed", { reason: "machine",
            message: "the machine's answer was lost (the service restarted): build again" }));
        }
        this.sql.exec("DELETE FROM jobs WHERE id = ?", row.id);
      }
      // The builds still waiting go on, in their turn.
      if (this.sql.exec("SELECT 1 FROM jobs LIMIT 1").toArray().length) await ctx.storage.setAlarm(timing.now());
    });
  }

  override async fetch(request: Request): Promise<Response> {
    return finished(refuse("not_found", `Nothing is at ${new URL(request.url).pathname}.`));
  }

  // ---- what the Worker asks ---------------------------------------------------------------------

  /** A build queued: `{build, state}`, or why it is not. A second submit of a build the object holds (a retry of one
   * whose answer was lost) is answered its state, and queues nothing. */
  async submit(job: BuildJob): Promise<Submitted> {
    const held = this.sql.exec<JobRow>("SELECT state FROM jobs WHERE id = ?", job.id).toArray()[0];
    if (held) return { build: job.id, state: held.state === "running" ? "running" : "queued" };
    const row = await this.env.DB.prepare("SELECT state FROM builds WHERE id = ?1").bind(job.id).first<{ state: string }>();
    if (row) return { build: job.id, state: row.state };
    const refused = await this.admit(job);
    if (refused) return refused;
    // Its place first, then its row in D1, then its turn: no second submit takes the place meanwhile.
    this.hold(job);
    try {
      await this.env.DB.prepare("INSERT INTO builds (id, account, name, revision, state, created) VALUES (?1, ?2, ?3, ?4, 'queued', ?5)")
        .bind(job.id, job.account, job.name, job.revision, new Date(timing.now()).toISOString()).run();
    } catch (thrown) {
      this.sql.exec("DELETE FROM jobs WHERE id = ?", job.id);
      throw thrown;
    }
    this.queue(job.id);
    return { build: job.id, state: "queued" };
  }

  /** A read run in its turn: its outcome, or why it is not run. A second read of an id the object holds waits for
   * the first's. */
  async read(job: ReadJob): Promise<ReadResult | Refused> {
    const held = this.sql.exec<JobRow>("SELECT state FROM jobs WHERE id = ?", job.id).toArray()[0];
    if (!held && !this.outcomes.has(job.id)) {
      const refused = await this.admit(job);
      if (refused) return refused;
      this.hold(job);
      this.queue(job.id);
    }
    while (!this.outcomes.has(job.id)) await this.ended(job.id, 60);
    return this.outcomes.get(job.id)!;
  }

  /** Waits for a build's end, `seconds` at most. */
  async wait(id: string, seconds: number): Promise<void> {
    if (!this.sql.exec("SELECT 1 FROM jobs WHERE id = ?", id).toArray().length) return;
    await this.ended(id, seconds);
  }

  /** A build stopped: one waiting is taken out of the queue; the one running is stopped on its machine (which is
   * destroyed where it does not stop it). Whether it was queued or running here. */
  async cancel(id: string): Promise<boolean> {
    const row = this.sql.exec<JobRow>("SELECT * FROM jobs WHERE id = ?", id).toArray()[0];
    if (!row) return false;
    const stopped: BuildError = { reason: "cancelled", message: "the build was stopped" };
    if (row.state !== "running") {
      this.sql.exec("DELETE FROM jobs WHERE id = ?", id);
      const job = JSON.parse(row.job) as Job;
      if (job.kind === "build") await this.record(endedEarly(job, "cancelled", stopped));
      this.wake(id);
      return true;
    }
    const current = this.current;
    if (current?.id === id && !current.stopping) {
      current.stopping = true;
      const asked = current.machine.fetch(new Request("http://machine/stop", { method: "POST" }))
        .then((answer) => answer.ok).catch(() => false);
      const stopped = await Promise.race([asked, sleep(timing.stopMs).then(() => false)]);
      if (!stopped) {
        await this.destroy(current.machine);
        current.stop({ reason: "cancelled", message: "the build was stopped" });
      }
    }
    return true;
  }

  /** A view reports in (`cad_sync`): what `cad_show` asked of it since, if anything. */
  async syncView(view: string, shows: string | null): Promise<Shown | null> {
    return this.views.sync(view, shows, timing.now());
  }

  /** A document asked of a view (`cad_show`): the view's id, or null where none is open. */
  async showInView(shown: Shown, view: string | null): Promise<string | null> {
    return this.views.show(shown, view, timing.now());
  }

  /** The machine's awake seconds this month (UTC, `2026-12`), counted to now while it is awake, and the limit. It
   * writes nothing: what it counts of the time awake is added to D1 at the run's end and at sleep. `account` names
   * the account to an object that has run nothing yet, and so knows none. */
  async usage(account?: string): Promise<{ month: string; used: number; limit: number }> {
    const now = timing.now();
    return { month: monthOf(now), used: await this.used(now, account), limit: machineLimits(this.env).builderSeconds };
  }

  // ---- the queue --------------------------------------------------------------------------------

  /** Why a new job is refused: the queue full, or the month's machine time used. */
  private async admit(job: Job): Promise<Refused | null> {
    if (!(await this.ctx.storage.get("account"))) await this.ctx.storage.put("account", job.account);
    const waiting = this.sql.exec<{ n: number }>("SELECT count(*) AS n FROM jobs WHERE state != 'running'").one().n;
    if (waiting >= MAX_WAITING) return { refused: "busy", waiting };
    const { builderSeconds } = machineLimits(this.env);
    const used = await this.used();
    if (used >= builderSeconds) return { refused: "quota_exceeded", used: Math.round(used), limit: builderSeconds };
    return null;
  }

  /** A job's place at the queue's end, not yet its turn. */
  private hold(job: Job): void {
    const seq = this.sql.exec<{ n: number }>("SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM jobs").one().n;
    this.sql.exec("INSERT INTO jobs (id, seq, kind, state, job) VALUES (?, ?, ?, 'held', ?)", job.id, seq, job.kind,
                  JSON.stringify(job));
  }

  /** A job held, now waiting its turn; the queue runs. */
  private queue(id: string): void {
    this.sql.exec("UPDATE jobs SET state = 'queued' WHERE id = ? AND state = 'held'", id);
    this.run();
  }

  private run(): void {
    this.pumping ??= this.pump().catch(() => {}).finally(() => {
      this.pumping = null;
    });
  }

  /** Each job in its turn, until none waits. */
  private async pump(): Promise<void> {
    for (;;) {
      const row = this.sql.exec<JobRow>("SELECT * FROM jobs WHERE state = 'queued' ORDER BY seq LIMIT 1").toArray()[0];
      if (!row) return;
      this.sql.exec("UPDATE jobs SET state = 'running' WHERE id = ?", row.id);
      const job = JSON.parse(row.job) as Job;
      try {
        await this.runJob(job);
      } finally {
        this.sql.exec("DELETE FROM jobs WHERE id = ?", row.id);
        this.wake(row.id);
      }
    }
  }

  private async runJob(job: Job): Promise<void> {
    const { builderSeconds } = machineLimits(this.env);
    const used = await this.used();
    if (used >= builderSeconds) {
      const error: BuildError = { reason: "quota_exceeded", message: `this account's machine was awake `
        + `${Math.round(used)} s this month, its ${builderSeconds}: it waits for next month` };
      if (job.kind === "build") await this.record(endedEarly(job, "failed", error));
      else this.outcomes.set(job.id, { refused: "quota_exceeded", used: Math.round(used), limit: builderSeconds });
      return;
    }
    if (job.kind === "build") {
      await this.env.DB.prepare("UPDATE builds SET state = 'running', started = ?2 WHERE id = ?1")
        .bind(job.id, new Date(timing.now()).toISOString()).run();
    }
    const machine = machineOf(this.env, job.account);
    await this.wakeMachine();
    let stop!: (error: BuildError) => void;
    const stopped = new Promise<BuildError>((resolve) => {
      stop = resolve;
    });
    this.current = { id: job.id, stop, machine, stopping: false };
    // The cap: the machine's answer begun within the run's cap and the margin, or the machine destroyed.
    let begun = false;
    const deadline = setTimeout(() => {
      if (begun) return;
      stop({ reason: "timeout", message: `the build ran past its ${job.seconds} s, and its machine did not answer` });
      void this.destroy(machine);
    }, job.seconds * 1000 + timing.answerMs);
    const run = job.kind === "build"
      ? runBuild(this.env, machine, job, () => { begun = true; })
      : runRead(this.env, machine, job, () => { begun = true; });
    try {
      const outcome = await Promise.race([run, stopped.then((error) => ({ stoppedBy: error }))]);
      if ("stoppedBy" in outcome) {
        run.catch(() => {});
        if (job.kind === "build") await this.record(endedEarly(job, error(outcome.stoppedBy), outcome.stoppedBy));
        else this.outcomes.set(job.id, failedRead(outcome.stoppedBy));
      } else if (job.kind === "build") {
        await this.record(outcome as BuildResult);
      } else {
        this.outcomes.set(job.id, outcome as ReadResult);
      }
      // A read's outcome is kept a minute for its caller, and for a retry of it.
      if (job.kind === "read") setTimeout(() => this.outcomes.delete(job.id), 60_000);
    } catch (thrown) {
      const lost: BuildError = { reason: "machine", message: thrown instanceof MachineError ? thrown.message
        : `the machine could not be reached (${String(thrown instanceof Error ? thrown.message : thrown)}): build again` };
      if (job.kind === "build") await this.record(endedEarly(job, "failed", lost));
      else this.outcomes.set(job.id, failedRead(lost));
    } finally {
      clearTimeout(deadline);
      this.current = null;
      await this.runEnded();
    }
  }

  /** A build's end, in D1. */
  private async record(result: BuildResult): Promise<void> {
    await this.env.DB.prepare("UPDATE builds SET state = ?2, ended = ?3, seconds = ?4, result = ?5 WHERE id = ?1")
      .bind(result.build, result.state, new Date(timing.now()).toISOString(), result.seconds, JSON.stringify(result))
      .run();
  }

  private async destroy(machine: Machine): Promise<void> {
    await machine.destroy().catch(() => {});
    await this.sleepMachine(timing.now());
  }

  private ended(id: string, seconds: number): Promise<void> {
    return new Promise((resolve) => {
      const waiting = this.waiters.get(id) ?? new Set();
      this.waiters.set(id, waiting);
      const done = () => {
        clearTimeout(timer);
        waiting.delete(done);
        resolve();
      };
      const timer = setTimeout(done, seconds * 1000);
      waiting.add(done);
    });
  }

  private wake(id: string): void {
    for (const done of [...(this.waiters.get(id) ?? [])]) done();
    this.waiters.delete(id);
  }

  // ---- the meter --------------------------------------------------------------------------------

  private meter(key: string): number | null {
    return this.sql.exec<{ value: number }>("SELECT value FROM meter WHERE key = ?", key).toArray()[0]?.value ?? null;
  }

  private setMeter(key: string, value: number | null): void {
    if (value === null) this.sql.exec("DELETE FROM meter WHERE key = ?", key);
    else this.sql.exec("INSERT INTO meter (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                       key, value);
  }

  /** When the machine sleeps where nothing else reaches it: `IDLE_SECONDS` after the last run's end. */
  private sleepsAt(): number | null {
    const last = this.meter("last");
    return last === null ? null : last + machineLimits(this.env).idleSeconds * 1000;
  }

  /** A run begins: a machine asleep (or past its idle time) is awake from now. */
  private async wakeMachine(): Promise<void> {
    const now = timing.now();
    const sleeps = this.sleepsAt();
    if (sleeps !== null && sleeps <= now) {
      // It slept before this run, though the alarm that says so has not come: its time ends where it slept.
      await this.sleepMachine(sleeps);
    }
    if (this.meter("metered") === null) this.setMeter("metered", now);
    this.setMeter("last", null);
  }

  /** A run ended: its time added, and the machine's sleep awaited. */
  private async runEnded(): Promise<void> {
    const now = timing.now();
    if (this.meter("metered") !== null) await this.flush(now);
    if (this.meter("metered") !== null) {
      this.setMeter("last", now);
      await this.ctx.storage.setAlarm(this.sleepsAt()!);
    }
  }

  /** The machine asleep (destroyed) at `at`: its time to then added, and nothing more until a run wakes it. */
  private async sleepMachine(at: number): Promise<void> {
    if (this.meter("metered") !== null) await this.flush(at);
    this.setMeter("metered", null);
    this.setMeter("last", null);
  }

  override async alarm(): Promise<void> {
    if (this.sql.exec("SELECT 1 FROM jobs WHERE state = 'queued' LIMIT 1").toArray().length) this.run();
    const sleeps = this.sleepsAt();
    if (this.current || sleeps === null) return;
    if (sleeps <= timing.now()) await this.sleepMachine(sleeps);
    else await this.ctx.storage.setAlarm(sleeps);
  }

  /** The awake time from what was metered to `until`, added to D1's usage, a calendar month (UTC) a row. */
  private async flush(until: number): Promise<void> {
    const from = this.meter("metered");
    if (from === null || until <= from) return;
    this.setMeter("metered", until);
    const account = await this.accountId();
    if (!account) return;
    const statements = [];
    for (let start = from; start < until;) {
      const date = new Date(start);
      const next = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1);
      const end = Math.min(until, next);
      statements.push(this.env.DB.prepare(
        "INSERT INTO usage (account, month, builder_seconds) VALUES (?1, ?2, ?3) ON CONFLICT (account, month) "
        + "DO UPDATE SET builder_seconds = builder_seconds + excluded.builder_seconds",
      ).bind(account, date.toISOString().slice(0, 7), (end - start) / 1000));
      start = end;
    }
    // An account deleted meanwhile has no row to add to.
    await this.env.DB.batch(statements).catch(() => {});
  }

  /** This month's awake seconds at `now`: D1's, and the time awake not yet added, from this month's start at the
   * earliest (what came before it is the month before's). */
  private async used(now: number = timing.now(), given?: string): Promise<number> {
    const account = (await this.accountId()) ?? given ?? null;
    const row = account ? await this.env.DB.prepare("SELECT builder_seconds FROM usage WHERE account = ?1 AND month = ?2")
      .bind(account, monthOf(now)).first<{ builder_seconds: number }>() : null;
    const metered = this.meter("metered");
    const sleeps = this.sleepsAt();
    const date = new Date(now);
    const from = Math.max(metered ?? now, Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1));
    const open = metered === null ? 0 : Math.max(0, Math.min(now, sleeps ?? now) - from) / 1000;
    return (row?.builder_seconds ?? 0) + open;
  }

  /** The account this object is: kept with its first job. */
  private async accountId(): Promise<string | null> {
    return (await this.ctx.storage.get<string>("account")) ?? null;
  }
}

/** The calendar month (UTC) of `at`: `2026-12`, as D1's `usage` keys it. */
function monthOf(at: number): string {
  return new Date(at).toISOString().slice(0, 7);
}

function error(stopped: BuildError): "failed" | "cancelled" {
  return stopped.reason === "cancelled" ? "cancelled" : "failed";
}

function failedRead(error: BuildError): ReadResult {
  return { exit: null, seconds: 0, stdout: "", stderr: "", json: null, files: [], error };
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
