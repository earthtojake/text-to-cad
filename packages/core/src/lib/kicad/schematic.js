/**
 * A KiCad schematic as the pages the viewer draws, made in the page from the sheets' text: the port of the
 * engine's `cad.engine.formats.kicad.schematic_plot` (`build_schematic_plot` and `schematic_payload_bytes`), whose
 * payload (schema 4, `docs/plot-payload.md`'s schematic) it makes from the same files.
 * `harness/schematic.parity.test.js` holds it to the engine's own payloads.
 *
 * Pure: no fetch, no DOM, no Node; the caller has the files' text in hand.
 */
import { PLOT_SCHEMA_VERSION } from "../plot2d/plot.js";

export { PLOT_SCHEMA_VERSION };

/**
 * The plot payload of the schematic hierarchy `root` belongs to: every sheet instance a page, in page order,
 * the hierarchy's index (`schematic`) and what could not be read (`warnings`), as the engine's route makes them.
 *
 * `files` is the project's folder as text, by path relative to it with `/` between folders: every sheet file
 * the hierarchy names (a sheet's `Sheetfile` is read relative to the sheet that names it; one missing is a
 * warning, as the engine's), and the `.kicad_pro` (the project's root sheet is `<project>.kicad_sch`
 * beside it, the engine's `root_of`; its text variables and drawing sheet).
 *
 * @param {{ root: string, files: Record<string, string>, sheets?: string[] | null, index?: boolean,
 *   drawingSheet?: boolean }} options `root` the path, in `files`, of the sheet opened; `sheets` the sheet
 *   paths to draw (`/Power/`), null for all; `index` false leaves the index out; `drawingSheet` puts each page
 *   on KiCad's default drawing sheet (the route always does)
 * @returns {object} the payload, plain JSON data
 * @throws {Error} for a file that is not a KiCad schematic, or a sheet the hierarchy does not have
 */
export function plotSchematic({ root, files, sheets = null, index = true, drawingSheet = true }) {
  throw new Error("plotSchematic is not ported yet");
}
