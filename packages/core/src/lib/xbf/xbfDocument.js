// A kernel document -- a model's `.xbf`, a bare `.xbf`, a STEP -- read in the page: everything the viewer draws and
// asks of it -- its structure (prototypes with their names, geometry keys, colours and element names by ordinal;
// instances with world matrices; the tree; the mechanism; the parameters), one XBM2 buffer per prototype, read as
// views over its bytes (`xbm.js`), and, when a person asks, an element's facts -- each a piece
// the page looks for where it may be held already (`derivedStore.js`: the page's memory, the browser's store, the
// document's own store) and derives with the view core in this page (`libcad.js`) only where none holds it. The
// viewer's xbf renderer and the parity bench's headless stage both load through here, so they draw the same bytes.
//
// THE DOCUMENT IS OPENED ON NEED. Only the view core reads the document's file, and the page reads the file for it
// alone: at the first piece nothing holds (a structure not derived before, a part to mesh, a fact not asked before),
// an export, or a harness's `ready`. A document whose every piece is held is drawn without its file
// being read, and one of whose parts a few are missing is opened for those. Its structure is named by its own file's
// version, as its backend names it (`CadDocumentFile.version`: what says the bytes are these), so it is found before
// the file is read; a file its backend gives no version is opened every time.
//
// Where the bytes come from is the document's (`CadDocument`, whatever its backend: an engine's, a share's, files in
// hand): its own file's `read` and the version it is. What a live worker says of its parameters is the page's to
// join to them as it shows them (`xbfParameters.js`'s `xbfLiveParameters`), never kept here. This reader is the one every backend's kernel document is read by; it never
// knows which. Nothing here parses a URL or fetches.
//
// A part is derived once per geometry key: a new version of the document (or a preview, or the same geometry in
// another document) reads the parts whose keys it has not held and keeps the rest, buffers and the geometry built
// over them, as FreeCAD recomputes only the objects an edit touched; and what is derived is kept by what it was
// derived from, so a document opened again meshes nothing it meshed before. Beside the document, the page's own look
// of the regular display modes (`xbfLook.js`'s `xbfPageLook`, the same for every host).

import { createDerivedStore, derivedJsonBytes, derivedJsonValue } from "./derivedStore.js";
import { createXbfCache } from "./xbfCache.js";
import { xbfPageLook } from "./xbfLook.js";
import { readXbmPart, xbmUnmeshedFaces } from "./xbm.js";
import { VIEW_CORE_UNREADABLE } from "./libcad.js";

// Derived parts are kept as they come: a write as soon as this many wait, or this long after the first of them, so a
// page closed (or ended by its browser) while it meshed a document has kept nearly all it meshed, and the next open
// of it meshes the rest.
const CACHE_BATCH = 8;
const CACHE_WAIT_MS = 100;
// Parts are looked for this many at a time, so a document of thousands says how far it is as they come.
const FIND_BATCH = 128;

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

/**
 * The names a page keeps each piece it derives of a kernel document by, in every place (`derivedStore.js`), and asks a
 * server's store for it by: a document's structure by its format, its file's version (`CadDocumentFile.version`) and
 * the stem it is read under (`xbfStem`); a part's mesh by its geometry key and the tessellation it was made at; an
 * element's facts by its part's key, their kind and the element's ordinal. A server that makes pieces of a document
 * itself names them alike (`lib/xbf/derived-wire.json` holds every one to these).
 */
export const derivedId = {
  structure: (format, version, stem) => `${format}:${version}:${stem}`,
  mesh: (key, tessellation) => `${key}@${tessellation}`,
  fact: (key, kind, ordinal) => `${key}/${kind}/${Number(ordinal)}`,
};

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
const prototypeOf = prototype => Number.isInteger(prototype?.index) && prototype.index >= 0
  && (typeof prototype.key === 'string' || typeof prototype.key === 'number');
/**
 * A structure's bytes read and checked: its prototypes (each its index and key) and instances, each instance's matrix
 * finite numbers. Null for none or, unless `strict` (the core's own answer, which then throws), for one that does not
 * read (a store's: kept by the numbers that decide a structure's bytes, whatever module made it, and derived again
 * where it does not read, never a failed read).
 */
function structureOf(bytes, strict = false) {
  if (!bytes) { if (strict) throw new Error("it is empty"); return null; }
  try {
    const value = JSON.parse(new TextDecoder().decode(bytes));
    if (!Array.isArray(value?.prototypes) || !Array.isArray(value?.instances)) throw new Error("it has no prototypes and instances");
    if (!value.prototypes.every(prototypeOf)) throw new Error("a prototype has no index and key");
    if (!value.instances.every(instance => finiteMatrix(instance?.matrix))) throw new Error("an instance's placement is not finite numbers");
    return value;
  } catch (error) {
    if (strict) throw error;
    return null;
  }
}

/** Whether two structures name the same parts by the same indices: their prototypes' (index, key), in order. */
function samePrototypes(one, other) {
  return one.prototypes.length === other.prototypes.length
    && one.prototypes.every((prototype, at) => prototype.index === other.prototypes[at].index
      && String(prototype.key) === String(other.prototypes[at].key));
}

/** The core's structure of a document, where a store's was another (`samePrototypes`): its value and its bytes. */
class OtherStructure extends Error {
  constructor(structure, bytes) {
    super("the structure a store held is not the core's");
    this.name = "OtherStructure";
    this.structure = structure;
    this.bytes = bytes;
  }
}

/** The page's cache for `core` (its module's build), made once: null where its module cannot be named. */
const caches = new WeakMap();
export function cacheOf(core) {
  let held = caches.get(core);
  if (!held) {
    held = core.id().then(id => createXbfCache({ core: id }), () => null);
    caches.set(core, held);
  }
  return held;
}

/**
 * @typedef {object} XbfDocument
 * @property {{ doc: string, kind: string, file: string, fileVersion: string }} source  The document it was read as:
 *   its id and kind, and its own file's name and version.
 * @property {object} structure  The core's structure, with the version.
 * @property {string} version
 * @property {Map<string, ReturnType<typeof createPart>>} parts  By geometry key.
 * @property {object} look  The look of the regular display modes (`xbfLookOf`).
 * @property {(key: string, kind: "face" | "edge" | "vertex", ordinal: number) => Promise<object>} facts
 *   What the kernel measures of one element of a part (`placeXbfFacts` places them).
 * @property {(format: string) => Promise<Uint8Array>} exportBytes  The document as a STEP, an STL, a 3MF or a GLB.
 * @property {() => Promise<void>} ready  Opens the document in the core, and settles once the core holds it.
 * @property {{ derived: string[], cached: string[], kept: string[], fetched: string[],
 *   from: { memory: number, browser: number, disk: number, service: number, core: number }, opened: boolean, sourceMs: number,
 *   sourceBytes: number, structureMs: number, partsMs: number, bytes: number, structureCached: boolean,
 *   structureFrom: string }} load
 *   `derived`: the parts the core meshed; `cached`: read from a store; `kept`: held by `previous`; `fetched`: every
 *   part not kept (`derived` and `cached`); `from`: how many of the parts not kept each place gave (`core`: meshed);
 *   `structureFrom`: the place that gave the structure; `opened`: whether the read opened the document in the core
 *   (`sourceMs`, `sourceBytes`: its file read for that, 0 where it was not).
 * @property {() => void} release  Let go of its parts (the last holder disposes their geometry) and its core document.
 */

/**
 * Read a kernel document: its structure, then every part it holds that `previous` (an earlier version of the same
 * document, or any document read by the same core) does not, each from the nearest place that holds it
 * (`derivedStore.js`) and from the view core, which reads the document's own file (`document.read`), only where none
 * does; and, beside them, the look its regular modes are drawn in.
 *
 * @param {import("../../client/types.js").CadDocument} document  The document (an `.xbf`, a STEP), whatever its backend.
 * @param {{ core: import("./libcad.js").ViewCore, previous?: XbfDocument | { structure: object, parts: Map<string, object> } | null,
 *   cache?: object | null, signal?: AbortSignal, look?: (() => Promise<object>) | null,
 *   onProgress?: (progress: { phase: string, done: number, total: number }) => void,
 *   onRead?: (read: { version: string, bytes: number }) => void }} options
 *   `core`: the page's view core, which reads it; `cache`: the page's own store of what it derives (`cacheOf(core)`
 *   where not given, null for none); `look`: the look, where it is not the page's
 *   (`xbfPageLook`), null for none; `onProgress`: `read` while the file's bytes come (bytes done and to come), where
 *   the core is to open it, `geometry` with the parts in and to come; `onRead`: the file was read for the core.
 * @returns {Promise<XbfDocument>}
 */
export async function loadXbfDocument(document, { core, previous = null, cache, signal, look: lookOf = xbfPageLook, onProgress, onRead } = {}) {
  if (!core) throw new Error("a kernel document is read in the page by the view core: none was given");
  const own = document?.files?.[0];
  if (!own || typeof document.read !== "function") throw new Error("a kernel document is read from its own file: this document lists none");
  const started = performance.now();
  const looked = Promise.resolve().then(() => (lookOf ? lookOf() : null));
  // Read beside the document; a failure of it is reported once the structure is in.
  looked.catch(() => {});
  // A page whose policy refuses the core is told so before anything of the document is asked for.
  const refused = await core.blocked?.();
  if (refused) throw refused;
  const kept = await storeOf(core, cache, document.derived);
  // The name it is read under: its file's stem, by the engine's rule (a STEP's unnamed roots are named by it).
  const stem = xbfStem(document.name || own.name);
  // A STEP is read as its own bytes.
  const format = document.kind === "step" ? "step" : "xbf";
  const inCore = coreDocument(core, document, own, { stem, format });
  // The document in the core, for this read: its file read (and said, as it comes) at the first call.
  const open = () => inCore.open({ signal, onProgress, onRead });
  const letCoreGo = inCore.letGo;
  const aborted = () => { letCoreGo(); return signal.reason ?? new DOMException("aborted", "AbortError"); };
  const structureId = own.version ? derivedId.structure(format, own.version, stem) : "";
  // What a store held is read as the core's answer is, and one that does not read is the core's to answer again.
  const held = structureId && kept ? await kept.find("structure", [structureId], { signal }) : null;
  if (signal?.aborted) throw aborted();
  let parsed = structureOf(held?.values[0]);
  const structureFrom = parsed ? held.from[0] : "core";
  if (!parsed) {
    let structureBytes;
    try {
      structureBytes = await (await open()).structureBytes();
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
    // Kept only once it is read and checked: a store never holds what the page could not use.
    if (structureId) kept?.put("structure", structureId, exact(structureBytes));
  }
  if (signal?.aborted) throw aborted();
  try {
    return await partsOf(parsed, structureFrom);
  } catch (error) {
    if (!(error instanceof OtherStructure)) throw error;
    // A structure a store held that is not the one the core reads of the file (kept by a release whose numbers said
    // the same, its bytes not): the core's is read in its place, and kept in its place.
    if (structureId) kept?.put("structure", structureId, exact(error.bytes));
    return partsOf(error.structure, "core");
  }

  /** The document's parts, read by `parsed`, the structure `structureFrom` gave. */
  async function partsOf(parsed, structureFrom) {
    const structure = { ...parsed, version: String(document.version || own.version || "") };
    const structureMs = performance.now() - started;

    const parts = new Map();
    const derived = [];
    const cached = [];
    const keptKeys = [];
    const from = { memory: 0, browser: 0, disk: 0, service: 0, core: 0 };
    // A part is named to the core by its prototype's index, to everything else by its geometry key.
    const indexOf = new Map();
    for (const prototype of structure.prototypes) if (!indexOf.has(String(prototype.key))) indexOf.set(String(prototype.key), prototype.index);
    const wanted = [...indexOf.keys()];
    // A part's buffer is the core's tessellation of its geometry: one made at another tessellation is neither kept nor cached.
    const tessellation = structure.tessellation == null ? "" : String(structure.tessellation);
    const meshId = key => derivedId.mesh(key, tessellation);
    const same = String(previous?.structure?.tessellation ?? "") === tessellation;
    let missing = [];
    for (const key of wanted) {
      const before = same ? previous?.parts?.get(key) : undefined;
      if (before) { parts.set(key, before.retain()); keptKeys.push(key); } else missing.push(key);
    }
    let done = keptKeys.length;
    let partBytes = 0;
    const progress = () => onProgress?.({ phase: "geometry", done, total: wanted.length });
    // The core's module, fetched in the background (`ViewCore.prefetch`) once: at the first part no store holds, or once
    // the document is drawn. Never awaited: a document its stores hold is drawn before the module arrives.
    let prefetched = false;
    const prefetch = () => { if (!prefetched) { prefetched = true; core.prefetch?.(); } };
    progress();
    const partsStarted = performance.now();
    const releaseAll = () => {
      for (const part of parts.values()) part.release();
      letCoreGo();
    };
    try {
      if (missing.length && kept) {
        const still = [];
        for (let at = 0; at < missing.length; at += FIND_BATCH) {
          const keys = missing.slice(at, at + FIND_BATCH);
          const found = await kept.find("mesh", keys.map(meshId), { signal });
          if (signal?.aborted) throw signal.reason ?? new DOMException("aborted", "AbortError");
          keys.forEach((key, index) => {
            const buffer = found.values[index];
            if (!(buffer instanceof ArrayBuffer)) { still.push(key); return; }
            // One that does not read (a torn write, another page's) is the core's to mesh again.
            try { parts.set(key, createPart(key, buffer).retain()); } catch { still.push(key); return; }
            cached.push(key);
            from[found.from[index]] = (from[found.from[index]] || 0) + 1;
            partBytes += buffer.byteLength;
            done += 1;
          });
          progress();
          // A part none holds is the core's to mesh: its module is fetched now, beside the reads still to come.
          if (still.length) prefetch();
        }
        missing = still;
      }
      if (missing.length) {
        const meshing = await open();
        // A structure a store gave is the core's to confirm before it meshes by its indices: the document is open.
        if (structureFrom !== "core") {
          const bytes = await meshing.structureBytes();
          let coreStructure;
          try {
            coreStructure = structureOf(bytes, true);
          } catch (error) {
            throw unreadable(stem, `its structure is not one (${error.message})`, error);
          }
          if (!samePrototypes(coreStructure, structure)) throw new OtherStructure(coreStructure, bytes);
        }
        const writes = [];
        let timer = null;
        const flush = () => { clearTimeout(timer); timer = null; if (writes.length) kept?.putMany("mesh", writes.splice(0)); };
        try {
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
            from.core += 1;
            partBytes += buffer.byteLength;
            done += 1;
            writes.push([meshId(key), buffer]);
            if (writes.length >= CACHE_BATCH) flush();
            else timer ??= setTimeout(flush, CACHE_WAIT_MS);
            progress();
          }));
        } finally {
          // What was meshed before a part failed, or the read was given up, is kept all the same: the next read has it.
          flush();
        }
      }
    } catch (error) {
      // Read again by the core's structure (`OtherStructure`): its parts let go, the core's document held.
      if (error instanceof OtherStructure) for (const part of parts.values()) part.release();
      else releaseAll();
      throw error;
    }
    let look;
    try {
      look = await looked;
    } catch (error) {
      releaseAll();
      throw error;
    }
    // Drawn from what the stores held: the module is fetched now, not awaited, while the build that named it is
    // served, for what the person asks of the document next (an element's facts, an export, a new version).
    prefetch();
    return heldDocument({
      source: { doc: String(document.id || ""), kind: String(document.kind || ""), file: own.name, fileVersion: String(own.version || "") },
      structure, parts, look, indexOf, kept, inCore,
      load: { derived, cached, kept: keptKeys, fetched: [...derived, ...cached], from, opened: inCore.asked,
        sourceMs: Math.round(inCore.read.ms), sourceBytes: inCore.read.bytes,
        structureMs: Math.round(structureMs), partsMs: Math.round(performance.now() - partsStarted), bytes: partBytes,
        structureCached: structureFrom !== "core", structureFrom },
    });
  }
}

/** `bytes` as a buffer of exactly them (a piece is kept as an `ArrayBuffer`): its own where it is one already. */
const exact = bytes => (bytes instanceof ArrayBuffer ? bytes
  : bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength ? bytes.buffer
    : bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));

/**
 * The places what `core` derives of `document` is looked for and kept in (`createDerivedStore`): the page's own
 * store (`cache`; the one made for `core` where not given, none for null), then the document's (`remote`); null
 * where there is neither.
 */
async function storeOf(core, cache, remote) {
  const own = await (cache === undefined ? cacheOf(core) : cache);
  if (!remote) return own ? createDerivedStore({ producer: "", cache: own }) : null;
  // The document's store keeps a piece under the module that derived it: a core that cannot be named has none there.
  const producer = await Promise.resolve().then(() => core.id()).catch(() => "");
  return own || producer ? createDerivedStore({ producer, cache: own, remote: producer ? remote : null }) : null;
}

/**
 * The core's hold of a document: its own file read, and opened in the core, at its first need (`open`), and let go
 * at once where it is open, else as soon as it is. The bytes are handed to the core and not kept here: the core
 * keeps what it reads while it holds it. A read of the file that fails (its backend away for a moment) is asked
 * again at the next need; what the core refuses of the bytes it refuses for as long as this holds them.
 */
function coreDocument(core, document, own, { stem, format }) {
  let opened = null;
  let handle = null;
  let letGo = false;
  // Listeners for the core's failure of it, told once it is open: one that never opens fails nothing.
  const attaching = new Set();
  const read = { ms: 0, bytes: 0 };
  return {
    /** What reading the file took, where it was read. */
    read,
    /** Whether anything asked for the document in the core. */
    get asked() { return opened !== null; },
    /** `signal`, `onProgress` and `onRead` are the first caller's: the read it starts is the one every caller awaits. */
    open({ signal, onProgress, onRead } = {}) {
      if (opened) return opened;
      let unread = true;
      const mine = (async () => {
        const began = performance.now();
        onProgress?.({ phase: "read", done: 0, total: own.size || 0 });
        const bytes = await document.read(own.name, { signal, ...(onProgress ? { onProgress: (done, total) => onProgress({ phase: "read", done, total }) } : {}) });
        unread = false;
        // The version read, before anything is derived of it: a reader whose read fails after this knows which one failed.
        onRead?.({ version: String(document.version || ""), bytes: bytes.byteLength });
        read.ms = performance.now() - began;
        read.bytes = bytes.byteLength;
        const digest = await xbfDigest(bytes);
        const found = await core.open(bytes, { digest, stem, format, signal });
        // A document let go before the core had it open lets the core's go the moment it is.
        if (letGo) { found.release(); throw new DOMException("The document was let go.", "AbortError"); }
        handle = found;
        for (const attach of attaching) attach(found);
        attaching.clear();
        return found;
      })();
      opened = mine;
      mine.catch(() => { if (unread && opened === mine && !letGo) opened = null; });
      return mine;
    },
    /** `listener(error)` if the core's reader of the document fails, from when it is open; answers how to stop. */
    onFail(listener) {
      let stop = null;
      let gone = false;
      const attach = (found) => { if (!gone) stop = found.onFail?.(listener) || null; };
      if (handle) attach(handle); else attaching.add(attach);
      return () => { gone = true; attaching.delete(attach); stop?.(); };
    },
    letGo() {
      if (letGo) return;
      letGo = true;
      attaching.clear();
      if (handle) handle.release();
    },
  };
}

/**
 * The document the page holds once it is read (`XbfDocument`), made apart from its read so that it keeps nothing the
 * read alone needed (the read's progress, the `previous` it kept parts of): a page that holds one version holds no
 * earlier one through it. Let go, it holds neither its parts nor the facts it was asked.
 */
function heldDocument({ source, structure, parts, look, load, indexOf, kept, inCore }) {
  const open = () => inCore.open();
  // Facts, by geometry key: an element's facts are the same in every document that holds its part.
  const facts = new Map();
  let released = false;
  /** A piece that is a value (`kind` `id`): what a store holds of it, else what `derive` answers of the document in the core, then kept. */
  async function valueOf(kind, id, derive) {
    const known = derivedJsonValue(await kept?.get(kind, id).catch(() => undefined));
    if (known) return known;
    const found = await derive(await open());
    if (found && typeof found === "object") kept?.put(kind, id, derivedJsonBytes(found));
    return found;
  }
  /** One asking of `id` at a time, held while the document is; a failure is asked again. */
  function once(asked, id, ask) {
    let held = asked.get(id);
    if (!held) {
      held = ask();
      asked.set(id, held);
      held.catch(() => { if (asked.get(id) === held) asked.delete(id); });
    }
    return held;
  }
  return {
    source,
    structure,
    version: structure.version,
    parts,
    look,
    load,
    facts(key, kind, ordinal) {
      if (!["face", "edge", "vertex"].includes(kind)) return Promise.reject(new Error(`no ${kind} facts: an element is a face, an edge or a vertex`));
      if (!indexOf.has(String(key))) return Promise.reject(Object.assign(new Error(`no part ${key} in this document`), { status: 404 }));
      const id = derivedId.fact(key, kind, ordinal);
      return once(facts, id, () => valueOf("fact", id, found => found.fact(indexOf.get(String(key)), kind, Number(ordinal))));
    },
    async exportBytes(format) { return (await open()).exportBytes(format); },
    /**
     * `listener(error)` if the page's reader of this document fails (its bytes trapped it, it stopped twice), from
     * when the core holds it: nothing is opened to listen.
     */
    onCoreFailure: listener => inCore.onFail(listener),
    /** Opens the document in the core where nothing has yet, and settles once the core holds it. */
    ready: () => open().then(() => undefined),
    release() {
      if (released) return;
      released = true;
      for (const part of parts.values()) part.release();
      parts.clear();
      facts.clear();
      inCore.letGo();
    }
  };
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
