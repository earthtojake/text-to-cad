// A kernel document -- a model's `.xbf`, a bare `.xbf`, a STEP -- read in the page: its file's bytes (a STEP's read
// by the core's step module, every other's by its lean one), then everything the viewer draws and asks of it derived from them by the view core in this page
// (`viewCore.js`): its structure (prototypes with their names, geometry keys, colours and element names by ordinal;
// instances with world matrices; the tree; the mechanism; the parameters) and one XBM2 buffer per prototype, read
// as views over the core's bytes (`xbm.js`), and, when a person asks, an element's facts and a part's groups. The
// viewer's xbf renderer and the parity bench's headless stage both load through here, so they draw the same bytes.
//
// Where the bytes come from is the caller's (`served`, a CAD client's `engineDocument` answer): an engine's
// document is its `<url>/source` (a STEP's the file itself, a preview's the previewed document's `.xbf`), read with the fetch its client sends every request with (the CAD app's goes over its tunnel, a
// range at a time); a share's is the file its packs hold (`served.read`). Nothing else of the document is asked of
// an engine but its version: the next one is waited on (`waitForXbfVersion`), and the version's answer says what
// only a live engine knows of the document -- whether each parameter can be written back (`parameters`).
//
// A part is derived once per geometry key: a new version of the document (or a preview, or the same geometry in
// another document) reads the parts whose keys it has not held and keeps the rest, buffers and the geometry built
// over them, as FreeCAD recomputes only the objects an edit touched; and what is derived is kept in the browser by
// what it was derived from (`xbfCache.js`), so a document opened again meshes nothing it meshed before. Beside the
// document, the engine's look of the regular display modes (`GET /api/v1/look`, `xbfLook.js`), read once per engine,
// or the caller's (`served.look`).

import { createXbfCache } from "./xbfCache.js";
import { fetchXbfLook } from "./xbfLook.js";
import { readXbmPart, xbmUnmeshedFaces } from "./xbm.js";

// `<base>/api/v1/documents/<kind>/<id>`: a document of one of the engine's kinds (`xbf`, `step`).
const DOC_PATH = /^((.*)\/api\/v1\/documents\/([a-z0-9]+)\/([^/?#]+))\/?$/;
// How long a version request waits on the engine for a new version, in seconds (the engine caps it at 60).
export const XBF_VERSION_WAIT_SECONDS = 25;
// How many derived parts are written to the cache at once.
const CACHE_BATCH = 32;

/**
 * Where a served document is read: its kind's API URL -- on the engine's own port,
 * `http://127.0.0.1:<port>/api/v1/documents/<kind>/<id>`, or the page's origin,
 * `/api/v1/documents/<kind>/<id>` (resolved against the page) -- and the base every other read of
 * that engine is made under (`base`: the URL before `/api/v1`, its look at `<base>/api/v1/look`, the
 * document's version at `<base>/api/v1/documents/<id>/version`).
 * @param {string | { url: string }} value
 * @returns {{ url: string, origin: string, base: string, doc: string, kind: string }}
 */
export function xbfDocumentSource(value) {
  const text = String(typeof value === "string" ? value : value?.url || "").trim();
  const match = DOC_PATH.exec(text.split(/[?#]/)[0]);
  let parsed = null;
  try { parsed = match ? new URL(match[1], globalThis.location?.href) : null; } catch { /* not a URL here */ }
  if (!parsed) throw new Error(`an engine document is read from its API URL (…/api/v1/documents/<kind>/<id>), not ${JSON.stringify(text)}`);
  const url = parsed.href.replace(/\/$/, "");
  const at = url.lastIndexOf("/api/v1/documents/");
  const [kind, doc] = url.slice(at + "/api/v1/documents/".length).split("/");
  return { url, origin: parsed.origin, base: url.slice(0, at), doc: decodeURIComponent(doc), kind };
}

async function failure(response, what) {
  let detail = "";
  try { detail = (await response.json())?.error || ""; } catch { /* not JSON */ }
  // The engine's status rides on the error (`status`): a 404 is a document the engine no longer holds.
  return Object.assign(new Error(`${what}: the engine answered ${response.status}${detail ? ` (${detail})` : ""}`),
    { status: response.status });
}

async function getJson(fetchImpl, url, what, signal) {
  const response = await fetchImpl(url, { signal, cache: "no-store" });
  if (!response.ok) throw await failure(response, what);
  return response.json();
}

/** `JSON.parse(text)` of an object, or null. */
function objectOf(text) {
  try { const value = JSON.parse(text); return value && typeof value === "object" && !Array.isArray(value) ? value : null; } catch { return null; }
}

// The longest a source's 202 (the engine still converting a STEP) may have the page wait before it asks again.
const SOURCE_RETRY_MAX_MS = 5000;

const pause = (ms, signal) => new Promise((resolve, reject) => {
  if (signal?.aborted) { reject(signal.reason); return; }
  const timer = setTimeout(() => { signal?.removeEventListener("abort", stop); resolve(); }, ms);
  const stop = () => { clearTimeout(timer); reject(signal.reason); };
  signal?.addEventListener("abort", stop, { once: true });
});

/**
 * A served document's `.xbf` bytes, as its engine answers `GET <url>/source`: the bytes and the version they are of
 * (the answer's `etag`, which names the version the engine's version route answers for them). A STEP's bytes are
 * the engine's conversion of it, which answers 202 while it runs (`{ retryMs, building }`): asked again after
 * `retryMs`, each frame of the import (its reader parsing the file, then collecting its parts) handed to `onImport`.
 * @returns {Promise<{ bytes: Uint8Array, version: string }>}
 */
export async function readXbfSource(url, { fetch: fetchImpl = globalThis.fetch, signal, onImport } = {}) {
  const where = xbfDocumentSource(url);
  for (;;) {
    const response = await fetchImpl(`${where.url}/source`, { signal, cache: "no-store" });
    if (response.status === 202) {
      const reply = await response.json().catch(() => ({}));
      if (reply?.building && typeof reply.building === "object") onImport?.(reply.building);
      await pause(Math.min(Math.max(Number(reply?.retryMs) || 0, 0), SOURCE_RETRY_MAX_MS), signal);
      continue;
    }
    if (!response.ok) throw await failure(response, "the document's file");
    const version = (response.headers.get("etag") || "").replace(/^W\//, "").replace(/^"|"$/g, "");
    return { bytes: new Uint8Array(await response.arrayBuffer()), version };
  }
}

/**
 * An engine's document as the page reads it: its bytes and their version (`readXbfSource`), and what only the engine
 * knows of that version, which its version route answers at once (`parameters`: whether each can be written back).
 * The facts of a version other than the bytes' (the document rebuilt between the two answers) are not taken: the
 * next wait answers at once with the new version, which is read in turn.
 * @returns {Promise<{ bytes: Uint8Array, version: string, live: { parameters: object[] | null } | null }>}
 */
export async function readEngineXbf(url, { fetch: fetchImpl = globalThis.fetch, signal, onImport } = {}) {
  const source = await readXbfSource(url, { fetch: fetchImpl, signal, onImport });
  const answer = await waitForXbfVersion(url, "", { wait: 0, fetch: fetchImpl, signal });
  const version = source.version || answer.version;
  return { ...source, version, live: { parameters: answer.version === version ? answer.parameters : null } };
}

const hex = bytes => Array.from(new Uint8Array(bytes), byte => byte.toString(16).padStart(2, "0")).join("");
/** The SHA-256 of `bytes`, as hex: what a document's derived structure is kept under. */
export async function xbfDigest(bytes) {
  return hex(await crypto.subtle.digest("SHA-256", bytes));
}

/**
 * One part's buffer and its views, shared by every version of a document that holds its key,
 * and by every scene drawn of them. What a scene builds over it (its geometry) is kept on it
 * (`hold`) and released with it: the last document that holds it releases it.
 */
function createPart(key, buffer) {
  const mesh = readXbmPart(buffer);
  const held = new Map();
  let refs = 0;
  const part = {
    key,
    mesh,
    buffer,
    unmeshed: xbmUnmeshedFaces(mesh),
    get bytes() { return buffer.byteLength; },
    /** What `make()` builds over this part, once; `dispose(value)` when the part is released. */
    hold(name, make, dispose) {
      let found = held.get(name);
      if (!found) held.set(name, found = { value: make(), dispose });
      return found.value;
    },
    retain() { refs += 1; return part; },
    release() {
      refs -= 1;
      if (refs > 0) return;
      for (const { value, dispose } of held.values()) dispose?.(value);
      held.clear();
    }
  };
  return part;
}

/** The page's cache for `core` (its module's build), made once. */
const caches = new WeakMap();
function cacheOf(core) {
  let held = caches.get(core);
  if (!held) {
    held = core.id().then(id => createXbfCache({ core: id }), () => null);
    caches.set(core, held);
  }
  return held;
}

/**
 * What a live engine knows of a document that its file does not, put on the core's structure: for each parameter,
 * whether the engine can write it back into the model's script (`writable`, else `reason`) and the file that
 * declares it (`source`). A document its engine holds no live worker of (a file's, a model read from its `.xbf`) has
 * no parameter it can write: each is read-only, `no_worker`, as the engine says. A document no engine stands behind
 * at all (`live` none: a share's) is read-only for want of one: `unavailable`, this page cannot save.
 */
export function xbfLiveStructure(structure, live = null, version = "") {
  const found = { ...structure, version };
  if (Array.isArray(structure.parameters)) {
    const listed = Array.isArray(live?.parameters) ? live.parameters : [];
    const rows = Object.fromEntries(listed.filter(row => typeof row?.name === "string").map(row => [row.name, row]));
    found.parameters = structure.parameters.map(row => {
      const said = rows[row?.name];
      const writable = said?.writable === true;
      return { ...row, writable, reason: writable ? null : (typeof said?.reason === "string" && said.reason) || (live ? "no_worker" : "unavailable"),
        source: typeof said?.source === "string" && said.source ? said.source : null };
    });
  }
  return found;
}

/**
 * @typedef {object} XbfDocument
 * @property {{ url: string, origin: string, base: string, doc: string }} source
 * @property {object} structure  The core's structure, with the version and what the engine knows live.
 * @property {string} version
 * @property {string} digest  The SHA-256 of the `.xbf` it was read from.
 * @property {Uint8Array} bytes  That `.xbf`.
 * @property {Map<string, ReturnType<typeof createPart>>} parts  By geometry key.
 * @property {object} look  The engine's look of the regular display modes (`parseXbfLook`).
 * @property {typeof fetch} fetch  Its engine's fetch (the version it waits on), where it has one.
 * @property {(key: string, kind: "face" | "edge" | "vertex", ordinal: number) => Promise<object>} facts
 *   What the kernel measures of one element of a part (`placeXbfFacts` places them).
 * @property {(key: string) => Promise<{ faces: Record<string, number>, edges: Record<string, number> }>} groups
 * @property {(format: string) => Promise<Uint8Array>} exportBytes  The document as a STEP, an STL, a 3MF or a GLB.
 * @property {{ derived: string[], cached: string[], kept: string[], fetched: string[], sourceMs: number,
 *   structureMs: number, partsMs: number, bytes: number, structureCached: boolean }} load
 *   `derived`: the parts the core meshed; `cached`: read from the browser's cache; `kept`: held by `previous`;
 *   `fetched`: every part not kept (`derived` and `cached`).
 * @property {() => void} release  Let go of its parts (the last holder disposes their geometry) and its core document.
 */

/**
 * Read a served document: its bytes, its structure, then every part it holds that `previous` (an earlier
 * version of the same document, or of any document from the same engine) does not; and the
 * engine's look, unless `previous` came from the same engine and holds it.
 *
 * @param {{ url: string, fetch?: typeof fetch, core: ReturnType<typeof import("./viewCore.js").createViewCore>,
 *   name?: string, read?: Function, look?: Function, lookKey?: string }} served  A client's `engineDocument` answer:
 *   `read` and `look` where the bytes and the look are not its engine's (a share's).
 * @param {{ previous?: XbfDocument | null, cache?: object | null, signal?: AbortSignal,
 *   onProgress?: (progress: { phase: string, done: number, total: number, frame?: object }) => void }} [options]
 *   `onProgress`: `read` while the bytes come, `import` with each frame of a STEP's conversion (`frame`), `geometry`
 *   with the parts in and to come.
 * @returns {Promise<XbfDocument>}
 */
export async function loadXbfDocument(served, { previous = null, cache, signal, onProgress } = {}) {
  const where = xbfDocumentSource(served);
  const fetchImpl = served.fetch || globalThis.fetch;
  const core = served.core;
  if (!core) throw new Error("a kernel document is read in the page by the view core: this client gives none");
  const started = performance.now();
  const lookKey = served.lookKey || where.base;
  const looked = previous?.look && previous.lookKey === lookKey ? Promise.resolve(previous.look)
    : (served.look ? served.look({ signal }) : fetchXbfLook(where.base, { fetch: fetchImpl, signal }));
  // Read beside the document; a failure of it is reported once the structure is in.
  looked.catch(() => {});
  const kept = await (cache === undefined ? cacheOf(core) : cache);
  onProgress?.({ phase: "read", done: 0, total: 0 });
  const onImport = frame => onProgress?.({ phase: "import", frame, done: 0, total: 0 });
  const source = await (served.read ? served.read({ signal, onImport }) : readEngineXbf(where.url, { fetch: fetchImpl, signal, onImport }));
  const bytes = source.bytes instanceof Uint8Array ? source.bytes : new Uint8Array(source.bytes);
  const sourceMs = performance.now() - started;
  const digest = await xbfDigest(bytes);
  const stem = served.name || "";
  // A STEP is read as its own bytes, by the core's step module (the client hands a STEP's document that core).
  const format = served.kind === "step" ? "step" : "xbf";
  // The core holds the document from now until it is released: a pick asks it, so it is opened at once, beside
  // whatever the cache already holds.
  let opened = null;
  let handle = null;
  let letGo = false;
  const open = () => opened || (opened = core.open(bytes, { digest, stem, format }).then((found) => {
    // A document let go before the core had it open lets the core's go the moment it is.
    if (letGo) { found.release(); throw new DOMException("The document was let go.", "AbortError"); }
    return (handle = found);
  }));
  /** The core's document let go: at once where it is open, else as soon as it is. */
  const letCoreGo = () => {
    if (letGo) return;
    letGo = true;
    if (handle) handle.release();
  };
  const structureId = `${format}:${digest}:${stem}`;
  let structureCached = false;
  let first;
  let structureBytes = await kept?.get("structure", structureId).catch(() => undefined);
  if (structureBytes) {
    structureCached = true;
    // Opened all the same, so the first pick does not wait for the core to start: not awaited here.
    open().catch(() => {});
  } else {
    first = await open();
    structureBytes = await first.structureBytes();
    kept?.put("structure", structureId, structureBytes);
  }
  if (signal?.aborted) { letCoreGo(); throw signal.reason ?? new DOMException("aborted", "AbortError"); }
  const parsed = JSON.parse(new TextDecoder().decode(structureBytes));
  if (!Array.isArray(parsed?.prototypes) || !Array.isArray(parsed?.instances)) {
    letCoreGo();
    throw new Error("the view core's structure has no prototypes and instances");
  }
  const structure = xbfLiveStructure(parsed, source.live, String(source.version || digest));
  const structureMs = performance.now() - started;

  const parts = new Map();
  const derived = [];
  const cached = [];
  const keptKeys = [];
  // A part is named to the core by its prototype's index, to everything else by its geometry key.
  const indexOf = new Map();
  for (const prototype of structure.prototypes) if (!indexOf.has(String(prototype.key))) indexOf.set(String(prototype.key), prototype.index);
  const wanted = [...indexOf.keys()];
  // A part's buffer is the core's tessellation of its geometry: one made at another tessellation is neither kept nor cached.
  const tessellation = structure.tessellation == null ? "" : String(structure.tessellation);
  const meshId = key => `${key}@${tessellation}`;
  const same = String(previous?.structure?.tessellation ?? "") === tessellation;
  let missing = [];
  for (const key of wanted) {
    const held = same ? previous?.parts?.get(key) : undefined;
    if (held) { parts.set(key, held.retain()); keptKeys.push(key); } else missing.push(key);
  }
  let done = keptKeys.length;
  let partBytes = 0;
  const progress = () => onProgress?.({ phase: "geometry", done, total: wanted.length });
  progress();
  const partsStarted = performance.now();
  const releaseAll = () => {
    for (const part of parts.values()) part.release();
    letCoreGo();
  };
  try {
    if (missing.length && kept) {
      const found = await kept.getMany("mesh", missing.map(meshId)).catch(() => missing.map(() => undefined));
      const still = [];
      missing.forEach((key, at) => {
        const buffer = found[at];
        if (!(buffer instanceof ArrayBuffer)) { still.push(key); return; }
        try { parts.set(key, createPart(key, buffer).retain()); } catch { still.push(key); return; }
        cached.push(key);
        partBytes += buffer.byteLength;
        done += 1;
      });
      missing = still;
      progress();
    }
    if (missing.length) {
      const meshing = first || await open();
      const writes = [];
      const flush = () => { if (writes.length) kept?.putMany("mesh", writes.splice(0)); };
      await Promise.all(missing.map(async (key) => {
        const buffer = await meshing.mesh(indexOf.get(key), { signal });
        parts.set(key, createPart(key, buffer).retain());
        derived.push(key);
        partBytes += buffer.byteLength;
        done += 1;
        writes.push([meshId(key), buffer]);
        if (writes.length >= CACHE_BATCH) flush();
        progress();
      }));
      flush();
    }
  } catch (error) {
    releaseAll();
    throw error;
  }
  let look;
  try {
    look = await looked;
  } catch (error) {
    releaseAll();
    throw error;
  }
  // Facts and groups, by geometry key: an element's facts are the same in every document that holds its part.
  const facts = new Map();
  let released = false;
  return {
    source: where,
    structure,
    version: structure.version,
    digest,
    bytes,
    parts,
    look,
    lookKey,
    fetch: fetchImpl,
    load: { derived, cached, kept: keptKeys, fetched: [...derived, ...cached], sourceMs: Math.round(sourceMs),
      structureMs: Math.round(structureMs), partsMs: Math.round(performance.now() - partsStarted), bytes: partBytes,
      sourceBytes: bytes.byteLength, structureCached },
    facts(key, kind, ordinal) {
      if (!["face", "edge", "vertex"].includes(kind)) return Promise.reject(new Error(`no ${kind} facts: an element is a face, an edge or a vertex`));
      if (!indexOf.has(String(key))) return Promise.reject(Object.assign(new Error(`no part ${key} in this document`), { status: 404 }));
      const id = `${key}/${kind}/${Number(ordinal)}`;
      let held = facts.get(id);
      if (!held) {
        held = open().then(found => found.fact(indexOf.get(String(key)), kind, Number(ordinal)));
        facts.set(id, held);
        held.catch(() => { if (facts.get(id) === held) facts.delete(id); });
      }
      return held;
    },
    async groups(key) {
      if (!indexOf.has(String(key))) throw Object.assign(new Error(`no part ${key} in this document`), { status: 404 });
      const known = await kept?.get("groups", String(key)).catch(() => undefined);
      if (known) return known;
      const found = await (await open()).groups(indexOf.get(String(key)));
      kept?.put("groups", String(key), found);
      return found;
    },
    async exportBytes(format) { return (await open()).exportBytes(format); },
    release() {
      if (released) return;
      released = true;
      releaseAll();
    }
  };
}

/**
 * Wait on the engine for a version of the document other than `after`: the engine answers at
 * once when it has one, else when one comes (a model built again, a file's bytes rewritten), else
 * after `wait` seconds with the same version. Given `progress` (the count of the document's build last heard), it answers too
 * when that count moves: a build writing the document reports its stage, or fails.
 * @returns {Promise<{ version: string, building: object | null,
 *   failed: { model?: string, error?: string, reportable?: boolean, progress?: object | null } | null, progress: number | null,
 *   parameters: object[] | null }>}
 *   `building`: the last progress frame of the build of a model's document now (`progress.py`'s;
 *   a file's is always null: a file names no model);
 *   `failed`: the last build of it that failed, until one succeeds or another begins; `progress`:
 *   the count to wait past next; `parameters`: what the engine knows of each parameter of that version (whether it can
 *   write it back: `writable`, else `reason`; the file that declares it, `source`), null for a document with none.
 */
export async function waitForXbfVersion(source, after, { wait = XBF_VERSION_WAIT_SECONDS, progress = null, fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const where = xbfDocumentSource(source);
  const counted = Number.isInteger(progress) && progress >= 0 ? `&progress=${progress}` : "";
  const query = `after=${encodeURIComponent(after || "")}&wait=${encodeURIComponent(wait)}${counted}`;
  const answer = await getJson(fetchImpl, `${where.base}/api/v1/documents/${encodeURIComponent(where.doc)}/version?${query}`,
    "the document's version", signal);
  const record = value => (value && typeof value === "object" && !Array.isArray(value) ? value : null);
  return { version: String(answer?.version || ""), building: record(answer?.building),
    failed: record(answer?.failed), progress: Number.isInteger(answer?.progress) ? answer.progress : null,
    parameters: Array.isArray(answer?.parameters) ? answer.parameters : null };
}

const placePoint = (m, p) => [0, 1, 2].map(row => m[row] * p[0] + m[4 + row] * p[1] + m[8 + row] * p[2] + m[12 + row]);

/**
 * An element's facts (a document's `facts`, measured on the part's shape in its own frame) where
 * the instance places them: its points (a centroid, an edge's ends, a vertex's position) through the
 * instance's world matrix (column-major, the structure's), and a face's exact box as the box of its
 * placed corners. Lengths and areas a placement does not change.
 * @param {object} facts
 * @param {number[]} matrix  The instance's 4x4 world matrix, column-major.
 */
export function placeXbfFacts(facts, matrix) {
  if (!facts || !Array.isArray(matrix) || matrix.length !== 16) return facts;
  const placed = { ...facts };
  if (Array.isArray(facts.centroid)) placed.centroid = placePoint(matrix, facts.centroid);
  if (Array.isArray(facts.position)) placed.position = placePoint(matrix, facts.position);
  if (Array.isArray(facts.endpoints)) placed.endpoints = facts.endpoints.map(point => placePoint(matrix, point));
  if (facts.box?.min && facts.box?.max) {
    const corners = [];
    for (const x of [facts.box.min[0], facts.box.max[0]]) for (const y of [facts.box.min[1], facts.box.max[1]]) {
      for (const z of [facts.box.min[2], facts.box.max[2]]) corners.push(placePoint(matrix, [x, y, z]));
    }
    placed.box = { min: [0, 1, 2].map(axis => Math.min(...corners.map(c => c[axis]))), max: [0, 1, 2].map(axis => Math.max(...corners.map(c => c[axis]))) };
  }
  return placed;
}
