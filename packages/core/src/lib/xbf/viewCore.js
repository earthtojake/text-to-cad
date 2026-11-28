// The view core in this page: the WebAssembly module (`packages/viewcore`, OCCT inside) that reads a document's
// `.xbf` and answers what the viewer draws and asks of it -- its structure, each part's mesh, an element's facts, a
// part's groups, the document as a STEP, an STL, a 3MF or a GLB -- run in Workers (the module's web host,
// `packages/viewcore/hosts/web/worker.js`, and its protocol).
//
// One per page (a CAD client's): the module is fetched and compiled once (`load`), and every Worker is handed the
// compiled module. A document is opened by its bytes (`open`), once however many readers hold it (by its SHA-256 and
// the name it is read under), and each reader lets go of it (`release`). The first Worker holds every open document
// and answers everything but meshing; a document's parts are meshed by as many Workers as there are parts waiting,
// up to `workers`, each taking the next part when it is done with one, and a Worker that was only meshing lets the
// document go when its parts are done, and ends once it holds nothing (`IDLE_MS`), so a page holds one copy of a
// document between builds. A call the module faults on (a trap: the Worker starts the module again, and every
// document it held is gone) or that names a document the Worker no longer holds is made again once, after the
// document is opened there again.
//
// A browser that cannot run it -- no WebAssembly, no module Workers, a page whose policy refuses either, a module of
// another ABI -- has every call refused with one error (`VIEW_CORE_UNAVAILABLE`), which the view says as it is.

/** @typedef {ReturnType<typeof createViewCore>} ViewCore */

/** A page that cannot run the view core: its error's `code`. */
export const VIEW_CORE_UNAVAILABLE = "view-core-unavailable";
/** How long a Worker that holds nothing, or only documents nothing reads, is kept before it ends. */
export const VIEW_CORE_IDLE_MS = 15_000;
/** The ABI this page speaks (`packages/viewcore/include/viewcore.h`'s VC_ABI_VERSION). */
export const VIEW_CORE_ABI = 3;

// How many of a document's parts must be waiting before another Worker opens it to mesh them.
const SPREAD_QUEUE = 4;
/** A document too large for this browser's memory: its error's `code`. */
export const VIEW_CORE_TOO_LARGE = "view-core-too-large";
// How much memory reading a STEP takes, as a multiple of its size (measured: 22.9 MiB read at a 147 MB peak).
export const STEP_MEMORY_FACTOR = 7;
// The most memory one Worker's module may take: wasm32's 4 GiB, and no more than half what the device says it has.
const memoryLimit = (device = globalThis.navigator) => Math.min(4 * 2 ** 30, (Number(device?.deviceMemory) || 8) * 2 ** 30 / 2);
// A module that ran out of memory says so in its own words (a failed allocation, a growth refused).
const outOfMemory = error => /out of memory|bad_alloc|Cannot enlarge memory|could not allocate|Aborted\(OOM\)/i.test(String(error?.message || error));
const KIND = Object.freeze({ face: "face", edge: "edge", vertex: "vertex" });

const now = () => (typeof performance === "undefined" ? Date.now() : performance.now());
const abortError = () => new DOMException("The operation was aborted.", "AbortError");

/** The browsers that run the view core (`packages/viewcore`'s floor: its modules' exceptions, and a module Worker). */
export const VIEW_CORE_BROWSERS = "Chrome or Edge 95, Firefox 114, Safari 15.2 or later";

/** The page cannot run the core, saying why (`detail`) and what it needs, in words a person can act on. */
export function viewCoreUnavailable(detail, cause) {
  return Object.assign(new Error(`This browser cannot run the viewer's CAD reader: ${detail} It needs WebAssembly in a `
    + `module Worker, as ${VIEW_CORE_BROWSERS} give, in a page that allows them.`), { code: VIEW_CORE_UNAVAILABLE, ...(cause ? { cause } : {}) });
}

/**
 * How many Workers mesh a document's parts at once, by what the device says of itself: one fewer than its cores
 * (the page's own thread draws), at most 4 (past which more Workers mostly cost memory: each holds its own copy of
 * the document), and 1 on a device that says it has 2 GB or less.
 * @param {{ hardwareConcurrency?: number, deviceMemory?: number } | undefined} device
 */
export function defaultViewCoreWorkers(device = globalThis.navigator) {
  const cores = Number(device?.hardwareConcurrency) || 2;
  const memory = Number(device?.deviceMemory) || 8;
  if (memory <= 2) return 1;
  return Math.max(1, Math.min(4, cores - 1));
}

// The smallest module there is (a header, no sections), and a Worker that only says it started: what the page's
// policy is asked with before any module is fetched.
const PROBE_MODULE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]);
const PROBE_WORKER = "postMessage(1);";
const PROBE_MS = 5000;

/**
 * Whether this page may run the view core: null, or what its policy refuses (`blocked`: `wasm`, compiling
 * WebAssembly; `worker`, starting a module Worker from a blob, as the CAD app's build starts every Worker), with
 * the browser's words (`detail`). Asked once, cheaply (an 8-byte module, a one-line Worker), before a module's
 * megabytes are fetched: a frame whose policy lacks `'wasm-unsafe-eval'` (an MCP Apps host's default) refuses the
 * first. A Worker refused with WebAssembly allowed is as good as refused: the core run on the page's own thread
 * would hold a large model's view still for seconds.
 */
export async function probeViewCore({ WebAssembly: wasm = globalThis.WebAssembly, Worker: WorkerImpl = globalThis.Worker } = {}) {
  if (typeof wasm?.compile !== "function") return { blocked: "wasm", detail: "it has no WebAssembly." };
  try { await wasm.compile(PROBE_MODULE); } catch (error) { return { blocked: "wasm", detail: String(error?.message || error) }; }
  if (typeof WorkerImpl !== "function") return { blocked: "worker", detail: "it runs no Workers." };
  let url = null;
  let worker = null;
  try {
    url = URL.createObjectURL(new Blob([PROBE_WORKER], { type: "text/javascript" }));
    worker = new WorkerImpl(url, { type: "module" });
    const started = await new Promise((resolve) => {
      const timer = setTimeout(() => resolve("it did not start"), PROBE_MS);
      worker.onmessage = () => { clearTimeout(timer); resolve(""); };
      worker.onerror = (event) => { clearTimeout(timer); event?.preventDefault?.(); resolve(event?.message || "it could not start"); };
    });
    return started ? { blocked: "worker", detail: started } : null;
  } catch (error) {
    return { blocked: "worker", detail: String(error?.message || error) };
  } finally {
    worker?.terminate();
    if (url) URL.revokeObjectURL(url);
  }
}

/** A Worker of the module's web host: bundled by the page's build (the CAD app's makes it a blob worker). */
const startWorker = () => new Worker(new URL("../../../../viewcore/hosts/web/worker.js", import.meta.url), { type: "module" });

/** The module compiled: streamed where `wasm` is a response the server typed as WebAssembly, else from its bytes. */
async function compile(wasm) {
  if (typeof Response !== "undefined" && wasm instanceof Response) {
    if (!wasm.ok) throw new Error(`the module's request answered ${wasm.status}`);
    const typed = (wasm.headers.get("content-type") || "").split(";")[0].trim() === "application/wasm";
    return typed && WebAssembly.compileStreaming ? WebAssembly.compileStreaming(wasm) : WebAssembly.compile(await wasm.arrayBuffer());
  }
  return WebAssembly.compile(wasm);
}

/**
 * The page's view core.
 * @param {object} options
 * @param {() => Promise<{ id: string, wasm: () => Promise<Response | ArrayBuffer | Uint8Array> }>} options.load
 *   The module: `id` names its build (its SHA-256, as its manifest says: what a cache of its answers is kept
 *   under, known before the module is fetched), `wasm` fetches its bytes.
 * @param {number} [options.workers]  The most Workers meshing at once (`defaultViewCoreWorkers`).
 * @param {() => Worker} [options.createWorker]  A Worker of the module's web host.
 * @param {number} [options.idleMs]
 * @param {() => Promise<{ blocked: string, detail: string } | null>} [options.probe]  What the page's policy refuses
 *   (`probeViewCore`).
 */
export function createViewCore({ load, workers: most = defaultViewCoreWorkers(), createWorker = startWorker,
  idleMs = VIEW_CORE_IDLE_MS, probe = probeViewCore } = {}) {
  const limit = Math.max(1, Math.min(16, Math.floor(Number(most) || 1)));
  const stats = { compileMs: null, workersStarted: 0, peakWorkers: 0, meshes: 0, meshCoreMs: 0, recovered: 0, opened: 0,
    readyMs: null, openMs: null, openCoreMs: null };
  const createdAt = now();
  let compiled = null;
  let described = null;
  let disposed = false;
  /** @type {Array<ReturnType<typeof workerState>>} */
  const lanes = [];
  /** Open documents, by their bytes' digest and name. */
  const documents = new Map();
  const queue = [];
  let nextRequest = 1;
  let nextHandle = 1;

  const supported = () => {
    if (typeof WebAssembly !== "object" || typeof WebAssembly.compile !== "function") return "it has no WebAssembly.";
    if (typeof Worker !== "function" && createWorker === startWorker) return "it runs no Workers.";
    return "";
  };
  let probed = null;
  /** What this page's policy refuses, asked once: null, or the error every call is refused with. */
  const refusal = () => probed || (probed = Promise.resolve(probe()).then((refused) => (refused ? Object.assign(viewCoreUnavailable(
    refused.blocked === "wasm" ? `this page does not allow WebAssembly to run (${refused.detail}).`
      : `this page does not allow its Worker to start (${refused.detail}).`), { blocked: refused.blocked }) : null)));
  /** What the module is (its manifest), read once. */
  const describe = () => described || (described = (async () => {
    try { return await load(); } catch (error) { throw viewCoreUnavailable(`its module could not be found (${error?.message || error}).`, error); }
  })());
  /** The module, compiled once; a failure is the page's for good (it is the same module next time). */
  const module = () => compiled || (compiled = (async () => {
    const missing = supported();
    if (missing) throw viewCoreUnavailable(missing);
    // The page's policy, asked before a byte of the module is fetched.
    const refused = await refusal();
    if (refused) throw refused;
    const loaded = await describe();
    const started = now();
    let wasm;
    try { wasm = await loaded.wasm(); } catch (error) { throw viewCoreUnavailable(`its module could not be fetched (${error?.message || error}).`, error); }
    try {
      const made = await compile(wasm);
      stats.compileMs = Math.round(now() - started);
      return { id: String(loaded.id || ""), module: made };
    } catch (error) {
      // A page whose policy allows no compiling of WebAssembly says so here (a CompileError, or the policy's own).
      throw viewCoreUnavailable(`its module did not compile (${error?.message || error}).`, error);
    }
  })());

  function workerState() {
    const worker = createWorker();
    stats.workersStarted += 1;
    const lane = { worker, pending: new Map(), docs: new Map(), meshing: 0, ended: false, timer: null, index: lanes.length };
    let loaded;
    lane.loaded = new Promise((resolve, reject) => { loaded = { resolve, reject }; });
    // A Worker can fail before anything waits on it: its failure is said to whoever asks it next.
    lane.loaded.catch(() => {});
    worker.onmessage = (event) => {
      const data = event.data;
      if (data?.ready === true) { loaded.resolve(); return; }
      const waiting = lane.pending.get(data?.id);
      if (!waiting) return;
      lane.pending.delete(data.id);
      if (data.ok) waiting.resolve(data);
      else waiting.reject(Object.assign(new Error(`the viewer's CAD reader: ${data.error}`), { fault: data.fault === true, gone: data.gone === true }));
    };
    worker.onerror = (event) => {
      event?.preventDefault?.();
      // A Worker that did not start (a page whose policy refuses it) or that died: everything asked of it fails.
      const failure = viewCoreUnavailable(`its Worker stopped (${event?.message || "it could not start"}).`);
      loaded.reject(failure);
      end(lane, failure);
    };
    lane.ready = (async () => {
      const { module: made } = await module();
      await lane.loaded;
      const init = await send(lane, { op: "init", module: made });
      const abi = init.result?.abi;
      if (abi !== undefined && abi !== VIEW_CORE_ABI) throw viewCoreUnavailable(`its module speaks ABI ${abi}, this page ${VIEW_CORE_ABI}.`);
      lane.memoryBytes = init.result?.memoryBytes ?? null;
      if (stats.readyMs === null) stats.readyMs = Math.round(now() - createdAt);
      lane.capabilities = Array.isArray(init.result?.capabilities) ? init.result.capabilities : null;
      return lane;
    })();
    lane.ready.catch(() => {});
    lanes.push(lane);
    stats.peakWorkers = Math.max(stats.peakWorkers, lanes.length);
    return lane;
  }

  function send(lane, message, transfer = []) {
    if (lane.ended) return Promise.reject(lane.ended);
    return new Promise((resolve, reject) => {
      const id = nextRequest++;
      lane.pending.set(id, { resolve, reject });
      lane.loaded.then(() => lane.worker.postMessage({ id, ...message }, transfer), reject);
    });
  }

  function end(lane, reason = abortError()) {
    if (lane.ended) return;
    lane.ended = reason;
    clearTimeout(lane.timer);
    lane.worker.terminate();
    for (const waiting of lane.pending.values()) waiting.reject(reason);
    lane.pending.clear();
    lane.docs.clear();
    const at = lanes.indexOf(lane);
    if (at >= 0) lanes.splice(at, 1);
  }

  /** A document this page cannot read: the module faulted on it (`how`), as `cause` says. */
  const unreadable = (entry, cause, how) => Object.assign(new Error(`${entry.stem || "This document"} cannot be read in this page: `
    + `the viewer's CAD reader faulted on it ${how} (${cause?.message || cause})`), { unreadable: true, fault: true, cause });

  /** A document larger than this browser's memory lets the core read: said as such, with its size. */
  const tooLarge = (entry, cause) => Object.assign(new Error(`${entry.stem || "This document"} is too large for this browser to read `
    + `(${(entry.bytes.byteLength / 2 ** 20).toFixed(1)} MB${entry.format === "step" ? " of STEP" : ""}): the viewer's CAD reader ran out of memory.`),
  { code: VIEW_CORE_TOO_LARGE, cause });

  /** The document `entry` open on `lane`: its id there, opened (from a copy of its bytes) where it is not. */
  function openOn(lane, entry) {
    let held = lane.docs.get(entry.key);
    if (!held) {
      held = lane.ready.then(async () => {
        const copy = entry.bytes.slice();
        try {
          if (entry.format === "step" && lane.capabilities && !lane.capabilities.includes("step")) {
            throw viewCoreUnavailable("its module reads no STEP (this page loaded the one without it).");
          }
          const asked = now();
          const opened = await send(lane, { op: "open", bytes: copy, stem: entry.stem, format: entry.format }, [copy.buffer]);
          stats.opened += 1;
          stats.openMs = Math.round(now() - asked);
          stats.openCoreMs = Math.round(opened.ms || 0);
          return opened.result.doc;
        } catch (error) {
          if (outOfMemory(error)) throw tooLarge(entry, error);
          throw error?.fault ? unreadable(entry, error, "as it was opened") : error;
        }
      });
      const docs = lane.docs;
      docs.set(entry.key, held);
      held.catch(() => { if (docs.get(entry.key) === held) docs.delete(entry.key); });
    }
    return held;
  }

  /**
   * `op` on `entry` on `lane`; made again once where the Worker faulted (it started its module again, and holds
   * none of the documents it held) or no longer holds the document. A second fault is the document's: unreadable.
   */
  async function call(lane, entry, op, args = {}) {
    for (let attempt = 0; ; attempt += 1) {
      const docs = lane.docs;
      const doc = await openOn(lane, entry);
      try {
        return await send(lane, { op, doc, ...args });
      } catch (error) {
        if (!(error?.fault || error?.gone) || lane.ended) throw error;
        if (attempt > 0) throw error.fault ? unreadable(entry, error, "again") : error;
        // Every document the Worker held is gone with its module: a new map, once however many calls heard it.
        if (lane.docs === docs) lane.docs = new Map();
        stats.recovered += 1;
      }
    }
  }

  /**
   * The Worker a document is homed on, where it stays open while a reader holds it and where everything but meshing
   * is asked: the one that holds the fewest documents, a new one while there are fewer than `limit` and every one
   * holds some (so a board's many small models are spread over the Workers, one copy of each).
   */
  function home(entry) {
    if (entry.home && !entry.home.ended) return entry.home;
    const held = lane => [...lane.docs.keys()].filter(key => documents.has(key)).length;
    let lane = lanes.filter(each => !each.ended).sort((a, b) => held(a) - held(b))[0];
    if (!lane || (held(lane) > 0 && lanes.length < limit)) lane = workerState();
    entry.home = lane;
    return lane;
  }

  function idle(lane) {
    clearTimeout(lane.timer);
    lane.timer = setTimeout(() => {
      if (lane.ended || lane.pending.size || lane.meshing) return;
      // A Worker keeps what readers hold; one that holds nothing a reader holds lets it go, and ends.
      if ([...documents.values()].some(entry => entry.home === lane)) return;
      end(lane);
    }, idleMs);
  }

  /**
   * The next waiting part to the next free Worker: its document's home, or a Worker that already holds the document,
   * else another (opening the document there) only while that document has `SPREAD_QUEUE` parts waiting, so a small
   * document is never opened twice to mesh it, and never a STEP (measured on a 22.9 MB STEP of 245 parts: read once
   * and meshed in one Worker, 8.7 s and 193 MB; read again in three, 15.9 s and 193 MB in each).
   */
  function pump() {
    for (let at = 0; at < queue.length;) {
      const job = queue[at];
      if (job.signal?.aborted) { queue.splice(at, 1); job.reject(abortError()); continue; }
      const free = lanes.filter(lane => !lane.ended && lane.meshing === 0);
      const waiting = queue.filter(other => other.entry === job.entry).length;
      let lane = free.find(each => each === home(job.entry)) || free.find(each => each.docs.has(job.entry.key));
      // A STEP is never opened twice: reading it again (seconds, and its memory once more) costs more than its parts.
      if (!lane && waiting >= SPREAD_QUEUE && job.entry.format !== "step") lane = free[0] || (lanes.length < limit ? workerState() : null);
      if (!lane) { at += 1; continue; }
      queue.splice(at, 1);
      lane.meshing += 1;
      clearTimeout(lane.timer);
      call(lane, job.entry, "mesh", { part: job.part }).then((reply) => {
        stats.meshes += 1;
        stats.meshCoreMs += reply.ms || 0;
        job.resolve(reply.result);
      }, job.reject).finally(() => {
        lane.meshing -= 1;
        // A Worker that meshed for a document homed elsewhere lets it go once none of its parts wait.
        if (lane !== job.entry.home && !queue.some(other => other.entry === job.entry)) letGo(lane, job.entry);
        if (lane.meshing === 0) idle(lane);
        pump();
      });
    }
  }

  function letGo(lane, entry) {
    const held = lane.docs.get(entry.key);
    if (!held) return;
    lane.docs.delete(entry.key);
    held.then(doc => send(lane, { op: "close", doc }), () => {}).catch(() => {});
  }

  function release(entry) {
    entry.refs -= 1;
    if (entry.refs > 0) return;
    documents.delete(entry.key);
    for (const lane of [...lanes]) {
      letGo(lane, entry);
      idle(lane);
    }
  }

  return {
    stats,
    /** The module's build (its SHA-256, as its manifest names it): what a cache of its answers is kept under. */
    async id() { return String((await describe()).id || ""); },
    /** Whether this page's policy refuses the core (cheap: no module fetched): null, or the error it is refused with. */
    blocked: () => refusal(),
    /** Whether this page can run the core: null, or the error every call is refused with. */
    async unavailable() { try { await module(); return null; } catch (error) { return error; } },
    /**
     * Open a document by its bytes (kept for as long as a reader holds it: a Worker opens its own copy): an `.xbf`, or
     * with `format: "step"` a STEP file (the step module's). `digest` is their SHA-256 (the reader has it); `stem`
     * names the document where its file does not. A STEP whose reading would take more memory than the device has
     * (about `STEP_MEMORY_FACTOR` times its size) is refused before it is read, saying so.
     */
    async open(bytes, { digest, stem = "", format = "xbf" } = {}) {
      if (disposed) throw abortError();
      const key = `${format}\u0000${digest}\u0000${stem}`;
      let entry = documents.get(key);
      if (!entry) {
        entry = { key, bytes: bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), stem, format, refs: 0, home: null };
        if (format === "step" && entry.bytes.byteLength * STEP_MEMORY_FACTOR > memoryLimit()) throw tooLarge(entry);
        documents.set(key, entry);
      }
      entry.refs += 1;
      try {
        await openOn(home(entry), entry);
      } catch (error) {
        release(entry);
        throw error;
      }
      let released = false;
      const first = op => async (args) => (await call(home(entry), entry, op, args)).result;
      return {
        handle: nextHandle++,
        /** The document's structure (the core's: `vc_structure`), parsed. */
        structure: async () => JSON.parse(new TextDecoder().decode(await first("structureBytes")())),
        /** The structure's bytes, as the core wrote them (what a cache keeps). */
        structureBytes: () => first("structureBytes")(),
        /** Part `part`'s XBM2 buffer (by its index), meshed by the next Worker free. */
        mesh(part, { signal } = {}) {
          if (signal?.aborted) return Promise.reject(abortError());
          return new Promise((resolve, reject) => {
            queue.push({ entry, part, signal, resolve, reject });
            pump();
          }).then(bytes => (bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength ? bytes.buffer : bytes.slice().buffer));
        },
        fact: (part, kind, ordinal) => first("fact")({ part, kind: KIND[kind], ordinal: Number(ordinal) }),
        groups: part => first("groups")({ part }),
        exportBytes: format => first("exportBytes")({ format }),
        release() { if (!released) { released = true; release(entry); } },
      };
    },
    /** Each Worker's memory, now: what the core holds in each (bytes). */
    async memory() {
      return Promise.all(lanes.map(lane => lane.ready.then(() => send(lane, { op: "memory" })).then(reply => reply.result.memoryBytes, () => null)));
    },
    get workers() { return lanes.length; },
    dispose() {
      if (disposed) return;
      disposed = true;
      for (const job of queue.splice(0)) job.reject(abortError());
      for (const lane of [...lanes]) end(lane);
      documents.clear();
    },
  };
}
