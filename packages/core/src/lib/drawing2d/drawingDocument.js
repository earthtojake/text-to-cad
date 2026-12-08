// A DXF read in the page: its drawing -- what the 2D view draws (`drawing.js`; libcad's `cad_drawing`, schema 4). A
// document whose backend makes what a page draws of it (a local viewer's, `CadDerivedStore`'s `makes`) is read from
// its backend alone, as a kernel document's structure and parts are (`../xbf/xbfDocument.js`): its drawing, asked
// again while the backend is still making it, the file not read and the core not opened. Any other (a share's, a file
// in hand) is drawn by the view core in this page (`../xbf/libcad.js`: `cad_open_dxf`, then `cad_drawing`) of its own
// file's bytes (`read`). Nothing here parses a URL or a DXF.
//
// The drawing is made as the core opens the file, so the core's document is let go as soon as its drawing is in hand.

import { derivedId, xbfDigest, xbfStem } from "../xbf/xbfDocument.js";
import { VIEW_CORE_UNREADABLE } from "../xbf/libcad.js";
import { DRAWING_SCHEMA_VERSION } from "./drawing.js";

/** A drawing the page could not use (an answer of the core's that is no drawing it reads): refused as unreadable. */
function unreadable(stem, what, cause) {
  return Object.assign(new Error(`${stem || "This drawing"} cannot be read in this page: the viewer's CAD reader answered `
    + `what the page cannot use: ${what}.`), { code: VIEW_CORE_UNREADABLE, ...(cause ? { cause } : {}) });
}

/**
 * A drawing's bytes read and checked as the drawing this page reads (its `schemaVersion`, its `primitives`): the
 * payload; an answer that does not read throws.
 */
function drawingOf(bytes) {
  const value = JSON.parse(new TextDecoder().decode(bytes));
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("it is no object");
  if (value.schemaVersion !== DRAWING_SCHEMA_VERSION) {
    throw new Error(`it is of schema ${JSON.stringify(value.schemaVersion ?? null)}, this page reads ${DRAWING_SCHEMA_VERSION}`);
  }
  if (!Array.isArray(value.primitives)) throw new Error("it has no primitives");
  return value;
}

/**
 * @typedef {object} DrawingDocument
 * @property {{ doc: string, kind: string }} source  The document it was read as: its id and kind.
 * @property {object} payload  The drawing (`cad_drawing`, schema 4), which `prepareDrawing` batches.
 * @property {string} version  The document's version it was read at (else its bytes' digest).
 * @property {string} digest  The SHA-256 of the `.dxf` it was read from ("" where its backend drew it).
 * @property {{ sourceMs: number, drawingMs: number, sourceBytes: number, drawingBytes: number, cached: boolean }} load
 *   `cached`: the drawing was made elsewhere (its backend), and the core read nothing.
 */

/** The error of a drawing whose backend has none of the version the page holds: it is opened again. */
const moved = name => Object.assign(new Error(`${name || "The drawing"} changed while it was read: its backend has no `
  + "drawing of the version this page holds."), { code: "cad-document-moved" });

/**
 * Read a DXF: of a backend that makes it, its drawing (`derived.read`, kind `drawing`); else its own file's bytes
 * (`document.read`), then its drawing, the core's. A page whose policy refuses the core is told so before the bytes
 * are fetched.
 *
 * @param {import("../../client/types.js").CadDocument} document  The DXF, whatever its backend.
 * @param {{ core: import("../xbf/libcad.js").ViewCore, signal?: AbortSignal,
 *   onProgress?: (progress: { phase: string, done: number, total: number }) => void,
 *   onRead?: (read: { version: string, bytes: number }) => void }} options  `core`: the page's view core, which reads it.
 * @returns {Promise<DrawingDocument>}
 */
export async function loadDrawingDocument(document, { core, signal, onProgress, onRead } = {}) {
  const own = document?.files?.[0];
  if (document?.derived?.makes && own?.version) return madeDrawing(document, own, { signal });
  if (!core) throw new Error("a drawing is read in the page by the view core: none was given");
  if (!own || typeof document.read !== "function") throw new Error("a drawing is read from its own file: this document lists none");
  const started = performance.now();
  const refused = await core.blocked?.();
  if (refused) throw refused;
  const bytes = await document.read(own.name, { signal, onProgress: (done, total) => onProgress?.({ phase: "read", done, total }) });
  onRead?.({ version: String(document.version || ""), bytes: bytes.byteLength });
  const sourceMs = performance.now() - started;
  const digest = await xbfDigest(bytes);
  const stem = xbfStem(document.name || own.name);
  const opened = await core.open(bytes, { digest, stem, format: "dxf", signal });
  let answer;
  try {
    answer = await opened.drawingBytes();
  } finally {
    // The drawing was made as the core opened the file: nothing more is asked of it.
    opened.release();
  }
  let payload;
  try {
    payload = drawingOf(answer);
  } catch (error) {
    throw unreadable(document.name || stem, `its drawing is not one (${error.message})`, error);
  }
  if (signal?.aborted) throw signal.reason ?? new DOMException("The operation was aborted.", "AbortError");
  return {
    source: { doc: String(document.id || ""), kind: String(document.kind || "") },
    payload,
    version: String(document.version || digest),
    digest,
    load: { sourceMs: Math.round(sourceMs), drawingMs: Math.round(performance.now() - started - sourceMs),
      sourceBytes: bytes.byteLength, drawingBytes: answer.byteLength, cached: false },
  };
}

/** A DXF its backend draws (`loadDrawingDocument`, `document.derived.makes`): its drawing, read from the backend alone. */
async function madeDrawing(document, own, { signal }) {
  const started = performance.now();
  const stem = xbfStem(document.name || own.name);
  const [answer] = await document.derived.read("", "drawing", [derivedId.drawing(own.version, stem)], { signal });
  if (signal?.aborted) throw signal.reason ?? new DOMException("The operation was aborted.", "AbortError");
  if (!(answer instanceof ArrayBuffer)) throw moved(document.name || own.name);
  let payload;
  try {
    payload = drawingOf(answer);
  } catch (error) {
    throw unreadable(document.name || stem, `its drawing is not one (${error.message})`, error);
  }
  return {
    source: { doc: String(document.id || ""), kind: String(document.kind || "") },
    payload,
    version: String(document.version || own.version),
    digest: "",
    load: { sourceMs: 0, drawingMs: Math.round(performance.now() - started), sourceBytes: 0, drawingBytes: answer.byteLength,
      cached: true },
  };
}
