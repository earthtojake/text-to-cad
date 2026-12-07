// The page's view core over Workers that speak the module's web host protocol (`packages/libcad/hosts/web/worker.js`):
// here stand-ins holding one document each, as the real one does, that can be told to refuse, trap, hang or die, so
// the pool's rules are pinned without the module (the browser suite runs it): one document per instance, a failure
// costing its document alone, nothing reopened or retried for it, a deadline on every request.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import test from "node:test";

import { SPREAD_SHARE, VIEW_CORE_ABI, VIEW_CORE_STALE, VIEW_CORE_STALE_EVENT, VIEW_CORE_STOPPED, VIEW_CORE_TOO_LARGE, VIEW_CORE_UNAVAILABLE, VIEW_CORE_UNREADABLE,
  createViewCore, DEADLINE_CEILING, deadlineOf, defaultViewCoreInstances, viewCoreBudget, defaultViewCoreWorkers, probeViewCore } from "./libcad.js";

// The smallest module there is: a header, no sections. It compiles; nothing here instantiates it.
const EMPTY_MODULE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]);
const encode = text => new TextEncoder().encode(text);
const text = bytes => new TextDecoder().decode(bytes);

/**
 * Workers of the host's protocol: each holds at most one document, answers one request at a time, and logs every
 * message as `[worker, op, ...]` in `log`. `behave(message, worker)` may answer `"refuse"`, `"trap"`, `"malformed"`
 * (an answer that is not JSON), `"hang"` or `"die"` for a request.
 */
function fakeWorkers({ abi = VIEW_CORE_ABI, behave = () => null, delayMs = 1, takes = {}, reportsAbi = true } = {}) {
  const log = [];
  const workers = [];
  class FakeWorker {
    constructor() {
      this.at = workers.length;
      this.doc = null;
      this.ended = false;
      this.queue = Promise.resolve();
      workers.push(this);
      setTimeout(() => this.onmessage?.({ data: { ready: true } }), 0);
    }
    postMessage(message) {
      log.push([this.at, message.op, ...(message.op === "mesh" ? [message.part] : []), ...(message.op === "open" ? [text(message.bytes)] : [])]);
      this.queue = this.queue.then(() => new Promise(resolve => setTimeout(resolve, takes[message.op] ?? delayMs))).then(() => {
        if (this.ended) return;
        const reply = data => this.onmessage?.({ data: { id: message.id, ...data } });
        const { op } = message;
        if (op === "init") return reply({ ok: true, result: { ...(reportsAbi ? { abi } : {}), memoryBytes: 16 << 20 } });
        const how = behave(message, this);
        if (how === "hang") return new Promise(() => {});
        if (how === "die") { this.onerror?.({ message: "the browser ended it" }); return undefined; }
        if (op === "open") {
          if (this.doc !== null) return reply({ ok: false, error: "this worker holds a document already" });
          if (how === "trap") return reply({ ok: false, error: "memory access out of bounds", fault: true });
          this.doc = text(message.bytes);
          return reply({ ok: true, result: { doc: 1 } });
        }
        if (op === "close") { this.doc = null; return reply({ ok: true, result: null }); }
        if (op === "memory") return reply({ ok: true, result: { memoryBytes: this.doc === null ? 0 : 16 << 20 } });
        if (this.doc === null) return reply({ ok: false, error: "no document is open in this worker", gone: true });
        if (how === "trap") { this.doc = null; return reply({ ok: false, error: "unreachable", fault: true }); }
        if (how === "refuse") return reply({ ok: false, error: "the core refuses it" });
        if (how === "refuseMesh") return reply({ ok: false, error: `${message.format}: holds no triangles`, refused: true });
        if (how === "budgetTrap") { this.doc = null; return reply({ ok: false, error: "RuntimeError: unreachable", fault: true, budget: true }); }
        if (how === "budget") return reply({ ok: false, error: "cad_open_xbf: out of budget: the document needs 900 MB, its budget is 512 MB", budget: true });
        if (how === "malformed") return reply({ ok: false, error: "its answer to fact is not JSON (Unexpected token 'N')", malformed: true });
        if (op === "mesh") return reply({ ok: true, result: encode(`${this.doc}#${message.part}`), ms: 2 });
        if (op === "structureBytes") return reply({ ok: true, result: encode(JSON.stringify({ name: this.doc })) });
        if (op === "fact") return reply({ ok: true, result: { kind: message.kind, ordinal: message.ordinal, of: this.doc } });
        if (op === "exportBytes") return reply({ ok: true, result: encode(`${this.doc}.${message.format}${message.release ? `@${message.release}` : ""}`) });
        if (op === "drawingBytes") return reply({ ok: true, result: encode(JSON.stringify({ schemaVersion: 4, of: this.doc })) });
        return reply({ ok: false, error: `unknown op ${op}` });
      });
    }
    terminate() { this.ended = true; log.push([this.at, "terminate"]); }
  }
  /** What each Worker holds now, by index (null for none, `ended` for one ended). */
  const holding = () => workers.map(worker => (worker.ended ? "ended" : worker.doc));
  return { createWorker: () => new FakeWorker(), log, workers, holding };
}

const load = async () => ({ wasm: async () => EMPTY_MODULE });
// Node starts no Worker from a blob URL: the policy probe is the browser suite's.
const allowed = async () => null;
const until = async (condition, ms = 10_000) => {
  for (const end = Date.now() + ms; !condition() && Date.now() < end;) await new Promise(resolve => setTimeout(resolve, 2));
  assert.ok(condition(), "the condition was met in time");
};
const core = options => createViewCore({ probe: allowed, load, idleMs: 20, ...options });
const opens = log => log.filter(([, op]) => op === "open").map(([, , name]) => name);

test("a device's Workers: one fewer than its cores, at most four, one where it says it has 2 GB or less", () => {
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 8, deviceMemory: 8 }), 4);
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 4 }), 3);
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 2, deviceMemory: 4 }), 1);
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 8, deviceMemory: 2 }), 1);
  assert.equal(defaultViewCoreWorkers({}), 1, "a device that says nothing: two cores");
});

test("a request's deadline grows with the document: a STEP's read most, an export's writing too", () => {
  assert.equal(deadlineOf("open", 0), 180_000);
  assert.equal(deadlineOf("open", 10 * 2 ** 20), 280_000);
  assert.equal(deadlineOf("open", 10 * 2 ** 20, "step"), 380_000);
  // A part the native engine meshes in 17 s takes the module about 36 s, a phone several times that: within 3 minutes.
  assert.equal(deadlineOf("mesh", 0), 180_000);
  assert.equal(deadlineOf("mesh", 10 * 2 ** 20), 280_000);
  assert.equal(deadlineOf("exportBytes", 10 * 2 ** 20), 330_000);
});

test("the module is named by the SHA-256 its manifest names, before its bytes come, and runs only as those bytes", async () => {
  const digest = createHash("sha256").update(EMPTY_MODULE).digest("hex");
  const named = (id) => {
    let fetches = 0;
    const view = createViewCore({ probe: allowed, createWorker: fakeWorkers().createWorker,
      load: async () => ({ id, wasm: async () => { fetches += 1; return EMPTY_MODULE; } }) });
    return { view, fetches: () => fetches };
  };
  // A page reads what is kept under the module's name with no byte of the module fetched.
  const same = named(digest);
  assert.equal(await same.view.id(), digest);
  assert.equal(same.fetches(), 0);
  assert.equal(await same.view.unavailable(), null);
  same.view.dispose();
  // Bytes other than those the manifest names are never run: nothing is derived under a name not theirs.
  const other = named("ab".repeat(32));
  assert.equal(await other.view.id(), "ab".repeat(32));
  const refused = await other.view.unavailable();
  assert.match(refused?.message ?? "", /not the one its manifest names/);
  assert.equal(refused?.code, VIEW_CORE_STALE, "a page of an earlier build than its server's, never a browser that cannot");
  other.view.dispose();
  // A manifest that names none (or not a SHA-256): the bytes' own, fetched, not compiled.
  for (const id of [undefined, "what-a-manifest-said"]) {
    const unnamed = named(id);
    assert.equal(await unnamed.view.id(), digest);
    assert.equal(unnamed.fetches(), 1);
    unnamed.view.dispose();
  }
});

test("the named module gone (a deploy since the page was served) is a stale build: said to the window, never final, asked again at the next need", async () => {
  const digest = createHash("sha256").update(EMPTY_MODULE).digest("hex");
  const answers = [new Response("gone", { status: 404 }), new Response("gone", { status: 404 }), new Response(EMPTY_MODULE)];
  let fetches = 0;
  const view = createViewCore({ probe: allowed, createWorker: fakeWorkers().createWorker,
    load: async () => ({ id: digest, wasm: async () => answers[fetches++] }) });
  // The page's window, as Node has none.
  const told = [];
  globalThis.dispatchEvent = (event) => { if (event.type === VIEW_CORE_STALE_EVENT) told.push(fetches); return true; };
  try {
    // The background fetch says nothing: its failure is a need's to meet.
    view.prefetch();
    await until(() => fetches === 1);
    await new Promise(resolve => setTimeout(resolve, 5));
    assert.deepEqual(told, []);
    // A need meets it: the page is told to reload, the person told this page is of an earlier build, not to change browsers.
    const stale = await view.unavailable();
    assert.equal(stale?.code, VIEW_CORE_STALE);
    assert.match(stale.message, /earlier build of the viewer .* answered 404\. Reload the page, or in an app close the view and open it again\./);
    assert.doesNotMatch(stale.message, /Chrome|Firefox|Safari/);
    assert.deepEqual([fetches, told], [2, [2]], "the background fetch's failure is not kept: the need asked again");
    // Not cached as final: once the server serves the named bytes (back on the page's build), the next need reads.
    assert.equal(await view.unavailable(), null);
    assert.equal(fetches, 3);
    assert.equal(await view.id(), digest, "the name never changes while the page lives");
  } finally {
    delete globalThis.dispatchEvent;
    view.dispose();
  }
  // A module's request that fails otherwise (a 500, the network) is the module's to fetch again too, and no stale build.
  let tries = 0;
  const flaky = createViewCore({ probe: allowed, createWorker: fakeWorkers().createWorker,
    load: async () => ({ id: digest, wasm: async () => { tries += 1; if (tries === 1) throw new TypeError("Failed to fetch"); return EMPTY_MODULE; } }) });
  assert.equal((await flaky.unavailable())?.code, VIEW_CORE_UNAVAILABLE);
  assert.equal(await flaky.unavailable(), null);
  flaky.dispose();
});

test("each document its own Worker and instance; a large one's parts spread to helpers, which let their copies go", async () => {
  const { createWorker, log, holding } = fakeWorkers();
  const view = core({ workers: 3, createWorker });
  const [one, two] = await Promise.all([view.open(encode("A"), { digest: "a" }), view.open(encode("A"), { digest: "a" })]);
  const other = await view.open(encode("B"), { digest: "b" });
  assert.deepEqual(opens(log), ["A", "B"], "two readers of the same bytes: one document; another document: another Worker");
  assert.deepEqual(holding(), ["A", "B"]);
  const meshes = await Promise.all(Array.from({ length: 12 }, (_, part) => one.mesh(part)));
  assert.deepEqual(meshes.map(buffer => text(buffer)), Array.from({ length: 12 }, (_, part) => `A#${part}`));
  assert.deepEqual(new Set(log.filter(([, op]) => op === "mesh").map(([worker]) => worker)).size, 3, "the home and two helpers");
  assert.deepEqual(opens(log), ["A", "B", "A", "A"], "each helper reads its own copy");
  await until(() => holding().filter(held => held === "A").length === 1);
  assert.deepEqual(await two.fact(3, "edge", 7), { kind: "edge", ordinal: 7, of: "A" }, "a pick is the home's");
  one.release();
  two.release();
  other.release();
  await until(() => view.workers === 0);
  assert.equal(view.documents, 0);
  view.dispose();
});

test("a few parts are meshed where the document is: no helper opens it again for them; a STEP never spreads", async () => {
  const { createWorker, log } = fakeWorkers();
  const view = core({ workers: 4, createWorker });
  const small = await view.open(encode("small"), { digest: "s" });
  await Promise.all([0, 1, 2].map(part => small.mesh(part)));
  const step = await view.open(encode("plant"), { digest: "p", format: "step" });
  await Promise.all(Array.from({ length: 12 }, (_, part) => step.mesh(part)));
  assert.deepEqual(opens(log), ["small", "plant"]);
  small.release();
  step.release();
  view.dispose();
});

test("a board's many small models: each opened once, in a Worker of its own, let go once read", async () => {
  const { createWorker, log } = fakeWorkers();
  const view = core({ workers: 3, createWorker });
  const models = await Promise.all(Array.from({ length: 6 }, (_, at) => view.open(encode(`model-${at}`), { digest: `m${at}`, format: "step" })));
  await Promise.all(models.map(model => Promise.all([0, 1].map(part => model.mesh(part)))));
  assert.equal(opens(log).length, 6);
  for (const model of models) model.release();
  await until(() => log.filter(([, op]) => op === "close").length === 6);
  await until(() => view.workers === 0);
  view.dispose();
});

test("an answer that is not JSON (a NaN the core wrote) refuses the document, said as such, and never as a SyntaxError", async () => {
  const { createWorker, holding } = fakeWorkers({ behave: (message, worker) => (message.op === "fact" && worker.doc === "A" ? "malformed" : null) });
  const view = core({ workers: 1, createWorker });
  const a = await view.open(encode("A"), { digest: "a", stem: "gear v1.5" });
  const b = await view.open(encode("B"), { digest: "b" });
  await assert.rejects(a.fact(0, "face", 1), error => error.code === VIEW_CORE_UNREADABLE && !(error instanceof SyntaxError)
    && /gear v1\.5 cannot be read in this page: the viewer's CAD reader answered what is not a document's/.test(error.message));
  await assert.rejects(a.mesh(0), error => error.code === VIEW_CORE_UNREADABLE);
  assert.equal(text(await b.mesh(0)), "B#0", "the other document untouched");
  await until(() => !holding().includes("A"));
  a.release();
  b.release();
  view.dispose();
});

test("a trap in one of two documents refuses that one alone; the other is untouched and nothing is opened again", async () => {
  let trapped = false;
  const { createWorker, log, holding } = fakeWorkers({ behave: (message, worker) => (message.op === "mesh" && worker.doc === "A" && !trapped && (trapped = true) ? "trap" : null) });
  const view = core({ workers: 1, createWorker });
  const a = await view.open(encode("A"), { digest: "a", stem: "bracket" });
  const b = await view.open(encode("B"), { digest: "b" });
  await assert.rejects(a.mesh(0), error => error.code === VIEW_CORE_UNREADABLE && /bracket cannot be read in this page/.test(error.message));
  await assert.rejects(a.fact(0, "face", 1), error => error.code === VIEW_CORE_UNREADABLE, "refused from then on, never asked again");
  assert.equal(text(await b.mesh(1)), "B#1");
  assert.deepEqual(await b.fact(0, "face", 2), { kind: "face", ordinal: 2, of: "B" });
  assert.deepEqual(opens(log), ["A", "B"], "nothing opened again");
  // The person's Retry (a reload) opens it afresh, in a new instance: a trap is no fault of the page's to remember.
  const retried = await view.open(encode("A"), { digest: "a", stem: "bracket" });
  assert.equal(text(await retried.mesh(0)), "A#0");
  assert.deepEqual(opens(log), ["A", "B", "A"]);
  await assert.rejects(a.fact(0, "face", 1), error => error.code === VIEW_CORE_UNREADABLE, "the failed reading stays refused to its holder");
  retried.release();
  a.release();
  await until(() => JSON.stringify(holding().filter(held => held !== null)) === JSON.stringify(["B"]));
  b.release();
  view.dispose();
});

test("a part refused while others wait, its document let go: no Worker holds it again, the other document untouched", async () => {
  const { createWorker, log, holding } = fakeWorkers({ behave: message => (message.op === "mesh" && message.part === 0 ? "refuse" : null) });
  const view = core({ workers: 1, createWorker });
  const b = await view.open(encode("B"), { digest: "b" });
  const a = await view.open(encode("A"), { digest: "a" });
  const jobs = [0, 1, 2, 3, 4, 5].map(part => a.mesh(part));
  // As the loader does: let the document go at the first failure, with its other parts still waiting.
  await Promise.all(jobs).catch(() => a.release());
  await Promise.allSettled(jobs);
  await until(() => !holding().includes("A"));
  await new Promise(resolve => setTimeout(resolve, 50));
  assert.deepEqual(holding().filter(held => typeof held === "string" && held !== "ended"), ["B"]);
  assert.deepEqual(opens(log), ["B", "A"], "A opened once, never again");
  assert.equal(text(await b.mesh(0).catch(() => encode("refused"))), "refused", "B's own parts are its own");
  assert.equal(text(await b.mesh(1)), "B#1");
  b.release();
  view.dispose();
});

test("a fault answered after another document's open costs the faulting one alone, and leaks no copy", async () => {
  let faulted = false;
  const { createWorker, log, holding } = fakeWorkers({ delayMs: 5, behave: (message, worker) => (message.op === "mesh" && worker.doc === "A" && !faulted && (faulted = true) ? "trap" : null) });
  const view = core({ workers: 1, createWorker });
  const a = await view.open(encode("A"), { digest: "a" });
  const job = a.mesh(0);
  const opening = view.open(encode("B"), { digest: "b" });
  await assert.rejects(job, error => error.code === VIEW_CORE_UNREADABLE);
  const b = await opening;
  assert.deepEqual(await b.fact(0, "face", 1), { kind: "face", ordinal: 1, of: "B" });
  assert.deepEqual(opens(log), ["A", "B"]);
  assert.equal(holding().filter(held => held === "B").length, 1, "one copy of B");
  assert.equal(holding().includes("A"), false);
  a.release();
  b.release();
  view.dispose();
});

test("a Worker that never answers is ended at its deadline and the document refused as stopped at once (the same bytes would run to the same deadline); the others go on", async () => {
  const { createWorker, log, workers } = fakeWorkers({ behave: (message, worker) => (message.op === "mesh" && worker.doc === "slow" ? "hang" : null) });
  const view = core({ workers: 1, createWorker, deadline: (op) => (op === "mesh" ? 100 : 5_000) });
  const slow = await view.open(encode("slow"), { digest: "s", stem: "plant.step" });
  const quick = await view.open(encode("quick"), { digest: "q" });
  await assert.rejects(slow.mesh(0), error => error.code === VIEW_CORE_STOPPED
    && /plant\.step could not be read: the viewer's CAD reader stopped \(it did not answer within 0 s\)\. Opening it again reads it afresh\./.test(error.message));
  assert.equal(workers[0].ended, true, "its Worker ended");
  assert.equal(view.stats.retried, 0, "a deadline is not asked again: the person's Retry is");
  assert.equal(text(await quick.mesh(2)), "quick#2");
  slow.release();
  // Opened afresh when the view asks again: a new instance in a new Worker.
  const again = await view.open(encode("slow"), { digest: "s", stem: "plant.step" });
  assert.deepEqual(opens(log), ["slow", "quick", "slow"]);
  again.release();
  quick.release();
  view.dispose();
});

test("a Worker the browser ends is said as stopped, not as a browser that cannot run the core", async () => {
  const { createWorker } = fakeWorkers({ behave: message => (message.op === "mesh" ? "die" : null) });
  const view = core({ workers: 1, createWorker });
  const opened = await view.open(encode("A"), { digest: "a" });
  await assert.rejects(opened.mesh(0), error => error.code === VIEW_CORE_STOPPED && /its Worker stopped \(the browser ended it\)/.test(error.message));
  opened.release();
  view.dispose();
});

test("a DXF is read in an instance of its own, never spread, its whole read's budget its own, and answers its drawing", async () => {
  const MB = 2 ** 20;
  const budgets = [];
  const fake = fakeWorkers();
  const createWorker = () => {
    const worker = fake.createWorker();
    const post = worker.postMessage.bind(worker);
    worker.postMessage = (message, transfer) => { if (message.op === "open") budgets.push([message.format, message.budget]); post(message, transfer); };
    return worker;
  };
  const view = core({ workers: 4, createWorker, budget: 2048 * MB });
  const plan = await view.open(encode("plan"), { digest: "d", stem: "plan.dxf", format: "dxf" });
  assert.deepEqual(JSON.parse(text(await plan.drawingBytes())), { schemaVersion: 4, of: "plan" });
  // The module lets a DXF's read take 256 MiB and 32 times its size: what its one instance is given and counted at.
  assert.deepEqual(budgets, [["dxf", 256 * MB + 32 * 4]]);
  assert.deepEqual(opens(fake.log), ["plan"]);
  plan.release();
  // The least a DXF's read takes is 3.5 times its size over the module's own: one past the budget is refused unread.
  const huge = new Uint8Array(1); Object.defineProperty(huge, "byteLength", { value: 600 * MB });
  await assert.rejects(view.open(huge, { digest: "h", stem: "huge.dxf", format: "dxf" }), error => error.code === VIEW_CORE_TOO_LARGE);
  view.dispose();
});

test("a document whose bytes alone pass the budget is refused before it is read; one that traps reading is unreadable", async () => {
  const { createWorker, log } = fakeWorkers({ behave: message => (message.op === "open" && text(message.bytes) === "big" ? "trap" : null) });
  const view = core({ createWorker, budget: 512 * 2 ** 20 });
  const huge = new Uint8Array(1); Object.defineProperty(huge, "byteLength", { value: 2 ** 30 });
  await assert.rejects(view.open(huge, { digest: "h", stem: "plant.step", format: "step" }),
    error => error.code === VIEW_CORE_TOO_LARGE && /plant\.step is too large for this device to read \(1024\.0 MB of STEP\)/.test(error.message));
  assert.equal(log.some(([, op]) => op === "open"), false);
  await assert.rejects(view.open(encode("big"), { digest: "b", stem: "big.xbf" }), error => error.code === VIEW_CORE_UNREADABLE);
  view.dispose();
});

test("a page that cannot run the core has every call refused with one error saying why", async () => {
  const lost = createViewCore({ probe: allowed, load: async () => { throw new Error("404"); }, createWorker: fakeWorkers().createWorker });
  await assert.rejects(lost.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && /cannot run the viewer's CAD reader: its module could not be fetched \(404\)/.test(error.message));
  const garbled = createViewCore({ probe: allowed, load: async () => ({ wasm: async () => new Uint8Array([1, 2, 3]) }), createWorker: fakeWorkers().createWorker });
  await assert.rejects(garbled.open(new Uint8Array([1]), { digest: "x" }), error => error.code === VIEW_CORE_UNAVAILABLE && /did not compile/.test(error.message));
  const other = core({ createWorker: fakeWorkers({ abi: VIEW_CORE_ABI + 1 }).createWorker });
  await assert.rejects(other.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && new RegExp(`ABI ${VIEW_CORE_ABI + 1}, this page ${VIEW_CORE_ABI}`).test(error.message));
  const silent = core({ createWorker: fakeWorkers({ reportsAbi: false }).createWorker });
  await assert.rejects(silent.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && new RegExp(`its module reports no ABI, this page speaks ${VIEW_CORE_ABI}`).test(error.message));
  class Refused {
    constructor() { setTimeout(() => this.onerror?.({ message: "refused by the page's policy", preventDefault() {} }), 0); }
    postMessage() {}
    terminate() {}
  }
  const unstarted = core({ createWorker: () => new Refused() });
  await assert.rejects(unstarted.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && /its Worker did not start \(refused by the page's policy\)/.test(error.message));
  for (const view of [lost, garbled, other, silent, unstarted]) view.dispose();
});

test("a page whose policy refuses WebAssembly or a Worker is told so before any module is fetched", async () => {
  let fetched = 0;
  const counting = async () => ({ wasm: async () => { fetched += 1; return EMPTY_MODULE; } });
  const refusing = { compile: async () => { throw new Error("Refused to compile or instantiate WebAssembly module because 'wasm-unsafe-eval' is not allowed"); } };
  assert.deepEqual(await probeViewCore({ WebAssembly: refusing, Worker: class {} }),
    { blocked: "wasm", detail: "Refused to compile or instantiate WebAssembly module because 'wasm-unsafe-eval' is not allowed" });
  class Refused { constructor() { throw new DOMException("refused by worker-src", "SecurityError"); } }
  assert.equal((await probeViewCore({ WebAssembly, Worker: Refused })).blocked, "worker");
  const view = createViewCore({ load: counting, createWorker: fakeWorkers().createWorker, probe: () => probeViewCore({ WebAssembly: refusing }) });
  assert.equal((await view.blocked())?.blocked, "wasm");
  await assert.rejects(view.open(new Uint8Array([1]), { digest: "x" }), error => error.code === VIEW_CORE_UNAVAILABLE && error.blocked === "wasm"
    && /this page does not allow WebAssembly to run/.test(error.message));
  assert.equal(fetched, 0, "not a byte of the module fetched");
  view.dispose();
});

test("a Worker slow to start is no refusal: it is asked again, longer, and never remembered as blocked", async () => {
  // Node runs no blob Worker: one that answers on its third start, and one that never answers.
  globalThis.URL.createObjectURL ??= () => "blob:probe";
  globalThis.URL.revokeObjectURL ??= () => {};
  let starts = 0;
  class Slow { constructor() { starts += 1; if (starts === 3) setTimeout(() => this.onmessage?.({}), 1); } terminate() {} }
  assert.equal(await probeViewCore({ WebAssembly, Worker: Slow, probeMs: 10 }), null);
  assert.equal(starts, 3, "asked three times, each longer");
  class Silent { terminate() {} }
  assert.equal(await probeViewCore({ WebAssembly, Worker: Silent, probeMs: 5 }), null, "silence is no refusal");
  class Refusing { constructor() { setTimeout(() => this.onerror?.({ message: "refused by worker-src" }), 1); } terminate() {} }
  assert.deepEqual(await probeViewCore({ WebAssembly, Worker: Refusing, probeMs: 50 }), { blocked: "worker", detail: "refused by worker-src" });
});

test("a deadline counts the work, not the time in line: a pick asked while an export runs is answered (the reviewer's case)", async () => {
  // The export takes 300 ms under a 1 s deadline, the pick 2 ms under 200 ms: the pick waits behind the export.
  const { createWorker } = fakeWorkers({ takes: { exportBytes: 300 } });
  const view = core({ workers: 1, createWorker, deadline: op => (op === "exportBytes" ? 1000 : op === "init" || op === "open" ? 5000 : 200) });
  const doc = await view.open(encode("A"), { digest: "a", stem: "plate" });
  const [exported, picked] = await Promise.allSettled([doc.exportBytes("stl"), doc.fact(0, "face", 1)]);
  assert.equal(exported.status, "fulfilled", String(exported.reason?.message));
  assert.equal(picked.status, "fulfilled", String(picked.reason?.message));
  assert.deepEqual(picked.value, { kind: "face", ordinal: 1, of: "A" });
  assert.equal(view.stats.failed, 0);
  doc.release();
  view.dispose();
});

test("the page's instances are capped by the device's memory", () => {
  assert.deepEqual([0.5, 1, 2, 4, 8, 16, undefined].map(deviceMemory => defaultViewCoreInstances({ deviceMemory })), [4, 4, 6, 12, 24, 24, 12]);
});

test("past the cap, the document used longest ago with nothing in flight gives its instance back, and is reopened when it is asked", async () => {
  const { createWorker, log, holding } = fakeWorkers();
  const view = core({ workers: 1, createWorker, instances: 3, parkMs: () => 60_000 });
  const handles = [];
  for (const name of ["A", "B", "C", "D", "E"]) handles.push(await view.open(encode(name), { digest: name }));
  assert.ok(view.workers <= 3, `${view.workers} Workers for 5 documents under a cap of 3`);
  assert.deepEqual(holding().filter(held => held !== null && held !== "ended").sort(), ["C", "D", "E"], "the three used last hold theirs");
  assert.deepEqual(handles.map(handle => handle.state), ["parked", "parked", "open", "open", "open"]);
  // A parked document asked again is opened again (in an instance of its own), taking the one used longest ago (C).
  assert.deepEqual(await handles[0].fact(0, "face", 1), { kind: "face", ordinal: 1, of: "A" });
  assert.equal(handles[0].state, "open");
  assert.deepEqual(opens(log), ["A", "B", "C", "D", "E", "A"]);
  assert.equal(handles[2].state, "parked");
  assert.equal(text(await handles[0].mesh(3)), "A#3", "its parts too");
  assert.equal(view.stats.reopened, 1);
  for (const handle of handles) handle.release();
  view.dispose();
});

test("a document idle past its time gives its instance back; a request then shows it reopening and answers", async () => {
  const { createWorker, log, holding } = fakeWorkers({ delayMs: 5 });
  const view = core({ workers: 1, createWorker, parkMs: () => 30 });
  const robot = await view.open(encode("robot"), { digest: "r", stem: "robot" });
  await until(() => robot.state === "parked");
  await until(() => !holding().includes("robot"));
  const asked = robot.fact(0, "face", 7);
  assert.equal(robot.state, "reopening", "a view says so while the pick waits");
  assert.deepEqual(await asked, { kind: "face", ordinal: 7, of: "robot" });
  assert.deepEqual(opens(log), ["robot", "robot"]);
  robot.release();
  view.dispose();
});

test("the document whose request is running is never the one taken: a new one waits for an instance to be let go", async () => {
  const { createWorker, log } = fakeWorkers({ delayMs: 30 });
  const view = core({ workers: 1, createWorker, instances: 1, parkMs: () => 60_000 });
  const a = await view.open(encode("A"), { digest: "a" });
  const running = a.mesh(0);
  const opening = view.open(encode("B"), { digest: "b" });
  assert.equal(text(await running), "A#0", "A's request finished in its own instance");
  const b = await opening;
  assert.equal(a.state, "parked");
  assert.deepEqual(opens(log), ["A", "B"]);
  assert.equal(view.workers, 1);
  a.release();
  b.release();
  view.dispose();
});

test("each kind of request has a ceiling no file's size moves: a hostile STEP padded to 600 MB gets minutes, not most of an hour", () => {
  const MB = 2 ** 20;
  assert.equal(deadlineOf("open", 600 * MB, "step"), DEADLINE_CEILING.step);
  assert.equal(deadlineOf("open", 600 * MB, "xbf"), DEADLINE_CEILING.open);
  assert.equal(deadlineOf("exportBytes", 600 * MB), DEADLINE_CEILING.export);
  assert.equal(deadlineOf("fact", 600 * MB), DEADLINE_CEILING.other);
  assert.equal(deadlineOf("open", 10 * MB, "step"), 380_000, "an honest file still gets time by its size");
  assert.ok(Math.max(...Object.values(DEADLINE_CEILING)) <= 15 * 60_000);
});

test("an instance's memory budget follows the device; a document past it is too large for this device, a request past it is refused alone", async () => {
  const MB = 2 ** 20;
  // A device that says its memory: a quarter, 256 MB to 3 GB (a desktop saying 8, which means 8 or more: 3 GB).
  assert.deepEqual([0.5, 1, 2, 4, 8, 16].map(deviceMemory => viewCoreBudget({ deviceMemory }, false) / MB), [256, 256, 512, 1024, 3072, 3072]);
  assert.deepEqual([2, 4, 8].map(deviceMemory => viewCoreBudget({ deviceMemory }, true) / MB), [512, 1024, 2048], "a phone or tablet saying 8: 2 GB");
  // One that says nothing (Firefox, Safari): a phone or tablet 512 MB, a desktop 3 GB.
  assert.deepEqual([viewCoreBudget({}, true) / MB, viewCoreBudget({}, false) / MB], [512, 3072]);
  const inits = [];
  const fake = fakeWorkers({ behave: message => (message.op === "mesh" ? "budget" : null) });
  const createWorker = () => {
    const worker = fake.createWorker();
    const post = worker.postMessage.bind(worker);
    worker.postMessage = (message, transfer) => { if (message.op === "init") inits.push(message.budget); post(message, transfer); };
    return worker;
  };
  const view = core({ workers: 1, createWorker, budget: 512 * MB });
  // A file whose bytes alone pass the budget is refused before it is read; any other is the module's to refuse.
  const big = new Uint8Array(1); Object.defineProperty(big, "byteLength", { value: 120 * MB });
  await assert.rejects(view.open(big, { digest: "s", stem: "pump.step", format: "step" }),
    error => error.code === VIEW_CORE_TOO_LARGE && /too large for this device/.test(error.message) && /\(512 MB\)/.test(error.message));
  const fits = new Uint8Array(1); Object.defineProperty(fits, "byteLength", { value: 100 * MB });
  const honest = await view.open(fits, { digest: "f", stem: "honest.step", format: "step" });
  honest.release();
  // 16 MB plus 4 times an .xbf's size is the least its read takes (the module's own measure): 100 MB is close to 512 MB.
  assert.deepEqual([view.nearBudget(100 * MB), view.nearBudget(40 * MB), view.budget], [true, false, 512 * MB]);
  // A request past it (here a part's mesh) is refused alone, in its own words; the document stays and answers.
  const doc = await view.open(encode("A"), { digest: "a", stem: "pump" });
  await assert.rejects(doc.mesh(0), error => error.code === VIEW_CORE_TOO_LARGE && error.request === "mesh" && /^Meshing one of its parts of pump needs more memory/.test(error.message));
  assert.deepEqual(await doc.fact(0, "face", 1), { kind: "face", ordinal: 1, of: "A" });
  assert.equal(doc.state, "open");
  assert.equal(view.stats.failed, 0);
  assert.ok(inits.length && inits.every(budget => budget === 512 * MB), "each instance's Worker is told the budget at its start");
  doc.release();
  view.dispose();
});

test("a Worker lost once is forgiven: the document is read again in a fresh instance and the request answered", async () => {
  let died = false;
  const { createWorker, log } = fakeWorkers({ behave: message => (message.op === "fact" && !died && (died = true) ? "die" : null) });
  const view = core({ workers: 1, createWorker });
  const doc = await view.open(encode("A"), { digest: "a" });
  assert.deepEqual(await doc.fact(0, "face", 4), { kind: "face", ordinal: 4, of: "A" });
  assert.deepEqual(opens(log), ["A", "A"]);
  assert.deepEqual([view.stats.retried, view.stats.failed, doc.state], [1, 0, "open"]);
  doc.release();
  view.dispose();
});

test("a reader that gives up while the document is read (Stop, the view closed) ends its Worker: nothing reads for nobody", async () => {
  const { createWorker, workers } = fakeWorkers({ behave: message => (message.op === "open" ? "hang" : null) });
  const view = core({ workers: 1, createWorker });
  const stop = new AbortController();
  const opening = view.open(encode("huge"), { digest: "h", signal: stop.signal });
  await until(() => workers.length === 1);
  await new Promise(resolve => setTimeout(resolve, 20));
  stop.abort();
  await assert.rejects(opening, error => error.name === "AbortError");
  assert.equal(workers[0].ended, true, "its Worker ended at once");
  assert.equal(view.documents, 0);
  view.dispose();
});

test("a mesh file's conversion the core refuses is that export's refusal, flagged as one: the file stays; a STEP's .xbf names its release", async () => {
  const { createWorker, log } = fakeWorkers({ behave: message => (message.op === "exportBytes" && message.format === "glb" ? "refuseMesh" : null) });
  const view = core({ workers: 1, createWorker });
  const mesh = await view.open(encode("M"), { digest: "m", stem: "plate.stl", format: "stl" });
  await assert.rejects(mesh.exportBytes("glb"), error => error.refused === true && error.message === "glb: holds no triangles" && !error.code);
  assert.equal(text(await mesh.exportBytes("threemf")), "M.threemf", "the file stays: another kind is written");
  mesh.release();
  const step = await view.open(encode("S"), { digest: "s", stem: "bracket", format: "step" });
  assert.equal(text(await step.exportBytes("xbf", "0.12.0")), "S.xbf@0.12.0");
  assert.equal(text(await step.exportBytes("stl")), "S.stl", "no release is sent with another export");
  step.release();
  assert.deepEqual(opens(log), ["M", "S"]);
  assert.equal(view.stats.failed, 0);
  view.dispose();
});

test("a budget refusal of an export refuses the export alone; one met by a trap reads the document again on its next request", async () => {
  let trapped = false;
  const { createWorker, log } = fakeWorkers({ behave: (message) => {
    if (message.op === "exportBytes" && message.format === "step") return "budget";
    if (message.op === "exportBytes" && message.format === "glb" && !trapped) { trapped = true; return "budgetTrap"; }
    return null;
  } });
  const view = core({ workers: 1, createWorker });
  const doc = await view.open(encode("A"), { digest: "a", stem: "robot" });
  await assert.rejects(doc.exportBytes("step"), error => error.code === VIEW_CORE_TOO_LARGE && /^Writing it as a file of robot/.test(error.message));
  assert.equal(text(await doc.exportBytes("stl")), "A.stl", "the document stays: another export is written");
  await assert.rejects(doc.exportBytes("glb"), error => error.code === VIEW_CORE_TOO_LARGE);
  assert.deepEqual(await doc.fact(0, "face", 2), { kind: "face", ordinal: 2, of: "A" }, "read again in a fresh instance, it answers");
  assert.deepEqual(opens(log), ["A", "A"]);
  assert.equal(view.stats.failed, 0);
  doc.release();
  view.dispose();
});

test("idle parks a document only where reading it again is cheap: a STEP on screen stays open", async () => {
  const { createWorker } = fakeWorkers();
  const view = core({ workers: 1, createWorker, parkMs: () => 20 });
  const step = await view.open(encode("S"), { digest: "s", format: "step" });
  const small = await view.open(encode("X"), { digest: "x" });
  await until(() => small.state === "parked");
  await new Promise(resolve => setTimeout(resolve, 80));
  assert.equal(step.state, "open", "the STEP keeps its instance while the page is shown");
  step.release(); small.release();
  view.dispose();
});

test("a document's instances share the budget, and the page's together stay within twice it", async () => {
  const MB = 2 ** 20;
  const budgets = [];
  const fake = fakeWorkers();
  const createWorker = () => {
    const worker = fake.createWorker();
    const post = worker.postMessage.bind(worker);
    worker.postMessage = (message, transfer) => { if (message.op === "open") budgets.push([text(message.bytes), message.budget]); post(message, transfer); };
    return worker;
  };
  const view = core({ workers: 3, createWorker, budget: 600 * MB, instances: 24 });
  // A large .xbf (100 MB: 500 MB the most its read takes) gets one instance and the whole budget, never helpers.
  const big = new Uint8Array(1); Object.defineProperty(big, "byteLength", { value: 100 * MB });
  Object.defineProperty(big, "slice", { value: () => encode("big") });
  const large = await view.open(big, { digest: "l" });
  await Promise.all(Array.from({ length: 8 }, (_, part) => large.mesh(part)));
  assert.deepEqual(budgets.filter(([name]) => name === "big").map(([, b]) => b / MB), [600], "one instance, the whole budget");
  // Small documents each counted at what the module lets their read take; past twice the budget, the oldest gives way.
  const small = [];
  for (const name of ["a", "b", "c", "d"]) small.push(await view.open(encode(name), { digest: name }));
  const held = budgets.filter(([name]) => name !== "big").map(([, b]) => b);
  assert.ok(held.every(b => b <= 256 * MB + 24), `${held.map(b => Math.round(b / MB))} MB each`);
  assert.equal(large.state, "parked", "600 MB and four of 256 MB pass twice the budget: the one used longest ago gave way");
  for (const doc of [large, ...small]) doc.release();
  view.dispose();
});

test("a document is read by more than one instance only while its copies together take a quarter of the budget", async () => {
  const MB = 2 ** 20;
  // An `.xbf` of `size` MB (named, as the fake reads it, by its copy's text), every one of its twelve parts asked at once.
  const meshedBy = async (size, name) => {
    const { createWorker, log } = fakeWorkers();
    const view = core({ workers: 4, createWorker, budget: 3072 * MB, instances: 24 });
    const bytes = new Uint8Array(1);
    Object.defineProperty(bytes, "byteLength", { value: size * MB });
    Object.defineProperty(bytes, "slice", { value: () => encode(name) });
    const document = await view.open(bytes, { digest: name });
    await Promise.all(Array.from({ length: 12 }, (_, part) => document.mesh(part)));
    const found = [new Set(log.filter(([, op]) => op === "mesh").map(([worker]) => worker)).size, opens(log).length];
    document.release();
    view.dispose();
    return found;
  };
  // 3 GB a desktop's budget, a quarter of it 768 MB, a copy five times the file: four copies of 38 MB, two of 76 MB.
  assert.deepEqual(await meshedBy(38, "s"), [4, 4], "a small one: its home and three helpers, each its own copy");
  assert.deepEqual(await meshedBy(76, "m"), [2, 2], "a larger one: one helper");
  assert.deepEqual(await meshedBy(77, "l"), [1, 1], "past it, one instance: one copy, however many parts wait");
  assert.deepEqual(await meshedBy(166, "xl"), [1, 1]);
  assert.equal(SPREAD_SHARE, 0.25);
});

test("the module's host refuses a module that reports no ABI in its one line, as one of another", async () => {
  const { Core, ViewCoreError } = await import("../../../../libcad/hosts/web/libcad.js");
  await assert.rejects(Core.instantiate(new WebAssembly.Module(EMPTY_MODULE), { log: () => {} }),
    error => error instanceof ViewCoreError && /^the view core module reports no ABI; this host speaks ABI \d+: rebuild the module$/.test(error.message));
});

test("the module's host's refusal of a module that reports no ABI reaches the page across the real Worker, as unavailable", async () => {
  // The host's own worker.js in a Node thread, `self` its port: the boundary a page's module Worker is.
  const { Worker } = await import("node:worker_threads");
  const script = new URL("../../../../libcad/hosts/web/worker.js", import.meta.url).href;
  const boot = `const { parentPort } = require("node:worker_threads");
    globalThis.self = { postMessage: (message, transfer) => parentPort.postMessage(message, transfer),
      set onmessage(handler) { parentPort.on("message", data => handler({ data })); } };
    import(${JSON.stringify(script)});`;
  const started = [];
  class ThreadWorker {
    constructor() {
      this.thread = new Worker(boot, { eval: true });
      this.thread.on("message", data => this.onmessage?.({ data }));
      this.thread.on("error", error => this.onerror?.({ message: error.message, preventDefault() {} }));
      started.push(this.thread);
    }
    postMessage(message, transfer) { this.thread.postMessage(message, transfer); }
    terminate() { this.thread.terminate(); }
  }
  const view = core({ createWorker: () => new ThreadWorker() });
  await assert.rejects(view.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE
      && /its module was refused \(the view core module reports no ABI; this host speaks ABI \d+: rebuild the module\)\./.test(error.message));
  view.dispose();
  await Promise.all(started.map(thread => thread.terminate()));
});
