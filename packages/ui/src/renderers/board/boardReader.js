/**
 * The board's reader (`DocumentReader`, `../workspace/document.ts`): a `.kicad_pcb` (`CadDocument`, whatever its
 * backend: an engine's project listing, a share's files, the files in hand) plotted in the page by its KiCad reader
 * (`@cad/core`'s `lib/kicad/kicadDocument.js`: the board and the `.kicad_pro` beside it, in a Worker held to a
 * deadline), laid out once (`layoutPlot`). Nothing here parses KiCad's files. Its value is the board on screen: its
 * `layout`, its index as the payload carries it (`board`: its parts, pads, nets, tracks... in sheet millimetres), its
 * one sheet, and that index made ready to point at (`index`, with the sheet's graphics by their ids), or null for a
 * payload without one. A board is plotted from its file and its project's settings both, so a version that moved
 * either plots it again; one that moved neither (a read asked for again) is the board held.
 */
import { createBoardIndex } from "@cad/core/lib/board2d/boardIndex.js";
import { plotKicadDocument, sameKicadFiles } from "@cad/core/lib/kicad/kicadDocument.js";
import { layoutPlot } from "@cad/core/lib/plot2d/index.js";

/**
 * @param {{ plot(request: object, options?: { signal?: AbortSignal }): Promise<any> } | null} plotter  The page's KiCad
 *   reader, by default its one (a test's stand-in).
 * @returns {import("../workspace/document.js").DocumentReader<{ layout: object, board: object | null, sheet: object | null, index: object | null }>}
 */
export function boardReader(plotter = null) {
  return async (document, { signal, previous, previousDocuments }) => {
    const held = previousDocuments.findIndex(before => sameKicadFiles(before, document));
    if (held >= 0 && previous[held]) return { ...previous[held] };
    const payload = await plotKicadDocument(document, { plotter, signal });
    const layout = layoutPlot(payload);
    const board = payload.board ?? null;
    const sheet = layout.sheets[0] ?? null;
    return { layout, board, sheet, index: board && sheet ? createBoardIndex(board, sheet) : null };
  };
}
