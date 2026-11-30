// A DXF read in the page: its file's bytes, then its drawing -- what the 2D view draws (`drawing.js`) -- made of them
// by the view core in this page (`../xbf/viewCore.js`: `vc_open_dxf`, then `vc_drawing`, schema 4), as a kernel
// document's structure and parts are (`../xbf/xbfDocument.js`). Where the bytes come from is the caller's: `served` (a
// client's `engineDocument` answer, `CadEngineDocument`: an engine's file, a share's, a file in hand) reads them, and
// a document that can change says when it has (`next`, which the view waits on). Nothing here parses a URL or a DXF.
//
// The drawing is made as the core opens the file, so the core's document is let go as soon as its drawing is in hand;
// and the drawing is kept in the browser by the bytes it was made of (`../xbf/xbfCache.js`, under the core's build),
// so the same bytes opened again are drawn without the core.

import { cacheOf, xbfDigest } from "../xbf/xbfDocument.js";
import { VIEW_CORE_UNREADABLE } from "../xbf/viewCore.js";
import { DRAWING_SCHEMA_VERSION } from "./drawing.js";

/** A drawing the page could not use (an answer of the core's that is no drawing it reads): refused as unreadable. */
function unreadable(stem, what, cause) {
  return Object.assign(new Error(`${stem || "This drawing"} cannot be read in this page: the viewer's CAD reader answered `
    + `what the page cannot use: ${what}.`), { code: VIEW_CORE_UNREADABLE, ...(cause ? { cause } : {}) });
}

/**
 * A drawing's bytes read and checked as the drawing this page reads (its `schemaVersion`, its `primitives`): the
 * payload, or, unless `strict` (the core's own answer, which then throws), null for one that does not read (a cache's).
 */
function drawingOf(bytes, strict = false) {
  try {
    const value = JSON.parse(new TextDecoder().decode(bytes));
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("it is no object");
    if (value.schemaVersion !== DRAWING_SCHEMA_VERSION) {
      throw new Error(`it is of schema ${JSON.stringify(value.schemaVersion ?? null)}, this page reads ${DRAWING_SCHEMA_VERSION}`);
    }
    if (!Array.isArray(value.primitives)) throw new Error("it has no primitives");
    return value;
  } catch (error) {
    if (strict) throw error;
    return null;
  }
}

/**
 * A drawing a share an earlier release made holds (its view bundle's `drawing.json`: the server's, schema 3, which
 * is schema 4 with nothing said of what it left out, `skipped`) as the drawing this page reads; any other as it is.
 */
export const earlierDrawing = payload => (payload?.schemaVersion === 3 ? { ...payload, schemaVersion: DRAWING_SCHEMA_VERSION, skipped: {} } : payload);

/**
 * @typedef {object} DrawingDocument
 * @property {{ doc: string, kind: string }} source  The document it was read as: its id and kind, as its source named them.
 * @property {object} payload  The drawing (`vc_drawing`, schema 4), which `prepareDrawing` batches.
 * @property {string} version  The version its bytes are (its source's word, else their digest).
 * @property {string} digest  The SHA-256 of the `.dxf` it was read from.
 * @property {{ sourceMs: number, drawingMs: number, sourceBytes: number, drawingBytes: number, cached: boolean }} load
 *   `cached`: the drawing was the browser's, of the same bytes, and the core read nothing.
 */

/**
 * Read a DXF: its bytes (`served.read`), then its drawing, the browser's where it holds one of these bytes, else the
 * core's. A page whose policy refuses the core is told so before the bytes are fetched.
 *
 * @param {import("../../client/types.js").CadEngineDocument} served  Where the document is read (a client's
 *   `engineDocument` answer): its `read`, the core that reads it (`core`), and the name it is read under (`name`).
 * @param {{ cache?: object | null, signal?: AbortSignal, onRead?: (read: { version: string, bytes: number }) => void }} [options]
 * @returns {Promise<DrawingDocument>}
 */
export async function loadDrawingDocument(served, { cache, signal, onRead } = {}) {
  const core = served?.core;
  if (!core) throw new Error("a drawing is read in the page by the view core: this client gives none");
  if (typeof served.read !== "function") throw new Error("a drawing is read by its source's read: this client gives none");
  const started = performance.now();
  const refused = await core.blocked?.();
  if (refused) throw refused;
  const kept = await (cache === undefined ? cacheOf(core) : cache);
  const source = await served.read({ signal });
  const bytes = source.bytes instanceof Uint8Array ? source.bytes : new Uint8Array(source.bytes);
  onRead?.({ version: String(source.version || ""), bytes: bytes.byteLength });
  const sourceMs = performance.now() - started;
  const digest = await xbfDigest(bytes);
  const stem = served.name || "";
  // What the cache held is read as the core's answer is, and one that does not read is the core's to answer again.
  const held = await kept?.get("drawing", digest).catch(() => undefined);
  let payload = held ? drawingOf(held) : null;
  const cached = Boolean(payload);
  let drawingBytes = 0;
  if (!payload) {
    const opened = await core.open(bytes, { digest, stem, format: "dxf", signal });
    let answer;
    try {
      answer = await opened.drawingBytes();
    } finally {
      // The drawing was made as the core opened the file: nothing more is asked of it.
      opened.release();
    }
    try {
      payload = drawingOf(answer, true);
    } catch (error) {
      throw unreadable(stem, `its drawing is not one (${error.message})`, error);
    }
    drawingBytes = answer.byteLength;
    // Kept only once it is read and checked: a cache never holds what the page could not use.
    kept?.put("drawing", digest, answer);
  }
  if (signal?.aborted) throw signal.reason ?? new DOMException("The operation was aborted.", "AbortError");
  return {
    source: { doc: String(served.doc || ""), kind: String(served.kind || "") },
    payload,
    version: String(source.version || digest),
    digest,
    load: { sourceMs: Math.round(sourceMs), drawingMs: Math.round(performance.now() - started - sourceMs),
      sourceBytes: bytes.byteLength, drawingBytes, cached },
  };
}
