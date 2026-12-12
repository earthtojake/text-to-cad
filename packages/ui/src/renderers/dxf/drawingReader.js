/**
 * The drawing's reader (`DocumentReader`, `../workspace/document.ts`): a `.dxf` (`CadDocument`) read as a kernel
 * document is -- its drawing read from the backend that makes it (`@cad/core`'s `lib/drawing2d/drawingDocument.js`:
 * libcad's `cad_drawing`, made by the viewer) -- and batched into paths once (`prepareDrawing`). Nothing here parses
 * DXF: what arrives is a flat list of five primitive shapes and text in drawing coordinates, which is the whole of
 * this renderer's input. Its value is `{ document, drawing }`: what it was read as (its version, its payload and how
 * it was read) and the prepared drawing.
 */
import { perfEnabled } from "@cad/core/lib/viewer/perfMarks.js";
import { prepareDrawing } from "@cad/core/lib/drawing2d/index.js";
import { loadDrawingDocument } from "@cad/core/lib/drawing2d/drawingDocument.js";
import { DOCUMENT_UNREADABLE } from "@cad/core/lib/unreadable.js";

/** @returns {import("../workspace/document.js").DocumentReader<{ document: object, drawing: object }>} */
export function drawingReader() {
  return async (document, { signal }) => {
    const read = await loadDrawingDocument(document, { signal });
    let drawing;
    try {
      drawing = prepareDrawing(read.payload);
    } catch (error) {
      // One this page cannot batch is refused as unreadable, final for its bytes.
      throw Object.assign(new Error(`${document.name || "This drawing"} cannot be read in this page: ${error.message}`),
        { code: DOCUMENT_UNREADABLE, cause: error });
    }
    // What the page did to show it, for a harness that asks (`__cadgenPerf`): the version, and how it was read.
    if (perfEnabled()) globalThis.__cadDrawingLoad = { version: read.version, ...read.load };
    return { document: read, drawing };
  };
}
