// A kernel document -- a model's `.xbf`, a bare `.xbf`, a STEP -- read in the page: everything the viewer draws and
// asks of it -- its structure (prototypes with their names, geometry keys, colours and element names by ordinal;
// instances with world matrices; the tree; the mechanism; the parameters), one XBM2 buffer per prototype, read as
// views over its bytes (`xbm.js`), and, when a person asks, an element's facts. The viewer's xbf renderer and the
// parity bench's headless stage both load through here, so they draw the same bytes.
//
// WHERE IT COMES FROM. A document whose backend makes what a page draws of it (a local viewer's, `CadDerivedStore`'s
// `makes`: the document's reader makes it, `lib/derivedClient.js`) is read from its backend alone: its structure,
// then each part's mesh, asked again while the backend is still making it, and, at the first pick in a part, the
// part's whole element table, which answers every pick in it; nothing of it is derived here (a parameter preview a
// local viewer serves is one such document). Any other -- a hosted share, files in hand -- is derived in this page by the view core
// (`libcad.js`), each piece looked for first in the document's own store where it has one (`derivedStore.js`: a
// hosted revision's pieces).
//
// THE DOCUMENT IS OPENED ON NEED. Only the view core reads the document's file, and the page reads the file for it
// alone: at the first piece nothing holds (a structure, a part to mesh, a fact), an export, or a harness's `ready`. A
// document whose every piece is held is drawn without its file being read. Its structure is named by its own file's
// version, as its backend names it (`CadDocumentFile.version`: what says the bytes are these), so it is found before
// the file is read.
//
// Where the bytes come from is the document's (`CadDocument`, whatever its backend: an engine's, a share's, files in
// hand): its own file's `read` and the version it is. What a live worker says of its parameters is the page's to
// join to them as it shows them (`xbfParameters.js`'s `xbfLiveParameters`), never kept here. This reader is the one every backend's kernel document is read by; it never
// knows which. Nothing here parses a URL or fetches.
//
// A part is read once per geometry key: a new version of the document (or a preview, or the same geometry in another
// document) reads the parts whose keys it has not held and keeps the rest, buffers and the geometry built over them,
// as FreeCAD recomputes only the objects an edit touched. Beside the document, the page's own look of the regular
// display modes (`xbfLook.js`'s `xbfPageLook`, the same for every host).

import { createDerivedStore } from "./derivedStore.js";
import { xbfPageLook } from "./xbfLook.js";
import { readXbmPart, xbmUnmeshedFaces } from "./xbm.js";
import { VIEW_CORE_UNREADABLE } from "./libcad.js";

// Parts are looked for this many at a time, so a document of thousands says how far it is as they come.
const FIND_BATCH = 128;
// Where a part's whole table (libcad's `elements`) holds each kind of element's facts, by ordinal.
const ELEMENTS = { face: "faces", edge: "edges", vertex: "vertices" };
// A document whose backend has none of the version the page holds: it moved, and is opened again
// (`client/engineDocuments.js`'s `DOCUMENT_MOVED`).
const DOCUMENT_MOVED = "cad-document-moved";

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
 * The names a page asks a server for each piece of a kernel document by: a document's structure by its format, its
 * file's version (`CadDocumentFile.version`) and the stem it is read under (`xbfStem`); a part's mesh, and its whole
 * element table, by its geometry key and the tessellation it was made at; an element's facts by its part's key, their
 * kind and the element's ordinal; a DXF's drawing as a structure, by its file's version and stem. Every server of
 * them names them alike (`lib/xbf/derived-wire.json` holds every one
 * to these).
 */
export const derivedId = {
  structure: (format, version, stem) => `${format}:${version}:${stem}`,
  mesh: (key, tessellation) => `${key}@${tessellation}`,
  elements: (key, tessellation) => `${key}@${tessellation}`,
  drawing: (version, stem) => `dxf:${version}:${stem}`,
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
 * @property {(format: string) => Promise<Uint8Array>} exportBytes  The document as a STEP, an STL, a 3MF or a GLB:
 *   of a document its backend makes, the backend's (its `exports`), else the core's.
 * @property {() => Promise<void>} ready  Opens the document in the core, and settles once the core holds it.
 * @property {{ derived: string[], cached: string[], kept: string[], fetched: string[],
 *   from: { disk: number, service: number, core: number }, opened: boolean, sourceMs: number,
 *   sourceBytes: number, structureMs: number, partsMs: number, bytes: number, structureCached: boolean,
 *   structureFrom: string }} load
 *   `derived`: the parts the core meshed; `cached`: read from a store (the backend's, or a revision's pieces);
 *   `kept`: held by `previous`; `fetched`: every part not kept (`derived` and `cached`); `from`: how many of the
 *   parts not kept each place gave (`disk`: a local viewer's, `service`: a hosted revision's, `core`: meshed);
 *   `structureFrom`: the place that gave the structure; `opened`: whether the read opened the document in the core
 *   (`sourceMs`, `sourceBytes`: its file read for that, 0 where it was not).
 * @property {() => void} release  Let go of its parts (the last holder disposes their geometry) and its core document.
 */

/**
 * Read a kernel document: its structure, then every part it holds that `previous` (an earlier version of the same
 * document, or any document read by the same core) does not, each from its backend where that makes them
 * (`document.derived.makes`), else from its store where it has one (`derivedStore.js`) and from the view core, which
 * reads the document's own file (`document.read`), where that does not hold it; and, beside them, the look its
 * regular modes are drawn in.
 *
 * @param {import("../../client/types.js").CadDocument} document  The document (an `.xbf`, a STEP), whatever its backend.
 * @param {{ core: import("./libcad.js").ViewCore, previous?: XbfDocument | { structure: object, parts: Map<string, object> } | null,
 *   signal?: AbortSignal, look?: (() => Promise<object>) | null,
 *   onProgress?: (progress: { phase: string, done: number, total: number }) => void,
 *   onRead?: (read: { version: string, bytes: number }) => void }} options
 *   `core`: the page's view core, which reads it where its backend does not make it (and then answers an element's
 *   facts), and answers its exports; `look`: the look, where it is not the page's
 *   (`xbfPageLook`), null for none; `onProgress`: `read` while the file's bytes come (bytes done and to come), where
 *   the core is to open it, `geometry` with the parts in and to come; `onRead`: the file was read for the core.
 * @returns {Promise<XbfDocument>}
 */
export async function loadXbfDocument(document, { core, previous = null, signal, look: lookOf = xbfPageLook, onProgress, onRead } = {}) {
  const own = document?.files?.[0];
  if (!own || typeof document.read !== "function") throw new Error("a kernel document is read from its own file: this document lists none");
  if (!core && !(document.derived?.makes && own.version)) throw new Error("a kernel document is read in the page by the view core: none was given");
  const started = performance.now();
  const looked = Promise.resolve().then(() => (lookOf ? lookOf() : null));
  // Read beside the document; a failure of it is reported once the structure is in.
  looked.catch(() => {});
  // The name it is read under: its file's stem, by the engine's rule (a STEP's unnamed roots are named by it).
  const stem = xbfStem(document.name || own.name);
  // A STEP is read as its own bytes.
  const format = document.kind === "step" ? "step" : "xbf";
  const inCore = coreDocument(core, document, own, { stem, format });
  if (document.derived?.makes && own.version) {
    return madeDocument(document, { own, stem, format, inCore, previous, signal, looked, started, onProgress });
  }
  // A page whose policy refuses the core is told so before anything of the document is asked for.
  const refused = await core.blocked?.();
  if (refused) throw refused;
  const kept = await storeOf(core, document.derived);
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
  }
  if (signal?.aborted) throw aborted();
  try {
    return await partsOf(parsed, structureFrom);
  } catch (error) {
    if (!(error instanceof OtherStructure)) throw error;
    // A structure a store held that is not the one the core reads of the file (kept by a release whose numbers said
    // the same, its bytes not): the core's is read in its place.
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
    const from = { disk: 0, service: 0, core: 0 };
    // A part is named to the core by its prototype's index, to everything else by its geometry key.
    const indexOf = new Map();
    for (const prototype of structure.prototypes) if (!indexOf.has(String(prototype.key))) indexOf.set(String(prototype.key), prototype.index);
    const wanted = [...indexOf.keys()];
    // A part's buffer is the core's tessellation of its geometry: one made at another tessellation is not kept.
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
          progress();
        }));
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
      structure, parts, look, indexOf, inCore,
      load: { derived, cached, kept: keptKeys, fetched: [...derived, ...cached], from, opened: inCore.asked,
        sourceMs: Math.round(inCore.read.ms), sourceBytes: inCore.read.bytes,
        structureMs: Math.round(structureMs), partsMs: Math.round(performance.now() - partsStarted), bytes: partBytes,
        structureCached: structureFrom !== "core", structureFrom },
    });
  }
}

/**
 * Where what `core` derives of `document` is looked for first (`createDerivedStore`): the document's store
 * (`remote`, a hosted revision's pieces); null where it has none, or the core cannot be named (the store keeps a piece
 * under the module that reads it).
 */
async function storeOf(core, remote) {
  if (!remote) return null;
  const producer = await Promise.resolve().then(() => core.id()).catch(() => "");
  return producer ? createDerivedStore({ producer, remote }) : null;
}

/** The error of a document whose backend has none of the version the page holds: it is opened again. */
const moved = (stem, what) => Object.assign(new Error(`${stem || "The document"} changed while it was read: its backend has no ${what} of the version this page holds.`),
  { code: DOCUMENT_MOVED });

/**
 * A document read from its backend, which makes what it lacks of it (`loadXbfDocument`, `document.derived.makes`):
 * its structure, then each part `previous` does not hold, asked of the backend (which answers a piece it is still
 * making when it is made), nothing derived and the core not opened. A piece the backend has none of is the version
 * moved (`DOCUMENT_MOVED`); one that does not read is the document unreadable, as the core's would be.
 */
async function madeDocument(document, { own, stem, format, inCore, previous, signal, looked, started, onProgress }) {
  const derived = document.derived;
  const aborted = () => signal.reason ?? new DOMException("aborted", "AbortError");
  const [structureBytes] = await derived.read("", "structure", [derivedId.structure(format, own.version, stem)], { signal });
  if (signal?.aborted) throw aborted();
  if (!(structureBytes instanceof ArrayBuffer)) throw moved(stem, "structure");
  let parsed;
  try {
    parsed = structureOf(structureBytes, true);
  } catch (error) {
    throw unreadable(stem, `its structure is not one (${error.message})`, error);
  }
  const structure = { ...parsed, version: String(document.version || own.version || "") };
  const structureMs = performance.now() - started;
  const parts = new Map();
  const cached = [];
  const keptKeys = [];
  const indexOf = new Map();
  for (const prototype of structure.prototypes) if (!indexOf.has(String(prototype.key))) indexOf.set(String(prototype.key), prototype.index);
  const wanted = [...indexOf.keys()];
  const tessellation = structure.tessellation == null ? "" : String(structure.tessellation);
  const same = String(previous?.structure?.tessellation ?? "") === tessellation;
  const missing = [];
  for (const key of wanted) {
    const before = same ? previous?.parts?.get(key) : undefined;
    if (before) { parts.set(key, before.retain()); keptKeys.push(key); } else missing.push(key);
  }
  let done = keptKeys.length;
  let partBytes = 0;
  const progress = () => onProgress?.({ phase: "geometry", done, total: wanted.length });
  progress();
  const partsStarted = performance.now();
  try {
    for (let at = 0; at < missing.length; at += FIND_BATCH) {
      const keys = missing.slice(at, at + FIND_BATCH);
      const found = await derived.read("", "mesh", keys.map(key => derivedId.mesh(key, tessellation)), { signal,
        onFound(index, buffer) {
          const key = keys[index];
          let part;
          try {
            part = createPart(key, buffer);
          } catch (error) {
            throw unreadable(stem, `its part ${key} is not a mesh (${error.message})`, error);
          }
          parts.set(key, part.retain());
          cached.push(key);
          partBytes += buffer.byteLength;
          done += 1;
          progress();
        } });
      if (signal?.aborted) throw aborted();
      const lacking = keys.find((key, index) => !(found[index] instanceof ArrayBuffer));
      if (lacking !== undefined) throw moved(stem, `mesh of its part ${lacking}`);
    }
  } catch (error) {
    for (const part of parts.values()) part.release();
    inCore.letGo();
    throw error;
  }
  let look;
  try {
    look = await looked;
  } catch (error) {
    for (const part of parts.values()) part.release();
    inCore.letGo();
    throw error;
  }
  return heldDocument({
    source: { doc: String(document.id || ""), kind: String(document.kind || ""), file: own.name, fileVersion: String(own.version || "") },
    structure, parts, look, indexOf, inCore, tables: { derived, tessellation, stem },
    // Its files written as others by the backend that made it, of the version read: the page writes none.
    exported: typeof document.exports?.bytes === "function" ? format => document.exports.bytes(format) : null,
    load: { derived: [], cached, kept: keptKeys, fetched: [...cached], from: { disk: 0, service: 0, core: 0, [derived.name]: cached.length },
      opened: false, sourceMs: 0, sourceBytes: 0, structureMs: Math.round(structureMs),
      partsMs: Math.round(performance.now() - partsStarted), bytes: partBytes, structureCached: true, structureFrom: derived.name },
  });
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
 * earlier one through it. Let go, it holds neither its parts nor the facts it was asked. `tables`, of a document read
 * from a backend that makes what it lacks (`madeDocument`): an element's facts are read from that backend, the whole
 * table of its part at the part's first pick (`derivedId.elements`), never asked of the core.
 */
function heldDocument({ source, structure, parts, look, load, indexOf, inCore, tables = null, exported = null }) {
  const open = () => inCore.open();
  // Facts, by geometry key: an element's facts are the same in every document that holds its part.
  const facts = new Map();
  // A part's whole table of its elements' facts, by its geometry key, read from the backend at its first pick.
  const tablesOf = new Map();
  const decoder = new TextDecoder();
  /** Part `key`'s table, read from the backend that makes it (`tables`). */
  async function tableOf(key) {
    const [bytes] = await tables.derived.read("", "elements", [derivedId.elements(key, tables.tessellation)]);
    if (!(bytes instanceof ArrayBuffer)) throw moved(tables.stem, `elements of its part ${key}`);
    try {
      return JSON.parse(decoder.decode(bytes));
    } catch (error) {
      throw unreadable(tables.stem, `its part ${key}'s elements are not a table (${error.message})`, error);
    }
  }
  let released = false;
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
      if (tables) {
        return once(facts, id, async () => {
          const table = await once(tablesOf, String(key), () => tableOf(String(key)));
          const found = table?.[ELEMENTS[kind]]?.[String(Number(ordinal))];
          if (!found) throw Object.assign(new Error(`no ${kind} ${ordinal} in part ${key}`), { status: 404 });
          return found;
        });
      }
      return once(facts, id, async () => (await open()).fact(indexOf.get(String(key)), kind, Number(ordinal)));
    },
    async exportBytes(format) { return exported ? exported(format) : (await open()).exportBytes(format); },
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
      tablesOf.clear();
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
