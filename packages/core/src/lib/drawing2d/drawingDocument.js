// A DXF read in the page: its drawing -- what the 2D view draws (`drawing.js`; libcad's `cad_drawing`, schema 4), read
// from what its backend makes of it (a local viewer's, `CadDerivedStore`'s `makes`), as a kernel document's structure
// and parts are (`../xbf/xbfDocument.js`): asked again while the backend is still making it, the file never read. A
// DXF whose backend makes none of it is not read here. Nothing here parses a URL or a DXF.

import { derivedId, xbfStem } from "../xbf/xbfDocument.js";
import { DOCUMENT_UNREADABLE } from "../xbf/unreadable.js";
import { DRAWING_SCHEMA_VERSION } from "./drawing.js";

/** A drawing the page could not use (an answer of its backend's that is no drawing it reads): refused as unreadable. */
function unreadable(stem, what, cause) {
  return Object.assign(new Error(`${stem || "This drawing"} cannot be read in this page: the viewer's CAD reader answered `
    + `what the page cannot use: ${what}.`), { code: DOCUMENT_UNREADABLE, ...(cause ? { cause } : {}) });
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
 * @property {string} version  The document's version it was read at.
 * @property {{ drawingMs: number, drawingBytes: number, cached: boolean }} load  `cached`: the drawing was made by its
 *   backend (always).
 */

/** The error of a drawing whose backend has none of the version the page holds: it is opened again. */
const moved = name => Object.assign(new Error(`${name || "The drawing"} changed while it was read: its backend has no `
  + "drawing of the version this page holds."), { code: "cad-document-moved" });

/**
 * Read a DXF: its drawing, of the backend that makes it (`derived.read`, kind `drawing`).
 *
 * @param {import("../../client/types.js").CadDocument} document  The DXF, whatever its backend.
 * @param {{ signal?: AbortSignal }} [options]
 * @returns {Promise<DrawingDocument>}
 */
export async function loadDrawingDocument(document, { signal } = {}) {
  const own = document?.files?.[0];
  if (!own) throw new Error("a drawing is read by its own file: this document lists none");
  if (!document.derived?.makes || !own.version) {
    throw new Error(`${document.name || own.name} is read from what its backend makes of it: its backend makes none of it`);
  }
  return madeDrawing(document, own, { signal });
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
    load: { drawingMs: Math.round(performance.now() - started), drawingBytes: answer.byteLength, cached: true },
  };
}
