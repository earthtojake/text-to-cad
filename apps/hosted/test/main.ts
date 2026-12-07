/** The Worker as the tests run it: its own module, and the stub that stands in for its machine (vitest.config.ts
 * binds `BUILDER` to `StubBuilder`, so no container runs). */

import { DurableObject } from "cloudflare:workers";

import type { Env } from "../src/env";
import { readTar, tarStream, type TarFile } from "../src/tar";
import worker from "../src/worker";

export * from "../src/worker";

/** The Worker, its page's view core the one whose module a request names in `Cad-Test-Page-Module` (the tests
 * serve no view core: `ASSETS` has none). */
export default {
  ...worker,
  fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const module = request.headers.get("Cad-Test-Page-Module");
    if (!module) return worker.fetch(request, env, ctx);
    const page = { fetch: async () => Response.json({ module: { wasm: "libcad.wasm", sha256: module } }) };
    return worker.fetch(request, { ...env, ASSETS: page as unknown as Env["ASSETS"] }, ctx);
  },
} satisfies ExportedHandler<Env>;

/** An answer the stub gives a run: the runner's report and the files it sends, and after them the pieces' members at
 * their entries (as a list, an entry may come twice); `hold` keeps it until the test releases it, the run is stopped,
 * or the machine is destroyed; `status` answers that status instead. */
export interface Planned {
  report?: Record<string, unknown>;
  files?: Record<string, string>;
  pieces?: Record<string, Uint8Array> | [string, Uint8Array][];
  hold?: boolean;
  status?: number;
}

/** A request the stub was sent: its path, its `request.json`, and the files it placed, by name. */
export interface Seen {
  path: string;
  request: Record<string, unknown>;
  files: Record<string, string>;
}

/** The runner's report of a build that ran and wrote nothing, which a planned answer's report adds to. */
export function ran(more: Record<string, unknown> = {}): Record<string, unknown> {
  return { exit: 0, seconds: 1.5, warm: false, models: [], outputs: [], left_out: [], stdout: "", stderr: "",
           error: null, missing: [], ...more };
}

/** The runner's report of a read. */
export function read(more: Record<string, unknown> = {}): Record<string, unknown> {
  return { exit: 0, seconds: 0.5, stdout: "", stderr: "", json: { ok: true }, outputs: [], error: null, ...more };
}

const UTF8 = new TextEncoder();

/** A machine that speaks the runner's protocol (`builder/runner.py`) with the answers a test plans, in order; with
 * none planned, a build that ran and wrote nothing. It keeps every request it was sent, and counts its
 * destructions. */
export class StubBuilder extends DurableObject {
  private planned: Planned[] = [];
  private seen: Seen[] = [];
  private destroyed = 0;
  private held: { release: (answer: Planned | null) => void } | null = null;

  async plan(...answers: Planned[]): Promise<void> {
    this.planned.push(...answers);
  }

  async requests(): Promise<Seen[]> {
    return this.seen;
  }

  async destructions(): Promise<number> {
    return this.destroyed;
  }

  /** Whether a run is held now. */
  async holding(): Promise<boolean> {
    return this.held !== null;
  }

  /** The run held now answers `answer`. */
  async release(answer: Planned): Promise<void> {
    this.held?.release(answer);
  }

  async destroy(): Promise<void> {
    this.destroyed += 1;
    this.held?.release(null);
  }

  override async fetch(request: Request): Promise<Response> {
    const path = new URL(request.url).pathname;
    if (path === "/stop") {
      const stopped = this.held !== null;
      this.held?.release({ report: { ...ran(), exit: null, error: { reason: "cancelled", message: "the build was stopped" } } });
      return Response.json({ stopped });
    }
    const seen: Seen = { path, request: {}, files: {} };
    for await (const file of readTar(request.body!)) {
      const text = await new Response(file.body).text();
      if (file.name === "request.json") seen.request = JSON.parse(text);
      else seen.files[file.name.replace(/^in\//, "")] = text;
    }
    this.seen.push(seen);
    let answer: Planned | null = this.planned.shift() ?? { report: path === "/run" ? ran() : read() };
    if (answer.hold) {
      answer = await new Promise<Planned | null>((resolve) => {
        this.held = { release: resolve };
      });
      this.held = null;
      // Destroyed: the connection is gone (the object no longer reads this).
      if (answer === null) return new Response("the machine was destroyed", { status: 502 });
    }
    if (answer.status) return new Response("the machine is not well", { status: answer.status });
    const report = answer.report ?? (path === "/run" ? ran() : read());
    const json = UTF8.encode(JSON.stringify(report));
    const files: TarFile[] = [{ name: "report.json", bytes: json.byteLength, body: () => json }];
    for (const [name, text] of Object.entries(answer.files ?? {})) {
      const bytes = UTF8.encode(text);
      files.push({ name: `out/${name}`, bytes: bytes.byteLength, body: () => bytes });
    }
    for (const [name, bytes] of Array.isArray(answer.pieces) ? answer.pieces : Object.entries(answer.pieces ?? {})) {
      files.push({ name, bytes: bytes.byteLength, body: () => bytes });
    }
    return new Response(tarStream(files), { headers: { "Content-Type": "application/x-tar" } });
  }
}
