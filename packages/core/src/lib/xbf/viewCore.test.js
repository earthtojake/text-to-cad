// The page's view core over Workers that speak the module's web host protocol (`packages/viewcore/hosts/web/worker.js`):
// here a stand-in that answers each op from a document's "parts", and can be told to fault, so the pool's scheduling,
// its sharing of documents, its recovery and its refusals are pinned without the module (the browser suite runs it).
import assert from "node:assert/strict";
import test from "node:test";

import { VIEW_CORE_ABI, VIEW_CORE_TOO_LARGE, VIEW_CORE_UNAVAILABLE, probeViewCore, createViewCore, defaultViewCoreWorkers } from "./viewCore.js";

// The smallest module there is: a header, no sections. It compiles; nothing here instantiates it.
const EMPTY_MODULE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]);

/** Workers of the host's protocol, all their messages in `log` as `[worker, op, ...]`; `faults` makes an op fault once. */
function fakeWorkers({ abi = VIEW_CORE_ABI, faults = [], delayMs = 1 } = {}) {
  const log = [];
  const workers = [];
  let next = 0;
  class FakeWorker {
    constructor() {
      this.at = next++;
      this.docs = new Map();
      this.ended = false;
      workers.push(this);
      setTimeout(() => this.onmessage?.({ data: { ready: true } }), 0);
    }
    postMessage(message) {
      const { id, op } = message;
      log.push([this.at, op, ...(op === "mesh" ? [message.part] : [])]);
      const reply = (data) => setTimeout(() => { if (!this.ended) this.onmessage?.({ data: { id, ...data } }); }, delayMs);
      if (op === "init") return reply({ ok: true, result: { abi, memoryBytes: 16 << 20 } });
      if (op === "open") {
        const doc = this.docs.size + 1 + 100 * this.at;
        this.docs.set(doc, new TextDecoder().decode(message.bytes));
        return reply({ ok: true, result: { doc } });
      }
      if (op === "close") { this.docs.delete(message.doc); return reply({ ok: true, result: null }); }
      if (op === "memory") return reply({ ok: true, result: { memoryBytes: 16 << 20 } });
      if (!this.docs.has(message.doc)) return reply({ ok: false, error: `no such doc ${message.doc}`, gone: true });
      const fault = faults.findIndex(found => found(message, this));
      if (fault >= 0) {
        faults.splice(fault, 1);
        // The module started again: every document it held is gone.
        this.docs.clear();
        return reply({ ok: false, error: "the view core faulted (unreachable)", fault: true });
      }
      const name = this.docs.get(message.doc);
      if (op === "mesh") return reply({ ok: true, result: new TextEncoder().encode(`${name}#${message.part}`), ms: 2 });
      if (op === "structureBytes") return reply({ ok: true, result: new TextEncoder().encode(JSON.stringify({ name })) });
      if (op === "fact") return reply({ ok: true, result: { kind: message.kind, ordinal: message.ordinal, of: name } });
      return reply({ ok: false, error: `unknown op ${op}` });
    }
    terminate() { this.ended = true; log.push([this.at, "terminate"]); }
  }
  return { createWorker: () => new FakeWorker(), log, workers };
}

const load = async () => ({ id: "c0ffee", wasm: async () => EMPTY_MODULE });
// Node starts no Worker from a blob URL: the policy probe is the browser suite's.
const allowed = async () => null;
const text = bytes => new TextDecoder().decode(bytes);
const until = async (condition, ms = 10_000) => {
  for (const end = Date.now() + ms; !condition() && Date.now() < end;) await new Promise(resolve => setTimeout(resolve, 2));
  assert.ok(condition(), "the condition was met in time");
};

test("a device's Workers: one fewer than its cores, at most four, one where it says it has 2 GB or less", () => {
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 8, deviceMemory: 8 }), 4);
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 4 }), 3);
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 2, deviceMemory: 4 }), 1);
  assert.equal(defaultViewCoreWorkers({ hardwareConcurrency: 8, deviceMemory: 2 }), 1);
  assert.equal(defaultViewCoreWorkers({}), 1, "a device that says nothing: two cores");
});

test("a document is opened once, its parts meshed by as many Workers as wait, and a Worker only meshing lets it go", async () => {
  const { createWorker, log } = fakeWorkers();
  const core = createViewCore({ probe: allowed, load, workers: 3, createWorker, idleMs: 20 });
  assert.equal(await core.id(), "c0ffee", "named by its manifest before its module is fetched");
  const bytes = new TextEncoder().encode("doc-a");
  const [one, two] = await Promise.all([core.open(bytes, { digest: "a", stem: "a" }), core.open(bytes, { digest: "a", stem: "a" })]);
  assert.equal(log.filter(([, op]) => op === "open").length, 1, "two readers of the same bytes: one document");
  assert.equal(text(await one.structureBytes()), JSON.stringify({ name: "doc-a" }));
  const parts = Array.from({ length: 12 }, (_, at) => at);
  const meshes = await Promise.all(parts.map(part => one.mesh(part)));
  assert.deepEqual(meshes.map(buffer => text(buffer)), parts.map(part => `doc-a#${part}`));
  assert.ok(meshes.every(buffer => buffer instanceof ArrayBuffer), "each an ArrayBuffer of its own");
  const meshedBy = new Set(log.filter(([, op]) => op === "mesh").map(([worker]) => worker));
  assert.deepEqual([...meshedBy].sort(), [0, 1, 2], "spread over the Workers asked for");
  assert.equal(core.stats.peakWorkers, 3);
  // Idle, the Workers that only meshed end; the first keeps the document its readers hold.
  await until(() => core.workers === 1);
  assert.deepEqual(log.filter(([, op]) => op === "close").map(([worker]) => worker).sort(), [1, 2], "each let its copy go");
  assert.deepEqual(log.filter(([, op]) => op === "terminate").map(([worker]) => worker).sort(), [1, 2]);
  // A pick is the first Worker's.
  assert.deepEqual(await two.fact(3, "edge", 7), { kind: "edge", ordinal: 7, of: "doc-a" });
  one.release();
  assert.equal(log.filter(([worker, op]) => op === "close" && worker === 0).length, 0, "one reader still holds it");
  two.release();
  await until(() => log.some(([worker, op]) => op === "close" && worker === 0));
  await until(() => core.workers === 0);
  core.dispose();
});

test("a few parts are meshed where the document is open: no Worker is started to open it again for them", async () => {
  const { createWorker, log } = fakeWorkers();
  const core = createViewCore({ probe: allowed, load, workers: 4, createWorker, idleMs: 1000 });
  const opened = await core.open(new TextEncoder().encode("doc-b"), { digest: "b" });
  await Promise.all([0, 1, 2].map(part => opened.mesh(part)));
  assert.deepEqual(new Set(log.filter(([, op]) => op === "mesh").map(([worker]) => worker)), new Set([0]));
  assert.equal(core.stats.workersStarted, 1);
  opened.release();
  core.dispose();
});

test("small documents are homed one to a Worker, each opened once: a board's many models are not held in every Worker", async () => {
  const { createWorker, log } = fakeWorkers();
  const core = createViewCore({ probe: allowed, load, workers: 3, createWorker, idleMs: 20 });
  const models = await Promise.all(Array.from({ length: 6 }, (_, at) => core.open(new TextEncoder().encode(`model-${at}`), { digest: `m${at}`, format: "step" })));
  await Promise.all(models.map(model => Promise.all([0, 1].map(part => model.mesh(part)))));
  const opens = log.filter(([, op]) => op === "open");
  assert.equal(opens.length, 6, "each model opened once, in one Worker");
  assert.deepEqual([...new Set(opens.map(([worker]) => worker))].sort(), [0, 1, 2], "spread over the Workers");
  for (const model of models) model.release();
  await until(() => core.workers === 0);
  assert.equal(log.filter(([, op]) => op === "close").length, 6);
  core.dispose();
});

test("a STEP is meshed where it was read, however many of its parts wait: reading it again costs more than meshing", async () => {
  const { createWorker, log } = fakeWorkers();
  const core = createViewCore({ probe: allowed, load, workers: 4, createWorker });
  const opened = await core.open(new TextEncoder().encode("plant"), { digest: "p", format: "step" });
  await Promise.all(Array.from({ length: 12 }, (_, part) => opened.mesh(part)));
  assert.equal(log.filter(([, op]) => op === "open").length, 1);
  assert.deepEqual(new Set(log.filter(([, op]) => op === "mesh").map(([worker]) => worker)), new Set([0]));
  opened.release();
  core.dispose();
});

test("a STEP larger than the device's memory lets the core read is refused before it is read, saying so", async () => {
  const { createWorker, log } = fakeWorkers();
  const core = createViewCore({ probe: allowed, load, createWorker });
  const huge = new Uint8Array(1); Object.defineProperty(huge, "byteLength", { value: 2 ** 30 });
  await assert.rejects(core.open(huge, { digest: "h", stem: "plant.step", format: "step" }),
    error => error.code === VIEW_CORE_TOO_LARGE && /plant\.step is too large for this browser to read \(1024\.0 MB of STEP\)/.test(error.message));
  assert.equal(log.some(([, op]) => op === "open"), false);
  core.dispose();
});

test("a Worker whose module faulted opens the document again and is asked once more; a second fault is the document's", async () => {
  const faults = [message => message.op === "mesh" && message.part === 2];
  const { createWorker, log } = fakeWorkers({ faults });
  const core = createViewCore({ probe: allowed, load, workers: 1, createWorker });
  const opened = await core.open(new TextEncoder().encode("doc-c"), { digest: "c", stem: "bracket" });
  assert.equal(text(await opened.mesh(2)), "doc-c#2", "answered after the document was opened again");
  assert.equal(log.filter(([, op]) => op === "open").length, 2);
  assert.equal(core.stats.recovered, 1);
  // A request that faults the module every time: refused, saying the document cannot be read here, never looped on.
  faults.push(message => message.op === "fact", message => message.op === "fact");
  await assert.rejects(opened.fact(0, "face", 1), error => error.unreadable === true
    && /bracket cannot be read in this page: the viewer's CAD reader faulted on it again/.test(error.message));
  // And the next request opens it again, as a fresh start.
  assert.deepEqual(await opened.fact(0, "face", 1), { kind: "face", ordinal: 1, of: "doc-c" });
  opened.release();
  core.dispose();
});

test("a document a Worker no longer holds is opened there again, once however many calls heard it", async () => {
  const { createWorker, log, workers } = fakeWorkers();
  const core = createViewCore({ probe: allowed, load, workers: 1, createWorker });
  const opened = await core.open(new TextEncoder().encode("doc-d"), { digest: "d" });
  workers[0].docs.clear();
  const answers = await Promise.all([opened.fact(0, "face", 1), opened.fact(0, "face", 2), opened.mesh(0)]);
  assert.deepEqual(answers.slice(0, 2).map(found => found.ordinal), [1, 2]);
  assert.equal(log.filter(([, op]) => op === "open").length, 2, "opened again once");
  opened.release();
  core.dispose();
});

test("a page that cannot run the core has every call refused with one error saying why", async () => {
  const lost = createViewCore({ probe: allowed, load: async () => { throw new Error("404"); }, createWorker: fakeWorkers().createWorker });
  await assert.rejects(lost.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && /cannot run the viewer's CAD reader: its module could not be found \(404\)/.test(error.message));
  assert.equal((await lost.unavailable())?.code, VIEW_CORE_UNAVAILABLE);
  const garbled = createViewCore({ probe: allowed, load: async () => ({ id: "x", wasm: async () => new Uint8Array([1, 2, 3]) }), createWorker: fakeWorkers().createWorker });
  await assert.rejects(garbled.open(new Uint8Array([1]), { digest: "x" }), error => error.code === VIEW_CORE_UNAVAILABLE && /did not compile/.test(error.message));
  const other = createViewCore({ probe: allowed, load, createWorker: fakeWorkers({ abi: VIEW_CORE_ABI + 1 }).createWorker });
  await assert.rejects(other.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && new RegExp(`ABI ${VIEW_CORE_ABI + 1}, this page ${VIEW_CORE_ABI}`).test(error.message));
  for (const core of [lost, garbled, other]) core.dispose();
});

test("a Worker that does not start (a page whose policy refuses it) refuses what was asked of it", async () => {
  class Refused {
    constructor() { setTimeout(() => this.onerror?.({ message: "refused by the page's policy", preventDefault() {} }), 0); }
    postMessage() {}
    terminate() {}
  }
  const core = createViewCore({ probe: allowed, load, createWorker: () => new Refused() });
  await assert.rejects(core.open(new Uint8Array([1]), { digest: "x" }),
    error => error.code === VIEW_CORE_UNAVAILABLE && /its Worker stopped \(refused by the page's policy\)/.test(error.message));
  core.dispose();
});

test("a page whose policy refuses WebAssembly or a Worker is told so before any module is fetched", async () => {
  let fetched = 0;
  const counting = async () => ({ id: "x", wasm: async () => { fetched += 1; return EMPTY_MODULE; } });
  const refusing = { compile: async () => { throw new Error("Refused to compile or instantiate WebAssembly module because 'wasm-unsafe-eval' is not allowed"); } };
  assert.deepEqual(await probeViewCore({ WebAssembly: refusing, Worker: class {} }),
    { blocked: "wasm", detail: "Refused to compile or instantiate WebAssembly module because 'wasm-unsafe-eval' is not allowed" });
  class Refused { constructor() { throw new DOMException("refused by worker-src", "SecurityError"); } }
  assert.equal((await probeViewCore({ WebAssembly, Worker: Refused })).blocked, "worker");
  const core = createViewCore({ load: counting, createWorker: fakeWorkers().createWorker, probe: () => probeViewCore({ WebAssembly: refusing }) });
  await assert.rejects(core.open(new Uint8Array([1]), { digest: "x" }), error => error.code === VIEW_CORE_UNAVAILABLE && error.blocked === "wasm"
    && /this page does not allow WebAssembly to run/.test(error.message));
  assert.equal(fetched, 0, "not a byte of the module fetched");
  core.dispose();
});
