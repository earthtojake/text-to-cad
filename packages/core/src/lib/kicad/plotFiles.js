/**
 * A KiCad board's or schematic's plot payload from its project's files as bytes: what the reader's Worker runs
 * (`plotWorker.js`), and what runs in place where a page is handed a reader of its own (a test's).
 *
 * A request names the document by its path among `files` (`[path, bytes]` pairs, every path relative to one folder,
 * `/` between folders): a board's text and the `.kicad_pro` beside it; a schematic's every sheet the hierarchy names
 * and its project's `.kicad_pro`, the root found as the reader finds it (`schematic.js`'s `plotSchematic`). `sheet`
 * draws one sheet of a schematic alone, `index: false` leaves its index out.
 *
 * Pure: no fetch, no DOM.
 */
import { plotBoard, PlotError } from "./board.js";
import { plotSchematic } from "./schematic.js";

const KINDS = Object.freeze({ kicad_pcb: "board", kicad_sch: "schematic" });

/** A path's last segment. */
const baseName = (path) => String(path).split("/").pop() || String(path);
/** `path` with its last suffix `suffix` in its place (Python's `with_suffix`). */
function withSuffix(path, suffix) {
  const name = baseName(path);
  const at = name.lastIndexOf(".");
  const stem = at > 0 ? name.slice(0, at) : name;
  return `${String(path).slice(0, String(path).length - name.length)}${stem}${suffix}`;
}

const strict = () => new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

/**
 * A file's text, as the engine read it (`read_text(encoding="utf-8")`): UTF-8, nothing replaced, a byte-order mark
 * kept. A board or a sheet that is not UTF-8 is refused as the engine refused it; a project file that is not is no
 * project's settings (the engine's reader caught it), and is still there, so its name finds the root sheet.
 * @param {string} path
 * @param {Uint8Array} bytes
 * @param {string} kind the document's kind (`kicad_pcb`, `kicad_sch`)
 */
export function decodeKicadFile(path, bytes, kind) {
  try {
    return strict().decode(bytes);
  } catch {
    if (/\.kicad_pro$/i.test(path)) return "";
    throw new PlotError(`${baseName(path)} is not a readable KiCad ${kind === "kicad_sch" ? "schematic" : "board"}: it is not UTF-8 text`);
  }
}

/**
 * The plot payload of the document a request names (`plotBoard`'s, `plotSchematic`'s), its files decoded by
 * `decode(path, bytes, kind)`.
 * @param {{ kind: string, path: string, files: [string, Uint8Array][], sheet?: string | null, index?: boolean }} request
 * @param {(path: string, bytes: Uint8Array, kind: string) => string} [decode]
 */
export function plotKicadFiles({ kind, path, files, sheet = null, index = true }, decode = decodeKicadFile) {
  if (!KINDS[kind]) throw new PlotError(`${baseName(path)} is no KiCad board or schematic`);
  const held = new Map(files);
  if (kind === "kicad_pcb") {
    const board = held.get(path);
    if (!board) throw new PlotError(`${baseName(path)} could not be read: it is not among the project's files`);
    const projectPath = withSuffix(path, ".kicad_pro");
    const project = held.has(projectPath) ? decode(projectPath, held.get(projectPath), kind) : null;
    return plotBoard({ name: baseName(path), board: decode(path, board, kind), project });
  }
  const texts = {};
  for (const [file, bytes] of held) {
    if (/\.kicad_(sch|pro)$/i.test(file)) texts[file] = decode(file, bytes, kind);
  }
  return plotSchematic({ root: path, files: texts, sheets: sheet ? [sheet] : null, index: index !== false });
}
