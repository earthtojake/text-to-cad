// A kernel document -- a model's `.xbf`, a bare `.xbf`, a STEP -- read in the page: everything the viewer draws and
// asks of it -- its structure (prototypes with their names, geometry keys, colours and element names by ordinal;
// instances with world matrices; the tree; the mechanism; the parameters), one XBM2 buffer per prototype, read as
// views over its bytes (`xbm.js`), and, when a person asks, an element's facts. The viewer's xbf renderer and the
// parity bench's headless stage both load through here, so they draw the same bytes.
//
// WHERE IT COMES FROM. A document is read from what its backend makes of it (`CadDerivedStore`'s `makes`: a local
// viewer's, `lib/derivedClient.js`, whose document's reader makes what its store lacks): its structure, then each
// part's mesh, asked again while the backend is still making it, and, at the first pick in a part, the part's whole
// element table, which answers every pick in it. Nothing of it is derived here, and its file is never read: a
// parameter preview a local viewer serves is one such document, its exports are its backend's (`exports`). A document
// whose backend makes none of it is not read here.
//
// Its structure is named by its own file's version, as its backend names it (`CadDocumentFile.version`: what says the
// bytes are these). What a live worker says of its parameters is the page's to join to them as it shows them
// (`xbfParameters.js`'s `xbfLiveParameters`), never kept here. This reader is the one every backend's kernel document
// is read by; it never knows which. Nothing here parses a URL or fetches.
//
// A part is read once per geometry key: a new version of the document (or a preview, or the same geometry in another
// document) reads the parts whose keys it has not held and keeps the rest, buffers and the geometry built over them,
// as FreeCAD recomputes only the objects an edit touched. Beside the document, the page's own look of the regular
// display modes (`xbfLook.js`'s `xbfPageLook`, the same for every host).

import { xbfPageLook } from "./xbfLook.js";
import { readXbmPart, xbmUnmeshedFaces } from "./xbm.js";
import { DOCUMENT_UNREADABLE } from "../unreadable.js";
import { documentTypeId, documentTypeIdOfName } from "../fileFormats.js";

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
 * A document the page could not use what its backend answered of (a structure or a part that does not read, or holds
 * a number that is not finite): refused as unreadable (`DOCUMENT_UNREADABLE`), as the backend's own refusals are,
 * never as the parse error itself.
 */
function unreadable(stem, what, cause) {
  return Object.assign(new Error(`${stem || "This document"} cannot be read in this page: the viewer's CAD reader answered `
    + `what the page cannot use: ${what}.`), { code: DOCUMENT_UNREADABLE, cause });
}

const finiteMatrix = matrix => matrix == null || (Array.isArray(matrix) && matrix.every(Number.isFinite));
const prototypeOf = prototype => Number.isInteger(prototype?.index) && prototype.index >= 0
  && (typeof prototype.key === 'string' || typeof prototype.key === 'number');
/**
 * A structure's bytes read and checked: its prototypes (each its index and key) and instances, each instance's matrix
 * finite numbers. Throws what is wrong with one that does not read.
 */
function structureOf(bytes) {
  if (!bytes) throw new Error("it is empty");
  const value = JSON.parse(new TextDecoder().decode(bytes));
  if (!Array.isArray(value?.prototypes) || !Array.isArray(value?.instances)) throw new Error("it has no prototypes and instances");
  if (!value.prototypes.every(prototypeOf)) throw new Error("a prototype has no index and key");
  if (!value.instances.every(instance => finiteMatrix(instance?.matrix))) throw new Error("an instance's placement is not finite numbers");
  return value;
}

/**
 * @typedef {object} XbfDocument
 * @property {{ doc: string, kind: string, file: string, fileVersion: string }} source  The document it was read as:
 *   its id and kind, and its own file's name and version.
 * @property {object} structure  The backend's structure, with the version.
 * @property {string} version
 * @property {Map<string, ReturnType<typeof createPart>>} parts  By geometry key.
 * @property {object} look  The look of the regular display modes (`xbfLookOf`).
 * @property {(key: string, kind: "face" | "edge" | "vertex", ordinal: number) => Promise<object>} facts
 *   What the kernel measures of one element of a part (`placeXbfFacts` places them).
 * @property {(format: string) => Promise<Uint8Array>} exportBytes  The document as a STEP, an STL, a 3MF or a GLB,
 *   written by its backend (its `exports`).
 * @property {{ cached: string[], kept: string[], fetched: string[], from: Record<string, number>, structureMs: number,
 *   partsMs: number, bytes: number, structureFrom: string }} load
 *   `cached`: the parts read from its backend; `kept`: held by `previous`; `fetched`: every part not kept; `from`: how
 *   many of them its backend gave, by its name (`disk`: a local viewer's); `structureFrom`: the backend that gave the
 *   structure.
 * @property {() => void} release  Let go of its parts (the last holder disposes their geometry).
 */

/**
 * Read a kernel document from what its backend makes of it (`document.derived`, a store that `makes`): its structure,
 * then every part it holds that `previous` (an earlier version of the same document, or any document read alike) does
 * not, and, beside them, the look its regular modes are drawn in.
 *
 * @param {import("../../client/types.js").CadDocument} document  The document (an `.xbf`, a STEP), whatever its backend.
 * @param {{ previous?: XbfDocument | { structure: object, parts: Map<string, object> } | null,
 *   signal?: AbortSignal, look?: (() => Promise<object>) | null,
 *   onProgress?: (progress: { phase: string, done: number, total: number }) => void }} [options]
 *   `look`: the look, where it is not the page's (`xbfPageLook`), null for none; `onProgress`: `geometry` with the
 *   parts in and to come.
 * @returns {Promise<XbfDocument>}
 */
export async function loadXbfDocument(document, { previous = null, signal, look: lookOf = xbfPageLook, onProgress } = {}) {
  const own = document?.files?.[0];
  if (!own) throw new Error("a kernel document is read by its own file: this document lists none");
  if (!document.derived?.makes || !own.version) {
    throw new Error(`${document.name || own.name} is read from what its backend makes of it: its backend makes none of it`);
  }
  const started = performance.now();
  const looked = Promise.resolve().then(() => (lookOf ? lookOf() : null));
  // Read beside the document; a failure of it is reported once the structure is in.
  looked.catch(() => {});
  // The name it is read under: its file's stem, by the engine's rule (a STEP's unnamed roots are named by it).
  const stem = xbfStem(document.name || own.name);
  // The format its structure is named by: its type's id (a STEP is read as its own bytes), by its kind, else its
  // own file's name.
  const format = documentTypeId(document.kind) || documentTypeIdOfName(own.name);
  return madeDocument(document, { own, stem, format, previous, signal, looked, started, onProgress });
}

/** The error of a document whose backend has none of the version the page holds: it is opened again. */
const moved = (stem, what) => Object.assign(new Error(`${stem || "The document"} changed while it was read: its backend has no ${what} of the version this page holds.`),
  { code: DOCUMENT_MOVED });

/**
 * A document read from its backend, which makes what it lacks of it (`loadXbfDocument`, `document.derived.makes`):
 * its structure, then each part `previous` does not hold, asked of the backend (which answers a piece it is still
 * making when it is made). A piece the backend has none of is the version moved (`DOCUMENT_MOVED`); one that does not
 * read is the document unreadable.
 */
async function madeDocument(document, { own, stem, format, previous, signal, looked, started, onProgress }) {
  const derived = document.derived;
  const aborted = () => signal.reason ?? new DOMException("aborted", "AbortError");
  const [structureBytes] = await derived.read("", "structure", [derivedId.structure(format, own.version, stem)], { signal });
  if (signal?.aborted) throw aborted();
  if (!(structureBytes instanceof ArrayBuffer)) throw moved(stem, "structure");
  let parsed;
  try {
    parsed = structureOf(structureBytes);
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
    throw error;
  }
  let look;
  try {
    look = await looked;
  } catch (error) {
    for (const part of parts.values()) part.release();
    throw error;
  }
  return heldDocument({
    source: { doc: String(document.id || ""), kind: String(document.kind || ""), file: own.name, fileVersion: String(own.version || "") },
    structure, parts, look, indexOf, tables: { derived, tessellation, stem },
    // Its files written as others by the backend that made it, of the version read: the page writes none.
    exported: typeof document.exports?.bytes === "function" ? format => document.exports.bytes(format) : null,
    load: { cached, kept: keptKeys, fetched: [...cached], from: { [derived.name]: cached.length },
      structureMs: Math.round(structureMs), partsMs: Math.round(performance.now() - partsStarted), bytes: partBytes,
      structureFrom: derived.name },
  });
}

/**
 * The document the page holds once it is read (`XbfDocument`), made apart from its read so that it keeps nothing the
 * read alone needed (the read's progress, the `previous` it kept parts of): a page that holds one version holds no
 * earlier one through it. Let go, it holds neither its parts nor the facts it was asked. An element's facts are read
 * from its backend (`tables`), the whole table of its part at the part's first pick (`derivedId.elements`).
 */
function heldDocument({ source, structure, parts, look, load, indexOf, tables, exported = null }) {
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
      return once(facts, derivedId.fact(key, kind, ordinal), async () => {
        const table = await once(tablesOf, String(key), () => tableOf(String(key)));
        const found = table?.[ELEMENTS[kind]]?.[String(Number(ordinal))];
        if (!found) throw Object.assign(new Error(`no ${kind} ${ordinal} in part ${key}`), { status: 404 });
        return found;
      });
    },
    async exportBytes(format) {
      if (!exported) throw new Error(`${source.file} has no exports: its backend writes none`);
      return exported(format);
    },
    release() {
      if (released) return;
      released = true;
      for (const part of parts.values()) part.release();
      parts.clear();
      facts.clear();
      tablesOf.clear();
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
  // A fact given as null (a point the kernel has none of) stays null: only three numbers are a point to place.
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
