/**
 * A KiCad board or schematic read in the page: its plot payload (`docs/plot-payload.md`), made by the page's KiCad
 * reader (`plotWorkerClient.js`, a Worker held to a deadline) from the document's files. Where the files come from is
 * the document's (`CadDocument`, whatever its backend: an engine's project listing, a share's, the files in hand): its
 * `files` are the board or the sheet it was opened at, then the rest of its project the reader reads -- a board's
 * `.kicad_pro`; a schematic's project file and every sheet of its hierarchy -- each read by `read(name)`. The reader
 * finds the root sheet and the project file from those files alone (`plotFiles.js`), so nothing else is asked of a
 * backend, and no host is asked for a plot.
 *
 * A file read again at a version it was read at is the backend's to answer from what it holds (an engine's one
 * bounded memory of files, keyed by their versions): a new version of a document re-reads only the files whose own
 * version moved. A plot is drawn from every file its document lists (a board's from its project's settings too, a
 * sheet's page from all its hierarchy's sheets: its instances' references, its nets), so it is another document's
 * plot only where no file moved between them (`sameKicadFiles`).
 */
import { PLOT_SCHEMA_VERSION } from "../plot2d/plot.js";
import { PlotError } from "./board.js";
import { sharedKicadPlotter } from "./plotWorkerClient.js";

/** The kinds the page plots from their project's files: a board, a schematic. */
export const KICAD_KINDS = Object.freeze(["kicad_pcb", "kicad_sch"]);

/**
 * Whether two documents list the same files, each at the same version: what the reader plotted of one is what it
 * would plot of the other.
 * @param {import("../../client/types.js").CadDocument | null | undefined} a
 * @param {import("../../client/types.js").CadDocument | null | undefined} b
 */
export function sameKicadFiles(a, b) {
  if (!a || !b || a.kind !== b.kind || a.files.length !== b.files.length || a.files[0]?.name !== b.files[0]?.name) return false;
  const versions = new Map(a.files.map(file => [file.name, file.version]));
  return b.files.every(file => Boolean(file.version) && versions.get(file.name) === file.version);
}

/**
 * The plot payload of `document`: a board's, or a schematic's -- with `sheet` (a sheet's path, `/` the root) that
 * sheet's page alone, with `index: false` without the hierarchy's index. Refused as the reader refuses it (its
 * `PlotError`, `KICAD_PLOT_STOPPED` past its deadline), and a payload of another schema than this page draws as
 * unreadable.
 * @param {import("../../client/types.js").CadDocument} document  The board or schematic, whatever its backend.
 * @param {{ plotter?: { plot(request: object, options?: { signal?: AbortSignal }): Promise<any> } | null,
 *   signal?: AbortSignal, sheet?: string | null, index?: boolean }} [options]
 *   `plotter`: the reader, by default the page's one (`sharedKicadPlotter`); a test's stand-in.
 */
export async function plotKicadDocument(document, { plotter = null, signal, sheet = null, index = true } = {}) {
  const own = document.files[0]?.name || document.name;
  if (!KICAD_KINDS.includes(document.kind)) throw new PlotError(`${document.name || own} is no KiCad board or schematic`);
  // The bytes are the document's, lent: the reader's Worker is sent a copy of them (its message's clone, nothing
  // transferred), and a reader run in place only decodes them.
  const files = await Promise.all(document.files.map(async file => [file.name, await document.read(file.name, { signal })]));
  signal?.throwIfAborted();
  const payload = await (plotter || sharedKicadPlotter()).plot({ kind: document.kind, path: own, files,
    sheet: typeof sheet === "string" && sheet ? sheet : null, index: index !== false }, { signal });
  if (payload?.schemaVersion !== PLOT_SCHEMA_VERSION) {
    throw new PlotError(`${document.name || own} cannot be drawn in this page: the KiCad reader answered a payload of schema `
      + `${JSON.stringify(payload?.schemaVersion ?? null)}, and this page draws ${PLOT_SCHEMA_VERSION}`);
  }
  return payload;
}
