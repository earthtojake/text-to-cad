/**
 * The files of a KiCad project the page's reader reads to plot one of its documents, gathered from a set of files
 * held in the page by their paths (`read(path)`, its bytes or null where there is no such file; `list()`, the paths,
 * where the set can say them): what `cad.kicad._files` finds on a disk for the engine's own listing.
 *
 * - a board: its file, and the `.kicad_pro` beside it;
 * - a schematic: its project's root sheet, the `<project>.kicad_sch` beside the first `.kicad_pro` of its folder by
 *   name (`schematic/reader.js`'s `rootOf`; without `list`, the `.kicad_pro` of its own name), that project file, and
 *   every sheet of the hierarchy from the root, each `Sheetfile` followed from the sheet that names it, and from the
 *   sheet opened where the root's hierarchy does not hold it (a sheet outside it is a root of its own).
 *
 * A sheet that is no UTF-8 text or no S-expression names no others here; the reader says what is wrong with it. A
 * path that leaves the set's folder (`../common/power.kicad_sch` from a sheet at its top, an absolute one) is no file
 * of the set: `read` is never asked for it, and the reader draws that sheet as not there.
 * Pure: no fetch, no DOM.
 */
import { compareText } from "./builtins.js";
import { head, parse } from "./sexpr.js";
import { properties } from "./schematic/library.js";
import { joinPath, nameOf, normalize, parentOf, withSuffix } from "./schematic/reader.js";

const decoder = () => new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });

/** The sheet files `bytes` (a schematic's) names, each joined to the folder of `file`, which names them. */
function namedSheets(file, bytes) {
  let tree;
  try { tree = parse(decoder().decode(bytes)); } catch { return []; }
  if (head(tree) !== "kicad_sch") return [];
  return tree.slice(1).filter((item) => head(item) === "sheet").map((item) => {
    const props = properties(item);
    return props.get("Sheetfile") || props.get("Sheet file") || "";
  }).filter(Boolean).map((name) => joinPath(parentOf(file), name));
}

/**
 * The project files the reader reads to plot the board or schematic at `path` (`kind`), by their paths in the set.
 * @param {{ path: string, kind: string, read: (path: string) => Promise<Uint8Array | null>, list?: (() => Iterable<string>) | null }} options
 * @returns {Promise<Map<string, Uint8Array>>}
 */
export async function kicadProjectFiles({ path, kind, read, list = null }) {
  const files = new Map();
  const take = async (file) => {
    if (files.has(file)) return files.get(file);
    if (file === '..' || file.startsWith('../') || file.startsWith('/')) return null;
    const bytes = await read(file);
    if (bytes) files.set(file, bytes);
    return bytes || null;
  };
  const opened = normalize(path);
  if (!await take(opened)) throw new Error(`No file is at ${opened}.`);
  if (kind === "kicad_pcb") {
    await take(withSuffix(opened, ".kicad_pro"));
    return files;
  }
  const folder = parentOf(opened);
  const projects = list
    ? [...list()].map((file) => normalize(String(file))).filter((file) => parentOf(file) === folder && nameOf(file).endsWith(".kicad_pro")).sort(compareText)
    : [withSuffix(opened, ".kicad_pro")];
  let root = opened;
  for (const project of projects) {
    const sheet = withSuffix(project, ".kicad_sch");
    if (await take(project) && await take(sheet)) {
      root = sheet;
      break;
    }
  }
  const seen = new Set();
  const walk = async (file) => {
    if (seen.has(file)) return;
    seen.add(file);
    const bytes = await take(file);
    if (!bytes) return;
    for (const child of namedSheets(file, bytes)) await walk(child);
  };
  await walk(root);
  if (!seen.has(opened)) await walk(opened);
  return files;
}
