/**
 * The drawing's reader (`DocumentReader`, `../workspace/document.ts`): a `.dxf` (`CadDocument`, whatever its
 * backend: an engine's file, a share's, a file in hand) read as a kernel document is -- its drawing read from the
 * backend that makes it (an engine's), else its bytes drawn by the view core (`@cad/core`'s
 * `lib/drawing2d/drawingDocument.js`: `cad_open_dxf`, then `cad_drawing`) -- and batched
 * into paths once (`prepareDrawing`). Nothing here parses DXF: what arrives is a flat list of five primitive shapes
 * and text in drawing coordinates, which is the whole of this renderer's input. Its value is `{ document, drawing }`:
 * what it was read as (its version, its digest, its payload and how it was read) and the prepared drawing.
 */
import { perfEnabled } from "@cad/core/lib/viewer/perfMarks.js";
import { prepareDrawing } from "@cad/core/lib/drawing2d/index.js";
import { loadDrawingDocument } from "@cad/core/lib/drawing2d/drawingDocument.js";
import { VIEW_CORE_UNREADABLE } from "@cad/core/lib/xbf/libcad.js";

/**
 * @param {import("@cad/core/lib/xbf/libcad.js").ViewCore} core
 * @returns {import("../workspace/document.js").DocumentReader<{ document: object, drawing: object }>}
 */
export function drawingReader(core) {
  return async (document, { signal, nearMemory }) => {
    const read = await loadDrawingDocument(document, { core, signal,
      onRead: ({ bytes }) => nearMemory(Boolean(core.nearBudget?.(bytes, "dxf"))) });
    let drawing;
    try {
      drawing = prepareDrawing(read.payload);
    } catch (error) {
      // One this page cannot batch is refused as unreadable, final for its bytes.
      throw Object.assign(new Error(`${document.name || "This drawing"} cannot be read in this page: ${error.message}`),
        { code: VIEW_CORE_UNREADABLE, cause: error });
    }
    // What the page did to show it, for a harness that asks (`__cadgenPerf`): the version, how it was read, and the
    // core that read it.
    if (perfEnabled()) globalThis.__cadDrawingLoad = { version: read.version, digest: read.digest, ...read.load, core };
    return { document: read, drawing };
  };
}
