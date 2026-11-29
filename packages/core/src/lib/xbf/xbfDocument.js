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
import { VIEW_CORE_UNREADABLE } from "./viewCore.js";

// `<base>/api/v1/documents/<kind>/<id>`: a document of one of the engine's kinds (`xbf`, `step`).
const DOC_PATH = /^((.*)\/api\/v1\/documents\/([a-z0-9]+)\/([^/?#]+))\/?$/;
// How long a version request waits on the engine for a new version, in seconds (the engine caps it at 60).
export const XBF_VERSION_WAIT_SECONDS = 25;
// Derived parts are written to the cache as they come: a write as soon as this many wait, or this long after the
// first of them, so a page closed soon after it drew a document has kept nearly all of it.
const CACHE_BATCH = 8;
const CACHE_WAIT_MS = 100;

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

/**
 * A served document's file's bytes, as its engine answers `GET <url>/source` (an `.xbf`, or a STEP's own), the version
 * they are of (its `x-cad-version`, what the engine's version route answers for them, and nothing else: the version is
 * never read off the validator) and their validator (its `etag`, which names the bytes themselves: what a ranged read
 * is assembled by, the CAD app's tunnel's, and what says whether they changed).
 * @returns {Promise<{ bytes: Uint8Array, version: string, validator: string }>}
 */
export async function readXbfSource(url, { fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const where = xbfDocumentSource(url);
  const response = await fetchImpl(`${where.url}/source`, { signal, cache: "no-store" });
  if (!response.ok) throw await failure(response, "the document's file");
  const version = (response.headers.get("x-cad-version") || "").trim().replace(/^"|"$/g, "");
  return { bytes: new Uint8Array(await response.arrayBuffer()), version, validator: response.headers.get("etag") || "" };
}

// How many times a document's file is read before the page takes what it read: it changed while it was read.
const SOURCE_READS = 3;

/**
 * An engine's document as the page reads it: its bytes and their version (`readXbfSource`), and what only the engine
 * knows of that version, which its version route answers at once (`parameters`: whether each can be written back).
 *
 * The bytes are the version their answer names (its `x-cad-version`, the file's as it was opened) only if the file was
 * not written while they were read: so the engine's version is asked after them, and bytes it does not name (the file
 * rewritten meanwhile, which may have torn them) are read again, as is a read the transport broke off (the CAD app's
 * tunnel ends one whose parts are of two bodies, by their `etag`, which names the bytes). The engine's version is its file's time and size: a replacement that keeps both keeps the version,
 * which this cannot see (nor does the version wait wake for it).
 * After `SOURCE_READS` the last bytes are taken without the facts: the next wait answers at once with the version the
 * engine has, which is read in turn.
 * @returns {Promise<{ bytes: Uint8Array, version: string, live: { parameters: object[] | null } | null, reads: number }>}
 */
export async function readEngineXbf(url, { fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  for (let reads = 1; ; reads += 1) {
    let source;
    try {
      source = await readXbfSource(url, { fetch: fetchImpl, signal });
    } catch (error) {
      // A body the transport broke off (it is not an answer of the engine's, which has a status) is read again.
      if (signal?.aborted || error?.status || !(error instanceof TypeError) || reads >= SOURCE_READS) throw error;
      continue;
    }
    const answer = await waitForXbfVersion(url, "", { wait: 0, fetch: fetchImpl, signal });
    const named = !source.version || !answer.version || answer.version === source.version;
    if (named || reads >= SOURCE_READS) {
      const version = source.version || answer.version;
      // (`stale`: the facts were of another version, so none are taken.)
      return { ...source, version, live: answer.version === version ? { parameters: answer.parameters } : { parameters: null, stale: true }, reads };
    }
  }
}

/**
 * The name the engine gives a document's file (`Path(file).stem`): its base name without its last suffix -- what a
 * STEP's root is named where its file names none, the tree of one with several roots, and an export of it. A name
 * whose only dot leads it or ends it (`.part`, `plate.`) is its own stem, as Python's is. The one rule every reader of
 * a file document applies, once, from the file's name (a share's manifest names a file by its base name, a model by
 * its own name, which is already one).
 */
export function xbfStem(name) {
  const base = String(name || "").split(/[\\/]/).pop();
  const dot = base.lastIndexOf(".");
  return dot <= 0 || dot === base.length - 1 ? base : base.slice(0, dot);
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

/**
 * A document the page could not use what the view core answered of (a structure or a part that does not read, or holds
 * a number that is not finite): refused, as the core's own refusals are (`VIEW_CORE_UNREADABLE`), never as the parse
 * error itself.
 */
function unreadable(stem, what, cause) {
  return Object.assign(new Error(`${stem || "This document"} cannot be read in this page: the viewer's CAD reader answered `
    + `what the page cannot use: ${what}.`), { code: VIEW_CORE_UNREADABLE, cause });
}

const finiteMatrix = matrix => matrix == null || (Array.isArray(matrix) && matrix.every(Number.isFinite));
/**
 * A structure's bytes read and checked: its prototypes and instances, each instance's matrix finite numbers. Null for
 * none or, unless `strict` (the core's own answer, which then throws), for one that does not read (a cache's).
 */
function structureOf(bytes, strict = false) {
  if (!bytes) { if (strict) throw new Error("it is empty"); return null; }
  try {
    const value = JSON.parse(new TextDecoder().decode(bytes));
    if (!Array.isArray(value?.prototypes) || !Array.isArray(value?.instances)) throw new Error("it has no prototypes and instances");
    if (!value.instances.every(instance => finiteMatrix(instance?.matrix))) throw new Error("an instance's placement is not finite numbers");
    return value;
  } catch (error) {
    if (strict) throw error;
    return null;
  }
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
      return { ...row, writable, reason: writable ? null : (typeof said?.reason === "string" && said.reason) || (live && !live.stale ? "no_worker" : "unavailable"),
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
 * @property {() => Promise<void>} ready  Settles once the core holds the document (a pick needs it).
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
 *   onProgress?: (progress: { phase: string, done: number, total: number }) => void }} [options]
 *   `onProgress`: `read` while the bytes come, `geometry` with the parts in and to come.
 * @returns {Promise<XbfDocument>}
 */
export async function loadXbfDocument(served, { previous = null, cache, signal, onProgress, onRead } = {}) {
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
  // A page whose policy refuses the core is told so before the document's bytes are fetched.
  const refused = await core.blocked?.();
  if (refused) throw refused;
  const kept = await (cache === undefined ? cacheOf(core) : cache);
  onProgress?.({ phase: "read", done: 0, total: 0 });
  const source = await (served.read ? served.read({ signal }) : readEngineXbf(where.url, { fetch: fetchImpl, signal }));
  const bytes = source.bytes instanceof Uint8Array ? source.bytes : new Uint8Array(source.bytes);
  // The version read, before anything is derived of it: a reader whose read fails after this knows which one failed.
  onRead?.({ version: String(source.version || ""), bytes: bytes.byteLength });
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
  const open = () => opened || (opened = core.open(bytes, { digest, stem, format, signal }).then((found) => {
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
  // What the cache held is read as the core's answer is, and one that does not read is the core's to answer again.
  let parsed = structureOf(await kept?.get("structure", structureId).catch(() => undefined));
  if (parsed) {
    structureCached = true;
    // Opened all the same, so the first pick does not wait for the core to start: not awaited here.
    open().catch(() => {});
  } else {
    let structureBytes;
    try {
      first = await open();
      structureBytes = await first.structureBytes();
    } catch (error) {
      letCoreGo();
      throw error;
    }
    try {
      parsed = structureOf(structureBytes, true);
    } catch (error) {
      letCoreGo();
      throw unreadable(stem, `its structure is not one (${error.message})`, error);
    }
    // Kept only once it is read and checked: a cache never holds what the page could not use.
    kept?.put("structure", structureId, structureBytes);
  }
  if (signal?.aborted) { letCoreGo(); throw signal.reason ?? new DOMException("aborted", "AbortError"); }
  // What the engine knows live of the parameters is of the version its answer named: where that was not this one (a
  // build landed between the two answers), the version before's word on each parameter stands until the next
  // version's answer, rather than every row turning read-only for that while.
  const carried = source.live?.stale && Array.isArray(previous?.structure?.parameters)
    ? { parameters: previous.structure.parameters.map(({ name, writable, reason, source: file }) => ({ name, writable, reason, source: file })) }
    : source.live;
  const structure = xbfLiveStructure(parsed, carried, String(source.version || digest));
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
      let timer = null;
      const flush = () => { clearTimeout(timer); timer = null; if (writes.length) kept?.putMany("mesh", writes.splice(0)); };
      await Promise.all(missing.map(async (key) => {
        const buffer = await meshing.mesh(indexOf.get(key), { signal });
        let part;
        try {
          part = createPart(key, buffer);
        } catch (error) {
          throw unreadable(stem, `its part ${key} is not a mesh (${error.message})`, error);
        }
        parts.set(key, part.retain());
        derived.push(key);
        partBytes += buffer.byteLength;
        done += 1;
        writes.push([meshId(key), buffer]);
        if (writes.length >= CACHE_BATCH) flush();
        else timer ??= setTimeout(flush, CACHE_WAIT_MS);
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
    /** `listener(error)` if the page's reader of this document fails (its bytes trapped it, it stopped twice). */
    onCoreFailure(listener) {
      let stop = () => {};
      let gone = false;
      open().then((found) => { if (!gone) stop = found.onFail?.(listener) || stop; }, () => {});
      return () => { gone = true; stop(); };
    },
    /** Once the core holds the document: what a first pick waits for. */
    ready: () => open().then(() => undefined),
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
  // A fact the core gives as null (a point it has none of) stays null: only three numbers are a point to place.
  const point = value => Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
  if (point(facts.centroid)) placed.centroid = placePoint(matrix, facts.centroid);
  if (point(facts.position)) placed.position = placePoint(matrix, facts.position);
  if (Array.isArray(facts.endpoints)) placed.endpoints = facts.endpoints.map(each => (point(each) ? placePoint(matrix, each) : each));
  if (point(facts.box?.min) && point(facts.box?.max)) {
    const corners = [];
    for (const x of [facts.box.min[0], facts.box.max[0]]) for (const y of [facts.box.min[1], facts.box.max[1]]) {
      for (const z of [facts.box.min[2], facts.box.max[2]]) corners.push(placePoint(matrix, [x, y, z]));
    }
    placed.box = { min: [0, 1, 2].map(axis => Math.min(...corners.map(c => c[axis]))), max: [0, 1, 2].map(axis => Math.max(...corners.map(c => c[axis]))) };
  }
  return placed;
}
