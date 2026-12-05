// The STL worker: an STL's bytes decoded off the page, and its bodies split there. It is handed the bytes, a copy of its
// own transferred to it (a document's `read` lends the page's own, which nothing may detach), never an address to
// fetch. It is made on its first request and ended once it has had nothing to do for `STL_WORKER_IDLE_MS`.
import { withStlBodies } from "./stlBodies.js";

/** How long the STL worker waits with nothing to do before it is ended. */
export const STL_WORKER_IDLE_MS = 30_000;

let stlWorker = null;
let idleTimer = null;
let nextRequestId = 1;
const pendingRequests = new Map();

function makeAbortError() {
  if (typeof DOMException === "function") {
    return new DOMException("The operation was aborted.", "AbortError");
  }
  const error = new Error("The operation was aborted.");
  error.name = "AbortError";
  return error;
}

function rejectPendingRequests(error) {
  for (const request of pendingRequests.values()) {
    request.cleanup();
    request.reject(error);
  }
  pendingRequests.clear();
}

function endWorker() {
  clearTimeout(idleTimer);
  idleTimer = null;
  stlWorker?.terminate?.();
  stlWorker = null;
}

// Nothing pending: the worker is ended once it has waited `STL_WORKER_IDLE_MS` for more.
function settle() {
  clearTimeout(idleTimer);
  idleTimer = pendingRequests.size || !stlWorker ? null : setTimeout(endWorker, STL_WORKER_IDLE_MS);
}

function ensureStlWorker() {
  if (typeof Worker !== "function" || typeof URL !== "function") return null;
  clearTimeout(idleTimer);
  idleTimer = null;
  if (stlWorker) return stlWorker;
  try {
    stlWorker = new Worker(new URL("./stlMeshWorker.js", import.meta.url), { type: "module" });
  } catch {
    stlWorker = null;
    return null;
  }
  stlWorker.addEventListener("message", (event) => {
    const message = event.data || {};
    const request = pendingRequests.get(message.id);
    if (!request) return;
    pendingRequests.delete(message.id);
    request.cleanup();
    settle();
    if (message.ok) {
      request.resolve(message.bodies || message.meshData);
      return;
    }
    const error = new Error(message.error?.message || "Failed to load STL mesh in worker.");
    error.name = message.error?.name || "Error";
    request.reject(error);
  });
  stlWorker.addEventListener("error", (event) => {
    rejectPendingRequests(new Error(event?.message || "STL mesh worker failed."));
    endWorker();
  });
  return stlWorker;
}

/** One request of the worker: `message` posted with `transfer`, answered by its `id`, ended by `signal`. */
function ask(worker, message, transfer, signal) {
  if (signal?.aborted) return Promise.reject(makeAbortError());
  const id = nextRequestId;
  nextRequestId += 1;
  return new Promise((resolve, reject) => {
    const cleanup = () => signal?.removeEventListener?.("abort", abort);
    const abort = () => {
      pendingRequests.delete(id);
      cleanup();
      worker.postMessage({ type: "cancel", id });
      settle();
      reject(makeAbortError());
    };
    pendingRequests.set(id, { resolve, reject, cleanup });
    signal?.addEventListener?.("abort", abort, { once: true });
    try {
      worker.postMessage({ ...message, id }, transfer);
    } catch (error) {
      pendingRequests.delete(id);
      cleanup();
      settle();
      reject(error);
    }
  });
}

/**
 * An STL's decode (`buildMeshDataFromStlBuffer`) in the worker, a copy of its bytes transferred to it (`bytes` are lent:
 * a document's `read` answers the page's own, which stay whole); null where this page has no worker.
 * @param {Uint8Array} bytes
 * @param {{ signal?: AbortSignal }} [options]
 */
export function loadStlMeshDataInWorker(bytes, { signal } = {}) {
  const worker = ensureStlWorker();
  if (!worker) return null;
  const copy = bytes.slice();
  return ask(worker, { type: "loadStl", bytes: copy.buffer }, [copy.buffer], signal);
}

// Each decode's bodies, split once: a file read again finds them here.
const bodiesOf = new WeakMap();

/**
 * An STL's bodies (`stlBodies.js`), split after its model is on screen: in the STL worker, over a copy of its triangles,
 * else here. `meshData` with its triangles in body order and a part a body; the decode itself is never written.
 * @param {object} meshData  An STL's decode.
 * @param {{ signal?: AbortSignal }} [options]
 * @returns {Promise<object>}
 */
export function loadStlBodies(meshData, { signal } = {}) {
  const known = bodiesOf.get(meshData);
  if (known) return known;
  const worker = ensureStlWorker();
  // Copies: the decode stays its holder's, and the worker sends its own back.
  const split = worker ? ask(worker, { type: "stlBodies", vertices: meshData.vertices, normals: meshData.normals, solids: meshData.stlSolids || [] }, [])
    : Promise.resolve().then(() => withStlBodies({ vertices: meshData.vertices, normals: meshData.normals }, meshData.stlSolids || []));
  const result = split.then(({ vertices, normals, parts }) => ({ ...meshData, vertices, normals, parts }));
  bodiesOf.set(meshData, result);
  result.catch(() => bodiesOf.delete(meshData));
  if (!signal) return result;
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(makeAbortError()); return; }
    signal.addEventListener("abort", () => reject(makeAbortError()), { once: true });
    result.then(resolve, reject);
  });
}
