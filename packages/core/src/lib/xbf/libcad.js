// The view core in this page: the WebAssembly module (`packages/libcad`, OCCT inside) that reads a document's file
// (an `.xbf` or a STEP) and answers what the viewer draws and asks of it -- its structure, each
// part's mesh, an element's facts, the document as a STEP, an STL, a 3MF or a GLB -- and draws a
// DXF (its drawing, the 2D view's payload), run in Workers (the module's web host,
// `packages/libcad/hosts/web/worker.js`, and its protocol).
//
// One per page (a CAD client's): the module is fetched and compiled once (`load`), its bytes hashed (what a
// cache of its answers is named by), and every Worker is handed the compiled module.
//
// ONE DOCUMENT PER INSTANCE. A Worker holds one instance of the module, and an instance one document: a document's
// bytes may be anyone's, and a damaged file can trap the module or, without trapping, write past what it owns in the
// instance's memory, so no two documents ever share one. A document is opened by its bytes (`open`), once however many
// readers hold it (by its format, SHA-256 and name), in a Worker of its own (its home: everything but meshing is asked
// there); a large `.xbf`'s parts are also meshed by helper Workers, each holding its own copy, while several wait (a
// STEP is never read twice: reading it costs more than its parts; a DXF has no parts: its drawing is made as it opens). A helper lets its copy go when the document's
// parts are done; a home, when the last reader lets the document go. A Worker with no document ends after `IDLE_MS`.
//
// BOUNDED. The page holds at most `defaultViewCoreInstances()` instances (so Workers) at once, chosen from the device's
// memory. A document open but idle -- no request for `VIEW_CORE_PARK_MS` -- gives its instance back (it is parked) and
// keeps its bytes, where reading it again is cheap (an `.xbf` of up to 20 MB); one that costs seconds to read again (a
// STEP, a larger `.xbf`) stays open while the page is shown, and parks once the page is hidden and it has been idle for
// `VIEW_CORE_STEP_PARK_MS`, or under the cap's pressure (below). Its next request opens it
// again in an instance of its own (`state` says `reopening` meanwhile, for a view to say so). A document that needs an
// instance when every one is held takes the one of the document used longest ago with nothing in flight, which is
// parked for it; the document asked of now is never the one taken, nor one whose request is running. With none to
// take, it waits for one to be let go. What makes a reopen cheap stays where it is: the bytes here, the structure and
// meshes in the page's memory, the geometry on screen; only the core's own reading of the file is done again.
//
// FAILURE. A Worker is handed one request at a time, and each request's deadline counts from when it is posted: the
// work it asks for, never the time it waited in line. A deadline grows with the document's size to a ceiling no size
// moves (`DEADLINE_CEILING`); past it the Worker is ended. Each instance is told the most memory it may take: one
// document's instances share the device's budget (`viewCoreBudget`) evenly, and a document is read by more than one
// only while every copy of it together takes no more than a quarter of that budget (`SPREAD_SHARE`): a large document
// is held once and meshed by one Worker, slower and within the page's memory. All the page's instances together stay
// within twice the budget (`PAGE_BUDGET_TIMES`), the document used longest ago with nothing in flight giving its
// instances back past it.
//   Final for the bytes, refused while anything holds that reading: a trap or an answer that is no document's
//   (`VIEW_CORE_UNREADABLE`), more memory than this device lets the reader take (`VIEW_CORE_TOO_LARGE`).
//   Not final, said for the person to Retry: a deadline passed (`VIEW_CORE_STOPPED`) -- never asked again by the page,
//   as the same bytes would run to the same deadline, the person deciding with the elapsed time and Stop on screen.
//   Forgiven once: a Worker the browser ended (lost), which may not happen again -- the document is read again in a
//   fresh instance and what was asked is asked again there; a second loss refuses it (`VIEW_CORE_STOPPED`).
//   A refusal the core answers (a part it would not mesh, an ordinal it does not have) refuses that request alone.
// A failure costs that document alone: its queued parts are refused, its Workers let it go, and no other document is
// touched. A failed document is dropped from those open, so opening it again (a Retry, a reload) reads it afresh. A
// reader that gives up while the document is read (Stop, the view closed) ends its Worker.
//
// A browser that cannot run it -- no WebAssembly, no module Workers, a page whose policy refuses either (asked
// before any of the module is fetched: `probeViewCore`), a module of another ABI -- has every call refused with one
// error (`VIEW_CORE_UNAVAILABLE`), which the view says as it is.
//
// A page of an earlier build than its server has now -- the module its manifest named not served (404, 410), or other
// bytes under its name -- is no fault of the browser's: the need that met it is refused (`VIEW_CORE_STALE`), the
// page's window is told (`VIEW_CORE_STALE_EVENT`, for a host to reload into the build it has), and the next need asks
// for the module again. A fetch that failed is asked again the same way.

import { perfEnabled } from "../viewer/perfMarks.js";
import { normalizeViewerOrigin, viewerOriginUrl } from "../origin.js";
import { createBrowserStore } from "../browserStore.js";

/** @typedef {ReturnType<typeof createViewCore>} ViewCore */

/** A page that cannot run the view core: its error's `code`. */
export const VIEW_CORE_UNAVAILABLE = "view-core-unavailable";
/** A document too large for this browser's memory: its error's `code`. */
export const VIEW_CORE_TOO_LARGE = "view-core-too-large";
/** A document the core faulted on (its bytes damaged, or a fault of the core's): its error's `code`. */
export const VIEW_CORE_UNREADABLE = "view-core-unreadable";
/** A page of an earlier build than its server has now: the module its manifest named is not served, or is not those
 * bytes (a deploy, a rebuild under a running server). Its error's `code`; the remedy is a reload, never another
 * browser, and asking again may work (the server back on that build). */
export const VIEW_CORE_STALE = "view-core-stale";
/** The event the page's window is sent when a need of the module meets a stale build (`VIEW_CORE_STALE`): a host
 * reloads into the build its server has now, as for a chunk of an old build (`apps/web`'s `staleBuild.js`). */
export const VIEW_CORE_STALE_EVENT = "cad:view-core-stale";
/** A document whose Worker stopped (a deadline passed, the browser ended it): its error's `code`; opening it again may work. */
export const VIEW_CORE_STOPPED = "view-core-stopped";
/** How long a Worker that holds no document is kept before it ends. */
export const VIEW_CORE_IDLE_MS = 15_000;
/** How long a document with no request keeps its instance before it is parked (reopened on its next request). */
export const VIEW_CORE_PARK_MS = 30_000;
/** The same for a STEP, whose read in the core costs seconds where an `.xbf`'s costs a fraction of one. */
export const VIEW_CORE_STEP_PARK_MS = 120_000;
// The largest `.xbf` parked by idleness while the page is shown: it opens at about 0.05 s a MB, so a second at most.
const CHEAP_REOPEN_BYTES = 20 * 2 ** 20;
/** The ABI this page speaks (`packages/libcad/include/libcad.h`'s CAD_ABI_VERSION). */
export const VIEW_CORE_ABI = 4;
// How many of a document's parts must be waiting before a helper Worker opens a copy of it to mesh them.
const SPREAD_QUEUE = 4;
// A document is refused before it is read only where even the least its reading takes passes the budget: by the
// module's own measure (its README, "Memory"), a STEP cannot fit where 16 MB plus 4.5 times its size passes the budget,
// an `.xbf` where 16 MB plus 4 times its size does; neither refuses a file that would fit, and the module refuses the
// rest as it reads. A DXF's read holds its tags and its drawing at once, measured at 3.5 to 47 times its size: the
// least of that.
export const OPEN_MEMORY_FACTOR = Object.freeze({ step: 4.5, xbf: 4, dxf: 3.5 });
const OPEN_MEMORY_BASE = 16 * 2 ** 20;
/** The least memory reading a document of `bytes` bytes takes, by its format. */
export const leastOpenMemory = (bytes, format = "xbf") => OPEN_MEMORY_BASE + (OPEN_MEMORY_FACTOR[format] ?? OPEN_MEMORY_FACTOR.xbf) * bytes;
// What the module lets one read of each format take at most (its README, "Memory"): 256 MiB plus this many times the
// file's size.
const READ_BUDGET_FACTOR = Object.freeze({ step: 16, xbf: 24, dxf: 32 });
// A read whose least need is more than this share of the budget runs close to the device's memory: the module then
// lets go of what it can make again and tries again rather than refusing, so it may take minutes, and is said so.
export const NEAR_BUDGET_SHARE = 0.5;
// The most an `.xbf`'s read takes, as a multiple of its size (the module's measure: 4.4 to 5.0): what each copy of a
// document a helper Worker opens costs the page.
const XBF_MOST_FACTOR = 5;
/**
 * The share of the budget every copy of one document may take together before it is read by one instance alone. The
 * budget is the most one instance may take before the module refuses, not what the device has to spare: three copies
 * of a 166 MB `.xbf` are 2.5 GB, within a desktop's 3 GB budget and more than a tab keeps. At a quarter, a desktop
 * reads an `.xbf` of up to 38 MB in four instances, up to 76 MB in two, and a larger one in one; a phone (512 MB) reads
 * one of up to 12 MB in two.
 */
export const SPREAD_SHARE = 0.25;
// What every instance of the page together may take: twice one document's budget (on a phone, 1 GB; on a desktop that
// says nothing of its memory, 6 GB), so two documents near the budget may be open at once and no more.
export const PAGE_BUDGET_TIMES = 2;
const KIND = Object.freeze({ face: "face", edge: "edge", vertex: "vertex" });
const MB = 2 ** 20;

/**
 * A request's deadline, in milliseconds, by what it does and how large the document's file is. Measured on this
 * module: an `.xbf` opens at about 0.05 s a MB and meshes whole at about 0.3 s a MB; a STEP reads at about 0.25 s a MB;
 * an export writes at about 0.5 s a MB. Each deadline is ten to forty times that, over a floor that covers a first
 * call's compile: generous for a slow phone, short of hanging the page for its life.
 */
export function deadlineOf(op, bytes, format = "xbf") {
  const size = bytes / MB;
  if (op === "init") return 120_000;
  // Only a real hang reaches a deadline: each is generous for an honest heavy file on a slow device (the module runs
  // about twice as slow as the native engine on a desktop, a phone several times slower again: a part the engine meshes
  // in 17 s took the module 36 s), grows with the file, and stops at a ceiling no file's size moves, the real bound: a
  // hostile file holds a core minutes at most. Elapsed time and Stop are on screen meanwhile; the person may stop sooner.
  if (op === "open") return Math.min(format === "step" ? DEADLINE_CEILING.step : DEADLINE_CEILING.open, 180_000 + size * (format === "step" ? 20_000 : 10_000));
  if (op === "exportBytes") return Math.min(DEADLINE_CEILING.export, 180_000 + size * 15_000);
  return Math.min(DEADLINE_CEILING.other, 180_000 + size * 10_000);
}

/** The longest any request of each kind may take, whatever the file's size: reading an `.xbf`, a STEP, an export, any other. */
export const DEADLINE_CEILING = Object.freeze({ open: 10 * 60_000, step: 15 * 60_000, export: 15 * 60_000, other: 10 * 60_000 });

/**
 * The most memory one instance of the module may take, so that a document too large for the device is refused by the
 * module (`out of budget:`) rather than taking the tab with it:
 * - a device that says its memory (Chrome, Edge: `deviceMemory`, 0.25 to 8, 8 meaning 8 GB or more): a quarter of it,
 *   256 MB to 3 GB, and 3 GB for a desktop that says 8 (it may have far more);
 * - one that says nothing (Firefox, Safari): by the one thing it does say, its pointer, as the repo tells a phone or
 *   tablet (`(pointer: coarse)`) from a desktop: 512 MB on a phone or tablet, 3 GB on a desktop;
 * at most 3 GB on any, under wasm32's 4 GiB with room for the module's own.
 * @param {{ deviceMemory?: number } | undefined} device
 */
export function viewCoreBudget(device = globalThis.navigator, coarse = coarsePointer()) {
  // A harness that asks (`__cadgenPerf`, as for the performance measures) may set it lower (`__cadViewCoreBudget`,
  // bytes): how a browser test meets a document too large for its device without one of hundreds of megabytes.
  const asked = Number(globalThis.__cadViewCoreBudget);
  if (perfEnabled() && Number.isFinite(asked) && asked > 0) return asked;
  const memory = Number(device?.deviceMemory);
  if (!(memory > 0)) return coarse ? 512 * MB : BUDGET_MOST;
  if (memory >= 8 && !coarse) return BUDGET_MOST;
  return Math.max(256 * MB, Math.min(BUDGET_MOST, Math.floor(memory * 1024 * MB / 4)));
}
const BUDGET_MOST = 3 * 1024 * MB;
/** Whether the page's primary pointer is a finger (a phone's, a tablet's), as the repo tells them from a desktop. */
const coarsePointer = () => typeof globalThis.matchMedia === "function" && globalThis.matchMedia("(pointer: coarse)").matches;

const now = () => (typeof performance === "undefined" ? Date.now() : performance.now());
const abortError = () => new DOMException("The operation was aborted.", "AbortError");

/** The browsers that run the view core (`packages/libcad`'s floor: its modules' exceptions, and a module Worker). */
export const VIEW_CORE_BROWSERS = "Chrome or Edge 95, Firefox 114, Safari 15.2 or later";

/** The page cannot run the core, saying why (`detail`) and what it needs, in words a person can act on. */
export function viewCoreUnavailable(detail, cause) {
  return Object.assign(new Error(`This browser cannot run the viewer's CAD reader: ${detail} It needs WebAssembly in a `
    + `module Worker, as ${VIEW_CORE_BROWSERS} give, in a page that allows them.`), { code: VIEW_CORE_UNAVAILABLE, ...(cause ? { cause } : {}) });
}

/** This page is of an earlier build than its server's: the module its manifest named is not served or not those bytes. */
export function viewCoreStale(detail, cause) {
  return Object.assign(new Error(`This page is of an earlier build of the viewer than its server has now: ${detail} `
    + "Reload the page, or in an app close the view and open it again."), { code: VIEW_CORE_STALE, ...(cause ? { cause } : {}) });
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

/**
 * How many instances of the module (one a Worker, one document each) the page holds at once, by what the device says
 * of its memory: three a gigabyte, at least 4 and at most 24; 12 where it says nothing (taken as 4 GB). Measured: a
 * small document's instance and Worker take about 9 MB of the page's memory (an `.xbf`) to 16 MB (a STEP), a large
 * one its document's own size several times over; 2 GB holds 6.
 * @param {{ deviceMemory?: number } | undefined} device
 */
export function defaultViewCoreInstances(device = globalThis.navigator) {
  const memory = Number(device?.deviceMemory) || 4;
  return Math.max(4, Math.min(24, Math.floor(memory * 3)));
}

// The smallest module there is (a header, no sections), and a Worker that only says it started: what the page's
// policy is asked with before any module is fetched.
const PROBE_MODULE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]);
const PROBE_WORKER = "postMessage(1);";
const PROBE_MS = 5000;
const PROBE_ATTEMPTS = 3;

/**
 * Whether this page may run the view core: null, or what its policy refuses (`blocked`: `wasm`, compiling
 * WebAssembly; `worker`, starting a module Worker from a blob, as the CAD app's build starts every Worker), with
 * the browser's words (`detail`). Asked once, cheaply (an 8-byte module, a one-line Worker), before a module's
 * megabytes are fetched: a frame whose policy lacks `'wasm-unsafe-eval'` (as an embedding page may set it) refuses the
 * first. It asks the browser what this page can do, and names no page that embeds it (`probe` is the caller's to replace). A Worker refused with WebAssembly allowed is as good as refused: the core run on the page's own thread
 * would hold a large model's view still for seconds.
 */
export async function probeViewCore({ WebAssembly: wasm = globalThis.WebAssembly, Worker: WorkerImpl = globalThis.Worker, probeMs = PROBE_MS } = {}) {
  if (typeof wasm?.compile !== "function") return { blocked: "wasm", detail: "it has no WebAssembly." };
  try { await wasm.compile(PROBE_MODULE); } catch (error) { return { blocked: "wasm", detail: String(error?.message || error) }; }
  if (typeof WorkerImpl !== "function") return { blocked: "worker", detail: "it runs no Workers." };
  // Only the policy's own answer is a refusal (an error starting the Worker, or one it raises): a Worker slow to start
  // on a busy machine is asked again, with longer each time, and one still silent is no refusal at all -- the core's
  // own Workers then say what becomes of them.
  for (let attempt = 0; attempt < PROBE_ATTEMPTS; attempt += 1) {
    let url = null;
    let worker = null;
    try {
      url = URL.createObjectURL(new Blob([PROBE_WORKER], { type: "text/javascript" }));
      worker = new WorkerImpl(url, { type: "module" });
      const started = await new Promise((resolve) => {
        const timer = setTimeout(() => resolve(null), probeMs * 2 ** attempt);
        worker.onmessage = () => { clearTimeout(timer); resolve(""); };
        worker.onerror = (event) => { clearTimeout(timer); event?.preventDefault?.(); resolve(event?.message || "it could not start"); };
      });
      if (started === "") return null;
      if (started !== null) return { blocked: "worker", detail: started };
    } catch (error) {
      return { blocked: "worker", detail: String(error?.message || error) };
    } finally {
      worker?.terminate();
      if (url) URL.revokeObjectURL(url);
    }
  }
  return null;
}

/** A Worker of the module's web host: bundled by the page's build (the CAD app's makes it a blob worker). */
const startWorker = () => new Worker(new URL("../../../../libcad/hosts/web/worker.js", import.meta.url), { type: "module" });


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
 * @param {() => Promise<{ id?: string, wasm: () => Promise<Response | ArrayBuffer | Uint8Array> }>} options.load
 *   The module: `wasm` fetches its bytes; `id`, the SHA-256 its manifest names, names it before they come (they
 *   must be the bytes it names, else the core runs none of them), so a page reads what is kept of a document under
 *   it without fetching the module.
 * @param {number} [options.workers]  The most Workers meshing one document at once (`defaultViewCoreWorkers`).
 * @param {() => Worker} [options.createWorker]  A Worker of the module's web host.
 * @param {number} [options.idleMs]
 * @param {() => Promise<{ blocked: string, detail: string } | null>} [options.probe]  What the page's policy refuses.
 * @param {typeof deadlineOf} [options.deadline]  A request's deadline (tests shorten it).
 * @param {number} [options.instances]  The most instances (Workers) the page holds at once (`defaultViewCoreInstances`).
 * @param {(format: string) => number} [options.parkMs]  How long a document with no request keeps its instance.
 * @param {number} [options.budget]  The most memory one instance may take (`viewCoreBudget`), set in each at its start.
 */
export function createViewCore({ load, workers: most = defaultViewCoreWorkers(), createWorker = startWorker,
  idleMs = VIEW_CORE_IDLE_MS, probe = probeViewCore, deadline = deadlineOf, instances = defaultViewCoreInstances(),
  parkMs = format => (format === "step" ? VIEW_CORE_STEP_PARK_MS : VIEW_CORE_PARK_MS), budget = viewCoreBudget(),
  pageBudget = PAGE_BUDGET_TIMES * budget } = {}) {
  const cap = Math.max(1, Math.floor(Number(instances) || 1));
  const limit = Math.max(1, Math.min(16, cap, Math.floor(Number(most) || 1)));
  const stats = { compileMs: null, workersStarted: 0, peakWorkers: 0, meshes: 0, meshCoreMs: 0, opened: 0, failed: 0,
    parked: 0, reopened: 0, taken: 0, retried: 0, readyMs: null, openMs: null, openCoreMs: null };
  // What waits for an instance to be let go (every one held, none to take).
  let waiters = [];
  const wake = () => { const woken = waiters; waiters = []; for (const resolve of woken) resolve(); };
  const createdAt = now();
  /** @type {Set<ReturnType<typeof startLane>>} */
  const lanes = new Set();
  /** Open documents, by their format, bytes' digest and name. */
  const documents = new Map();
  const queue = [];
  let nextRequest = 1;
  let disposed = false;

  // ---- the module ------------------------------------------------------------------------------------------------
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
  let manifest = null;
  /** What the module is (`load`), asked once: the SHA-256 its manifest names, where it names one, and its bytes. */
  const loaded = () => manifest || (manifest = Promise.resolve().then(load));
  /** The SHA-256 the manifest names, or "" where it names none. */
  const namedOf = what => (typeof what?.id === "string" && /^[0-9a-f]{64}$/.test(what.id) ? what.id : "");
  let fetched = null;
  /** The module's bytes, fetched once they come: the response (for a streamed compile) and a copy hashed beside it.
   * A fetch that fails, or bytes that are not the ones the manifest names, are asked again at the next need. */
  // (What the module is named by needs no Worker: a page that cannot run one is refused at `blocked()`, before this.)
  const fetchModule = () => {
    if (fetched) return fetched;
    const mine = fetched = (async () => {
      if (typeof WebAssembly !== "object") throw viewCoreUnavailable("it has no WebAssembly.");
      let what, wasm;
      try { what = await loaded(); wasm = await what.wasm(); } catch (error) { throw viewCoreUnavailable(`its module could not be fetched (${error?.message || error}).`, error); }
      const named = namedOf(what);
      if (typeof Response !== "undefined" && wasm instanceof Response && !wasm.ok) {
        // The module the manifest named, no longer served: the server's build is another now.
        if (named && (wasm.status === 404 || wasm.status === 410)) throw viewCoreStale(`its module ${named.slice(0, 16)} answered ${wasm.status}.`);
        throw viewCoreUnavailable(`its module's request answered ${wasm.status}.`);
      }
      const copy = typeof Response !== "undefined" && wasm instanceof Response ? wasm.clone().arrayBuffer() : Promise.resolve(wasm);
      // The cache is named by the bytes instantiated: those the manifest names, which the core runs no others than
      // (`module`), or, where it names none, their own digest.
      const id = copy.then(bytes => crypto.subtle.digest("SHA-256", bytes)).then((hash) => {
        const digest = Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
        if (named && digest !== named) throw viewCoreStale(`its module is not the one its manifest names (its SHA-256 is ${digest}, not ${named}).`);
        return digest;
      });
      id.catch(() => { if (fetched === mine) fetched = null; });
      return { wasm, id };
    })();
    mine.catch(() => { if (fetched === mine) fetched = null; });
    return mine;
  };
  let compiled = null;
  /** The module, compiled once; a failure of the bytes themselves is the page's for good (it is the same module next
   * time), one of their fetch is asked again at the next need. A stale build is said to the page's window
   * (`VIEW_CORE_STALE_EVENT`) as it is met by a need. */
  const module = () => compiled || (compiled = (async () => {
    const missing = supported();
    if (missing) throw viewCoreUnavailable(missing);
    const refused = await refusal();
    if (refused) throw refused;
    const again = (error) => {
      compiled = null;
      if (error?.code === VIEW_CORE_STALE) {
        try { globalThis.dispatchEvent?.(new Event(VIEW_CORE_STALE_EVENT)); } catch { /* a page with no window */ }
      }
      return error;
    };
    let wasm, id;
    try { ({ wasm, id } = await fetchModule()); } catch (error) { throw again(error); }
    const started = now();
    let made;
    try {
      made = await compile(wasm);
      stats.compileMs = Math.round(now() - started);
    } catch (error) {
      // Bytes that are not the named ones are a stale build, whatever their compile said.
      const stale = await id.then(() => null, digestError => digestError);
      if (stale) throw again(stale);
      // A page whose policy allows no compiling of WebAssembly says so here (a CompileError, or the policy's own).
      throw viewCoreUnavailable(`its module did not compile (${error?.message || error}).`, error);
    }
    // Run only as the bytes it is named by: what it derives is kept under that name.
    try { await id; } catch (error) { throw again(error); }
    return made;
  })());

  // ---- Workers ---------------------------------------------------------------------------------------------------
  /** A Worker: its module instance, and the one document it holds (`entry`, null for none). */
  function startLane() {
    const worker = createWorker();
    stats.workersStarted += 1;
    const lane = { worker, pending: new Map(), entry: null, opened: null, busy: 0, ended: null, timer: null };
    let loaded;
    lane.loaded = new Promise((resolve, reject) => { loaded = { resolve, reject }; });
    // A Worker can fail before anything waits on it: its failure is said to whoever asks it next.
    lane.loaded.catch(() => {});
    worker.onmessage = (event) => {
      const data = event.data;
      if (data?.ready === true) { lane.started = true; loaded.resolve(); return; }
      const waiting = lane.pending.get(data?.id);
      if (!waiting) return;
      lane.pending.delete(data.id);
      clearTimeout(waiting.timer);
      if (data.ok) waiting.resolve(data);
      else waiting.reject(Object.assign(new Error(data.error), { fault: data.fault === true, memory: data.memory === true, gone: data.gone === true,
        malformed: data.malformed === true, budget: data.budget === true, unavailable: data.unavailable === true,
        refused: data.refused === true }));
    };
    worker.onerror = (event) => {
      event?.preventDefault?.();
      // A Worker that never started (a page's policy, a missing script) is one this page cannot run; one the browser
      // ended once it ran (out of memory, a crash) stopped, and its document with it.
      const failure = lane.started ? Object.assign(new Error(`its Worker stopped (${event?.message || "the browser ended it"})`), { stopped: true })
        : viewCoreUnavailable(`its Worker did not start (${event?.message || "it could not start"}).`);
      loaded.reject(failure);
      end(lane, failure);
    };
    lane.ready = (async () => {
      const made = await module();
      await lane.loaded;
      // The module's host refusing the module itself (no ABI, another) is this page's for good, said in its line.
      const init = await send(lane, { op: "init", module: made, budget }, [], deadline("init", 0)).catch((error) => {
        throw error?.unavailable ? viewCoreUnavailable(`its module was refused (${error.message}).`, error) : error;
      });
      // A module that reports no ABI is refused as one of another: the page cannot know what its calls mean.
      const abi = init.result?.abi;
      if (abi === undefined || abi === null) throw viewCoreUnavailable(`its module reports no ABI, this page speaks ${VIEW_CORE_ABI}.`);
      if (abi !== VIEW_CORE_ABI) throw viewCoreUnavailable(`its module speaks ABI ${abi}, this page ${VIEW_CORE_ABI}.`);
      if (stats.readyMs === null) stats.readyMs = Math.round(now() - createdAt);
      return lane;
    })();
    lane.ready.catch(() => {});
    lanes.add(lane);
    stats.peakWorkers = Math.max(stats.peakWorkers, lanes.size);
    return lane;
  }

  /**
   * One request to `lane`, refused past its deadline: the Worker is then ended (a request it runs cannot be stopped).
   * A Worker answers one request at a time, so the page hands it one at a time: each is posted when the one before it
   * is answered, and its deadline counts from then -- the work it asks for, never the time it waited in line behind
   * another (a pick behind an export).
   */
  function send(lane, message, transfer = [], ms = deadline(message.op, 0)) {
    if (lane.ended) return Promise.reject(lane.ended);
    const id = nextRequest++;
    const answered = new Promise((resolve, reject) => {
      const waiting = { resolve, reject, timer: null };
      lane.pending.set(id, waiting);
      const post = () => {
        if (lane.ended || !lane.pending.has(id)) return;
        waiting.timer = setTimeout(() => {
          end(lane, Object.assign(new Error(`it did not answer within ${Math.round(ms / 1000)} s`), { stopped: true, timeout: true }));
        }, ms);
        lane.worker.postMessage({ id, ...message }, transfer);
      };
      lane.line = (lane.line || lane.loaded).then(post, () => reject(lane.ended || abortError()));
    });
    // The next request is posted once this one is answered, however it ends.
    lane.line = answered.then(() => {}, () => {});
    return answered;
  }

  /** The Worker ended: what it was asked is refused with `reason`, and the document it held refused for it. */
  function end(lane, reason = abortError()) {
    if (lane.ended) return;
    lane.ended = reason;
    clearTimeout(lane.timer);
    lane.worker.terminate();
    for (const waiting of lane.pending.values()) { clearTimeout(waiting.timer); waiting.reject(reason); }
    lane.pending.clear();
    lanes.delete(lane);
    const entry = lane.entry;
    lane.entry = null;
    if (entry) {
      if (entry.home === lane) entry.home = null;
      entry.helpers.delete(lane);
      // A Worker the browser ended (lost, not timed out) is no word on the document's bytes and may not happen again:
      // the document is read again once, in a fresh instance, and what it was asked is asked again there (`call`). A
      // deadline passed would pass again on the same bytes: it refuses the document at once, for the person to Retry.
      if (reason.stopped) {
        if (!reason.timeout && entry.forgiven === undefined && !entry.failed) entry.forgiven = lane;
        else fail(entry, reason);
      }
    }
    wake();
  }

  /** A Worker with no document, idle: kept `idleMs` for the next one, then ended. */
  function idle(lane) {
    clearTimeout(lane.timer);
    if (lane.ended || lane.entry || lane.busy) return;
    lane.timer = setTimeout(() => { if (!lane.entry && !lane.busy && !lane.pending.size) end(lane); }, idleMs);
    wake();
  }

  /** A Worker that holds no document, else a new one while the page holds fewer than `cap`; else null. */
  function freeLane(entry) {
    // An instance only where the page's memory has the document's share of the budget left (`pageBudget`).
    if (heldBudget() + shareOf(entry) > pageBudget) return null;
    let lane = [...lanes].find(each => !each.ended && !each.entry && !each.busy);
    if (!lane && lanes.size < cap) lane = startLane();
    if (!lane) return null;
    clearTimeout(lane.timer);
    lane.entry = entry;
    lane.budget = shareOf(entry);
    return lane;
  }

  /**
   * How many instances may read `entry` at once (its home and its helpers): as many as together take no more than
   * `SPREAD_SHARE` of the budget, each at the most an `.xbf`'s read takes (`XBF_MOST_FACTOR` times its size), up to
   * `limit`; one for a larger `.xbf`, a STEP or a DXF.
   */
  const instancesOf = entry => (entry.format !== "xbf" ? 1
    : Math.max(1, Math.min(limit, Math.floor(SPREAD_SHARE * budget / (XBF_MOST_FACTOR * Math.max(1, entry.bytes.byteLength))))));
  /**
   * Each of `entry`'s instances' budget: the budget split evenly among as many as may read it, and no more than the module
   * lets a read of its size take in any case (its README, "Memory": 256 MiB plus 24 times an `.xbf`'s size, 16 times a
   * STEP's, 32 times a DXF's), which is what the page's memory counts it at.
   */
  const shareOf = entry => Math.min(Math.floor(budget / instancesOf(entry)),
    256 * MB + (READ_BUDGET_FACTOR[entry.format] ?? READ_BUDGET_FACTOR.xbf) * entry.bytes.byteLength);
  /** What the instances live now may take together. */
  const heldBudget = () => [...lanes].reduce((sum, lane) => sum + (lane.entry ? lane.budget || 0 : 0), 0);

  /** Whether a document has nothing in flight: no request running in its Workers, no part waiting. */
  const quiet = entry => ![entry.home, ...entry.helpers].some(lane => lane && lane.busy) && !queue.some(job => job.entry === entry);

  /**
   * A Worker for `entry`: a free one, else a new one under the cap, else the one of the document used longest ago
   * with nothing in flight (parked for it: never `entry` itself), else, once one is let go, that one.
   */
  async function acquireLane(entry) {
    for (;;) {
      if (entry.failed) throw entry.failed;
      if (disposed) throw abortError();
      const lane = freeLane(entry);
      if (lane) return lane;
      // Past the cap, or the page's memory: the document used longest ago with nothing in flight gives its instances back.
      const victim = [...documents.values()].filter(other => other !== entry && other.home && !other.failed && quiet(other))
        .sort((a, b) => a.used - b.used)[0];
      if (victim) { stats.taken += 1; park(victim); continue; }
      await new Promise(resolve => waiters.push(resolve));
    }
  }

  /** `entry`'s home Worker, opening it again where it was parked. */
  function homeOf(entry) {
    if (entry.failed) return Promise.reject(entry.failed);
    if (entry.home) return Promise.resolve(entry.home);
    if (!entry.homing) {
      const reopening = entry.parked;
      entry.homing = acquireLane(entry).then((lane) => {
        entry.home = lane;
        if (reopening) stats.reopened += 1;
        entry.parked = false;
        return lane;
      }).finally(() => { entry.homing = null; });
    }
    return entry.homing;
  }

  const hidden = () => globalThis.document?.visibilityState === "hidden";
  /** Whether reading `entry` again costs about a second or less: an `.xbf` of up to `CHEAP_REOPEN_BYTES` (a STEP never). */
  const cheapToReopen = entry => entry.format !== "step" && entry.bytes.byteLength <= CHEAP_REOPEN_BYTES;
  // The page hidden (another tab, a minimised window): every document then parks once idle, however costly to reopen.
  const onVisibility = () => { for (const entry of documents.values()) if (entry.home && quiet(entry)) touch(entry); };
  globalThis.document?.addEventListener?.("visibilitychange", onVisibility);

  /** The document's instance(s) let go while its bytes stay: its next request opens it again. */
  function park(entry) {
    clearTimeout(entry.timer);
    if (entry.failed || !entry.home || !quiet(entry)) return;
    entry.parked = true;
    stats.parked += 1;
    for (const lane of [entry.home, ...entry.helpers]) if (lane) letGo(lane, entry);
  }

  /** A request to `entry` began (`busy`) or ended: it is the document used last, and it parks once it is idle. */
  function touch(entry) {
    entry.used = now();
    clearTimeout(entry.timer);
    if (!quiet(entry) || !entry.home) return;
    // Idle alone parks a document only where reading it again is cheap (`cheapToReopen`): one that costs seconds stays
    // open while the page is shown, given back under the cap's pressure or once the page is hidden.
    if (cheapToReopen(entry) || hidden()) entry.timer = setTimeout(() => park(entry), parkMs(entry.format));
    // A document that waits for an instance may take this one now that nothing of it is in flight.
    if (waiters.length) wake();
  }

  // ---- documents -------------------------------------------------------------------------------------------------
  /** The error a document is refused with from now on, by what happened to it. */
  function refusalOf(entry, error) {
    const name = entry.stem || "This document";
    if (error?.code) return error;
    if (error?.memory || error?.budget) return tooLarge(entry, error);
    if (error?.fault) {
      return Object.assign(new Error(`${name} cannot be read in this page: the viewer's CAD reader faulted on it (${error.message})`),
        { code: VIEW_CORE_UNREADABLE, cause: error });
    }
    if (error?.malformed) {
      return Object.assign(new Error(`${name} cannot be read in this page: the viewer's CAD reader answered what is not a `
        + `document's (${error.message})`), { code: VIEW_CORE_UNREADABLE, cause: error });
    }
    if (error?.stopped) {
      return Object.assign(new Error(`${name} could not be read: the viewer's CAD reader stopped (${error.message}). Opening it again `
        + "reads it afresh."), { code: VIEW_CORE_STOPPED, cause: error });
    }
    return error;
  }
  /** A document too large for this browser's memory, said as such with its size. */
  const tooLarge = (entry, cause) => Object.assign(new Error(`${entry.stem || "This document"} is too large for this device to read `
    + `(${(entry.bytes.byteLength / MB).toFixed(1)} MB${entry.format === "step" ? " of STEP" : ""}): reading it needs more memory than `
    + `the viewer's CAD reader may take here (${Math.round(budget / MB)} MB)${cause?.message ? `: ${cause.message}` : ""}.`),
  { code: VIEW_CORE_TOO_LARGE, ...(cause ? { cause } : {}) });

  /** A request (not the document) past the budget: what it asked for is too large for this device. */
  const REQUEST_WORDS = { exportBytes: "Writing it as a file", mesh: "Meshing one of its parts",
    elementsBytes: "Reading one of its parts' elements", measureBytes: "Measuring one of its parts", factBytes: "Measuring what was picked", fact: "Measuring what was picked" };
  const requestTooLarge = (entry, op, cause) => Object.assign(new Error(`${REQUEST_WORDS[op] || "This request"} of ${entry.stem || "this document"} `
    + `needs more memory than the viewer's CAD reader may take on this device (${Math.round(budget / MB)} MB): ${cause.message}.`),
  { code: VIEW_CORE_TOO_LARGE, request: op, cause });

  /** The document is refused from now on (a trap, its Worker stopped): its parts waiting refused, its Workers let it go. */
  function fail(entry, error) {
    if (entry.failed) return;
    entry.failed = refusalOf(entry, error);
    stats.failed += 1;
    // The failed document is refused to whoever holds it; opened again (a Retry, a reload), it is read afresh.
    if (documents.get(entry.key) === entry) documents.delete(entry.key);
    for (const listener of entry.listeners) { try { listener(entry.failed); } catch { /* a reader's own */ } }
    for (const job of queue.filter(job => job.entry === entry)) { queue.splice(queue.indexOf(job), 1); job.reject(entry.failed); }
    for (const lane of [entry.home, ...entry.helpers]) if (lane) letGo(lane, entry);
  }

  /** `lane` lets `entry` go: its instance with it (the next document there is read by a fresh one). */
  function letGo(lane, entry) {
    if (entry.home === lane) entry.home = null;
    entry.helpers.delete(lane);
    if (lane.entry !== entry) return;
    lane.entry = null;
    lane.opened = null;
    if (!lane.ended) send(lane, { op: "close" }).catch(() => {}).finally(() => idle(lane));
  }

  /** `entry` open on `lane` (its own instance, from a copy of its bytes): once a lane. */
  function openOn(lane, entry) {
    if (!lane.opened) {
      lane.opened = lane.ready.then(async () => {
        const copy = entry.bytes.slice();
        const asked = now();
        const opened = await send(lane, { op: "open", bytes: copy, stem: entry.stem, format: entry.format, budget: lane.budget || budget }, [copy.buffer],
          deadline("open", entry.bytes.byteLength, entry.format));
        stats.opened += 1;
        stats.openMs = Math.round(now() - asked);
        stats.openCoreMs = Math.round(opened.ms || 0);
      });
      lane.opened.catch(() => {});
    }
    return lane.opened;
  }

  /** `op` on `entry` in `lane`. A Worker's failure, or the document's, refuses the document; a refusal, the request. */
  async function call(lane, entry, op, args = {}) {
    if (entry.failed) throw entry.failed;
    lane.busy += 1;
    entry.used = now();
    clearTimeout(entry.timer);
    try {
      await openOn(lane, entry);
      try {
        return await send(lane, { op, ...args }, [], deadline(op, entry.bytes.byteLength, entry.format));
      } catch (error) {
        // A request past the budget (an export, a part's table) refuses that request alone, said as its own: the
        // document stays. Where the module trapped meeting it, its instance went with it: the document is read
        // again on its next request, as one parked is.
        if (error?.budget && !lane.ended && op !== "structureBytes" && op !== "memory") {
          if (error.fault && entry.home === lane) { entry.parked = true; letGo(lane, entry); }
          throw requestTooLarge(entry, op, error);
        }
        throw error;
      }
    } catch (error) {
      if (error?.code === VIEW_CORE_UNAVAILABLE) throw error;
      // The one stop forgiven (`end`): asked again in a fresh instance, the document read there afresh.
      if (lane.ended?.stopped && entry.forgiven === lane && !entry.failed && documents.get(entry.key) === entry) {
        stats.retried += 1;
        lane.busy -= 1;
        try {
          return await call(await homeOf(entry), entry, op, args);
        } finally {
          lane.busy += 1;
        }
      }
      if (error?.fault || error?.malformed || error?.budget || error?.stopped || error?.gone || error?.memory || lane.ended) {
        fail(entry, lane.ended || error);
        throw entry.failed;
      }
      throw error;
    } finally {
      lane.busy -= 1;
      if (documents.get(entry.key) === entry) touch(entry);
    }
  }

  /**
   * The next waiting part to the next free Worker of its document: its home, a helper that holds a copy, else a new
   * helper (another Worker, its own copy) while `SPREAD_QUEUE` of that document's parts wait and fewer than
   * `limit` Workers mesh it; never for a STEP.
   */
  function pump() {
    for (let at = 0; at < queue.length;) {
      const job = queue[at];
      const { entry } = job;
      if (job.signal?.aborted) { queue.splice(at, 1); job.reject(abortError()); continue; }
      if (entry.failed) { queue.splice(at, 1); job.reject(entry.failed); continue; }
      const mine = [entry.home, ...entry.helpers].filter(lane => lane && !lane.ended);
      // A parked document's parts wait for its home, opened again.
      if (!entry.home) {
        if (!entry.homing) homeOf(entry).then(pump, (error) => { if (entry.failed || error?.code) fail(entry, error); pump(); });
        at += 1;
        continue;
      }
      let lane = mine.find(each => each.busy === 0);
      const waiting = queue.filter(other => other.entry === entry).length;
      // A helper only from a Worker free or under the cap: no other document is parked to mesh this one faster.
      if (!lane && entry.format === "xbf" && waiting >= SPREAD_QUEUE && mine.length < instancesOf(entry)) {
        lane = freeLane(entry);
        if (lane) entry.helpers.add(lane);
      }
      if (!lane) { at += 1; continue; }
      queue.splice(at, 1);
      call(lane, entry, "mesh", { part: job.part }).then((reply) => {
        stats.meshes += 1;
        stats.meshCoreMs += reply.ms || 0;
        job.resolve(reply.result);
      }, job.reject).finally(() => {
        // A helper lets its copy go once none of the document's parts wait.
        if (entry.helpers.has(lane) && !queue.some(other => other.entry === entry)) letGo(lane, entry);
        pump();
      });
    }
  }

  function release(entry) {
    entry.refs -= 1;
    if (entry.refs > 0) return;
    clearTimeout(entry.timer);
    if (documents.get(entry.key) === entry) documents.delete(entry.key);
    for (const job of queue.filter(job => job.entry === entry)) { queue.splice(queue.indexOf(job), 1); job.reject(abortError()); }
    for (const lane of [entry.home, ...entry.helpers]) if (lane) letGo(lane, entry);
  }

  return {
    stats,
    /** The SHA-256 of the module's bytes (what a cache of its answers is named by): the one its manifest names, read
     * without the module (`load`), else its bytes', fetched, not compiled. */
    async id() { return namedOf(await loaded().catch(() => null)) || (await fetchModule()).id; },
    /** The module fetched now, not awaited (a document drawn from stored pieces, or one of whose pieces none holds, will
     * want it): fetched while the build that named it is served, its failure said only to a need of it. */
    prefetch() { if (!supported()) void fetchModule().then(({ id }) => id).catch(() => {}); },
    /** Whether this page's policy refuses the core (cheap: no module fetched): null, or the error it is refused with. */
    blocked: async () => { const missing = supported(); return missing ? viewCoreUnavailable(missing) : refusal(); },
    /** Whether this page can run the core: null, or the error every call is refused with. */
    async unavailable() { try { await module(); return null; } catch (error) { return error; } },
    /**
     * Open a document by its bytes (kept while a reader holds it: each Worker reads its own copy): an `.xbf`, with
     * `format: "step"` a STEP, with `format: "dxf"` a DXF (which answers its drawing alone), with `format` "stl",
     * "3mf" or "glb" a mesh file (held as it is: it answers `exportBytes` alone, as another mesh kind, `stem` its file's
     * name). `digest` is their SHA-256
     * (the reader has it); `stem` names the
     * document where its file does not. One whose least need (`leastOpenMemory`) passes the budget is
     * refused before it is read; the module refuses the rest past the budget as it reads (`out of budget:`).
     */
    async open(bytes, { digest, stem = "", format = "xbf", signal } = {}) {
      if (disposed || signal?.aborted) throw abortError();
      const key = `${format}\u0000${digest}\u0000${stem}`;
      let entry = documents.get(key);
      if (!entry) {
        entry = { key, bytes: bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes), stem, format, refs: 0,
          home: null, helpers: new Set(), failed: null, used: now(), timer: null, parked: false, homing: null, forgiven: undefined, listeners: new Set() };
        if (leastOpenMemory(entry.bytes.byteLength, format) > budget) throw tooLarge(entry);
        documents.set(key, entry);
      }
      if (entry.failed) throw entry.failed;
      entry.refs += 1;
      // A reader that gives up while the document is read (Stop, the view closed) ends its Worker, where no other
      // reader waits on it: a long read is never left running for nobody.
      const giveUp = () => {
        if (entry.refs > 1 || entry.failed) return;
        const lane = entry.home;
        release(entry);
        if (lane && !lane.ended) end(lane, abortError());
      };
      signal?.addEventListener("abort", giveUp, { once: true });
      try {
        await call(await homeOf(entry), entry, "memory");
      } catch (error) {
        if (signal?.aborted) throw abortError();
        release(entry);
        throw entry.failed || error;
      } finally {
        signal?.removeEventListener("abort", giveUp);
      }
      if (signal?.aborted) { release(entry); throw abortError(); }
      let released = false;
      const first = op => async (args) => {
        if (released) throw abortError();
        return (await call(await homeOf(entry), entry, op, args)).result;
      };
      return {
        /** `listener(error)` once the document fails (after its one forgiven stop); returns what stops listening. */
        onFail(listener) {
          if (entry.failed) { queueMicrotask(() => listener(entry.failed)); return () => {}; }
          entry.listeners.add(listener);
          return () => entry.listeners.delete(listener);
        },
        /** `open`, `parked` (its instance given back: its next request opens it again), `reopening`, or `failed`. */
        get state() { return entry.failed ? "failed" : entry.homing ? "reopening" : entry.home ? "open" : "parked"; },
        /** The structure's bytes, as the core wrote them. */
        structureBytes: () => first("structureBytes")(),
        /** Part `part`'s XBM2 buffer (by its index), meshed by the next Worker of the document free. */
        mesh(part, { signal } = {}) {
          if (signal?.aborted) return Promise.reject(abortError());
          if (entry.failed) return Promise.reject(entry.failed);
          return new Promise((resolve, reject) => {
            queue.push({ entry, part, signal, resolve, reject });
            pump();
          }).then(bytes => (bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength ? bytes.buffer : bytes.slice().buffer));
        },
        fact: (part, kind, ordinal) => first("fact")({ part, kind: KIND[kind], ordinal: Number(ordinal) }),
        /** The document as a file (`format`: step, stl, threemf, glb; xbf for a STEP's, its writer record naming
         * `release`; a mesh file's as another mesh kind), as the core wrote it. */
        exportBytes: (format, release) => first("exportBytes")({ format, ...(release ? { release } : {}) }),
        /** A DXF's drawing (`cad_drawing`, schema 4): its JSON's bytes, as the core wrote them. */
        drawingBytes: () => first("drawingBytes")(),
        release() { if (!released) { released = true; release(entry); } },
      };
    },
    /** Each Worker's instance's memory, now (bytes; 0 for a Worker holding no document). */
    async memory() {
      return Promise.all([...lanes].map(lane => lane.ready.then(() => send(lane, { op: "memory" })).then(reply => reply.result.memoryBytes, () => null)));
    },
    /** The most memory one instance may take (bytes): what a reader says a read near it by. */
    get budget() { return budget; },
    /** Whether reading `bytes` bytes runs close to the budget (slower: the module makes room as it goes). */
    nearBudget: (bytes, format = "xbf") => leastOpenMemory(bytes, format) > budget * NEAR_BUDGET_SHARE,
    /** The most instances (Workers) the page holds at once. */
    get instances() { return cap; },
    /** How many Workers there are now. */
    get workers() { return lanes.size; },
    /** How many documents are open now. */
    get documents() { return documents.size; },
    dispose() {
      if (disposed) return;
      disposed = true;
      for (const job of queue.splice(0)) job.reject(abortError());
      for (const entry of documents.values()) clearTimeout(entry.timer);
      globalThis.document?.removeEventListener?.("visibilitychange", onVisibility);
      for (const lane of [...lanes]) end(lane);
      documents.clear();
      wake();
    },
  };
}

/**
 * Where the view core's module is, beside the page every server of the viewer serves (the engine's, the share
 * service's, and the CAD app's through its tunnel): a manifest naming the module's file and its SHA-256 (`module`),
 * and the module, which reads an `.xbf` or a STEP and writes a STEP, an STL, a 3MF and a GLB, and draws a DXF. The engine serves them
 * from the libcad package (`cad/_viewer/libcad.py`); the share service from the viewer's build, which puts
 * a copy there (`apps/web/scripts/libcadAssets.mjs`).
 */
export const VIEW_CORE_PATH = "/libcad/";

const hexOf = buffer => Array.from(new Uint8Array(buffer), byte => byte.toString(16).padStart(2, "0")).join("");

/**
 * The page's view core over `fetchImpl`, read under `origin`
 * (`VIEW_CORE_PATH`): the manifest when the first document opens, which names the module (`id`), and the module in
 * the background (`prefetch`) at the first piece no store holds or once a document is drawn, or when the core is first
 * asked something: a document whose every piece a store holds is drawn before it arrives.
 * `keep`: the module's bytes are kept in the browser's store (`../browserStore.js`), for a page whose fetch the
 * browser's HTTP cache does not see (the CAD app's, through its tunnel); a page that fetches it itself leaves that to
 * the browser, which keeps the module, and the code it compiled from it, by its immutable name.
 * @param {{ origin?: string, fetch?: typeof fetch, workers?: number, keep?: boolean }} options
 */
export function createViewCoreAt({ origin = "", fetch: fetchImpl = globalThis.fetch, workers, keep = false } = {}) {
  const at = path => viewerOriginUrl(normalizeViewerOrigin(origin), `${VIEW_CORE_PATH}${path}`);
  return createViewCore({
    ...(workers ? { workers } : {}),
    async load() {
      const response = await fetchImpl(at("manifest.json"), { cache: "no-store" });
      if (!response.ok) throw new Error(`${VIEW_CORE_PATH}manifest.json answered ${response.status}: this build packages no view core`);
      const module = (await response.json())?.module;
      if (typeof module?.wasm !== "string" || typeof module?.sha256 !== "string") throw new Error("this build packages no view core module");
      // The module's digest names its build: a cache of what it derives is kept under it.
      const fetched = () => fetchImpl(at(module.wasm));
      if (!keep) return { id: module.sha256, wasm: fetched };
      return { id: module.sha256, async wasm() {
        const store = createBrowserStore({ name: "view-core-modules" });
        const held = await store.get("wasm", module.sha256).catch(() => undefined);
        // Kept bytes are taken only as the build the manifest names (a store torn or written by another page is not).
        if (held instanceof ArrayBuffer && hexOf(await crypto.subtle.digest("SHA-256", held)) === module.sha256) return held;
        const response = await fetched();
        if (!response.ok) return response;
        const bytes = await response.arrayBuffer();
        // Kept only as the bytes the manifest names: others are refused as a stale build, never kept under its name.
        if (hexOf(await crypto.subtle.digest("SHA-256", bytes)) === module.sha256) store.put("wasm", module.sha256, bytes);
        return bytes;
      } };
    },
  });
}
