/**
 * A KiCad board as the picture the viewer draws, made in the page from the file's text: the port of the
 * engine's `cad.engine.formats.kicad.plot` (`build_plot` and `payload_bytes`), whose payload (schema 4,
 * `docs/plot-payload.md`) it makes from the same text. `harness/board.parity.test.js` holds it to the
 * engine's own payloads (`harness/fixtures`, the equality rule in `harness/payloadEqual.js`).
 *
 * Pure: no fetch, no DOM, no Node; the caller has the files' text in hand.
 */
import { PLOT_SCHEMA_VERSION } from "../plot2d/plot.js";

export { PLOT_SCHEMA_VERSION };

/** A file that could not be read as a KiCad board (the engine's `PlotError`): its message names the file. */
export class PlotError extends Error {
  constructor(message) {
    super(message);
    this.name = "PlotError";
  }
}

/**
 * The plot payload of a board (`build_plot(path, data)`): the sheet and its layers, `board` (the index, in
 * sheet millimetres), `unrouted`, as the engine makes them from the same bytes.
 *
 * @param {{ name: string, board: string, project?: string | null }} files `name` the board's file name
 *   (`blinky.kicad_pcb`: the sheet's name and `${FILENAME}`), `board` its text, and `project` the text of the
 *   `.kicad_pro` beside it (net classes, text variables), null for none
 * @returns {object} the payload, plain JSON data: `JSON.stringify` of it is what the engine's route answers,
 *   but for the spelling of its numbers
 * @throws {PlotError} for text that is not a KiCad board
 */
export function plotBoard({ name, board, project = null }) {
  throw new PlotError("plotBoard is not ported yet");
}
