/**
 * A KiCad schematic as the pages the viewer draws, made in the page from the sheets' text: the port of the
 * engine's `cad.engine.formats.kicad.schematic_plot` (`build_schematic_plot` and `schematic_payload_bytes`, as the
 * viewer's route asks for them: every page on KiCad's drawing sheet), whose payload (schema 4,
 * `docs/plot-payload.md`'s schematic) it makes from the same files. `harness/schematic.parity.test.js` holds it to
 * the engine's own payloads.
 *
 * The reader, the nets and the index are under `schematic/`, a file per part of the engine's module, its function
 * boundaries and names kept (camelCase), so the two read side by side.
 *
 * Pure: no fetch, no DOM, no Node; the caller has the files' text in hand.
 */
import { PLOT_SCHEMA_VERSION } from "../plot2d/plot.js";
import { floatRepr, sortedBy, strip, truthy } from "./builtins.js";
import { Sym, find, head, number, pair, value } from "./sexpr.js";
import { titleVariables } from "./textVariables.js";
import { drawingSheetItems } from "./schematic/drawingSheet.js";
import { readSchematicIndex } from "./schematic/index.js";
import { effectsOf, pt, pts, r, shapeItems, textItem } from "./schematic/items.js";
import { labelItems, sheetItems } from "./schematic/labels.js";
import { BUS_WIDTH, JUNCTION_DIAMETER, NO_CONNECT_SIZE, WIRE_WIDTH, indexJson, nth, plainObject, str } from "./schematic/model.js";
import { nameOf, normalize, withSuffix } from "./schematic/reader.js";
import { symbolItems } from "./schematic/symbols.js";

export { PLOT_SCHEMA_VERSION };

/** The layers, bottom to top: `[id, kind]`. */
export const LAYERS = [
  ["page", "sheet"], ["drawing_sheet", "drawing_sheet"], ["notes", "notes"], ["sheets", "sheet_box"], ["symbols", "symbol"],
  ["pins", "pin"], ["wires", "wire"], ["buses", "bus"], ["junctions", "junction"], ["no_connects", "no_connect"],
  ["pin_numbers", "pin_number"], ["pin_names", "pin_name"], ["fields", "field"], ["labels", "label"],
];
/** KiCad's schematic background, its default theme's. */
export const SCHEMATIC_BACKGROUND = "#F5F4EF";

const SHAPES = ["polyline", "rectangle", "circle", "arc", "bezier"];
const identity = (point) => point;

// A node's uuid, lower case, or null (`_id`: unlike the reader's, a falsy one, `0`, is none).
function idOf(node) {
  const found = value(node, "uuid");
  if (!truthy(found)) return null;
  return str(find(node, "uuid"), 1).toLowerCase();
}

const withId = (node) => {
  const id = idOf(node);
  return id ? { id } : {};
};

/** One page's layers, bottom to top, each present only where it draws something but `page`. */
export function pageLayers(index, sheet, sheetValues) {
  const layers = new Map(LAYERS.map(([id]) => [id, []]));
  const [width, height] = sheet.paper;
  layers.get("page").push({ t: "path", pts: pts([[0, 0], [width, 0], [width, height], [0, height], [0, 0]]), w: 0, closed: true, page: true });
  layers.set("drawing_sheet", drawingSheetItems(width, height, sheetValues));
  const done = () => LAYERS.filter(([id]) => layers.get(id).length || id === "page")
    .map(([id, kind]) => ({ id, kind, side: "both", items: layers.get(id) }));
  const tree = index.trees.get(sheet.file);
  if (tree === undefined) return done();
  const library = index.libSymbols.get(sheet.file) ?? new Map();
  const symbols = index.symbols.filter((symbol) => symbol.sheet === sheet.path)[Symbol.iterator]();
  // A sheet block is its own child sheet, by uuid: the index lists the children by page, and KiCad saves the blocks
  // in another order (by uuid), so a block's pins are never another sheet's.
  const children = index.sheets.filter((child) => child.parent === sheet.path);
  const byUuid = new Map(children.filter((child) => child.uuid).map((child) => [child.uuid, child]));
  const unnamed = children.filter((child) => !child.uuid)[Symbol.iterator]();
  for (const node of tree.slice(1)) {
    const kind = head(node);
    if (kind === "symbol") {
      const { value: symbol, done: none } = symbols.next();
      if (none) continue;
      const found = find(node, "lib_name");
      const libName = (found !== null && found.length > 1 && truthy(found[1]) ? str(found, 1) : "") || symbol.libId;
      const lib = library.get(libName) ?? library.get(symbol.libId) ?? null;
      symbolItems(symbol, lib, node, new Map(symbol.pins.map((pin) => [pin.number, pin.net])), layers);
    } else if (kind === "sheet") {
      const uuid = idOf(node);
      const child = uuid ? byUuid.get(uuid) : unnamed.next().value;
      if (child !== undefined) sheetItems(child, node, layers);
    } else if (SHAPES.includes(kind)) {
      layers.get("notes").push(...shapeItems(node, identity, WIRE_WIDTH, withId(node)));
    } else if (kind === "text") {
      const atNode = find(node, "at") ?? [null, 0, 0, 0];
      const item = textItem(str(node, 1), [number(nth(atNode, 1)), number(nth(atNode, 2))], atNode.length > 3 ? number(atNode[3]) : 0,
        effectsOf(node), { flags: withId(node) });
      if (item) layers.get("notes").push(item);
    } else if (kind === "text_box") {
      const at = pair(find(node, "at"), [0, 0]);
      const size = pair(find(node, "size"), [0, 0]);
      const box = [Sym.of("rectangle"), [Sym.of("start"), at[0], at[1]], [Sym.of("end"), at[0] + size[0], at[1] + size[1]],
        ...node.slice(1).filter((child) => head(child) === "stroke" || head(child) === "fill")];
      layers.get("notes").push(...shapeItems(box, identity, WIRE_WIDTH));
      const item = textItem(str(node, 1), [at[0] + size[0] / 2, at[1] + size[1] / 2], 0, effectsOf(node), { justify: [] });
      if (item) layers.get("notes").push(item);
    }
  }
  for (const wire of index.wires) {
    if (wire.sheet !== sheet.path) continue;
    layers.get(wire.kind === "wire" ? "wires" : "buses").push({
      t: "path", pts: pts(wire.points), w: r(wire.kind === "wire" ? WIRE_WIDTH : BUS_WIDTH),
      ...(wire.net ? { net: wire.net } : {}), ...(wire.uuid ? { id: wire.uuid } : {}),
    });
  }
  for (const entry of index.busEntries) {
    if (entry.sheet === sheet.path) layers.get("buses").push({ t: "path", pts: pts(entry.points), w: r(WIRE_WIDTH), ...(entry.uuid ? { id: entry.uuid } : {}) });
  }
  for (const junction of index.junctions) {
    if (junction.sheet === sheet.path) {
      layers.get("junctions").push({
        t: "circle", at: pt(junction.at), r: r(JUNCTION_DIAMETER / 2), w: 0,
        ...(junction.net ? { net: junction.net } : {}), ...(junction.uuid ? { id: junction.uuid } : {}),
      });
    }
  }
  for (const item of index.noConnects) {
    if (item.sheet !== sheet.path) continue;
    const half = NO_CONNECT_SIZE / 2;
    const [x, y] = item.at;
    layers.get("no_connects").push({
      t: "path", pts: pts([[x - half, y - half], [x + half, y + half], [x - half, y + half], [x + half, y - half]]), w: r(WIRE_WIDTH),
      pairs: true, ...(item.uuid ? { id: item.uuid } : {}),
    });
  }
  for (const label of index.labels) {
    if (label.sheet === sheet.path && label.kind !== "power" && label.kind !== "local_power") labelItems(label, layers, label.net);
  }
  return done();
}

/**
 * What a page's drawing sheet substitutes: its file's title block, file name and paper name, the generator's
 * version, its path, its page number and the count of pages, and the project's own text variables.
 */
export function sheetValues(index, sheet, project) {
  const tree = index.trees.get(sheet.file);
  const values = titleVariables(tree !== undefined ? tree : [Sym.of("kicad_sch")], { fileName: sheet.fileName, project });
  values.set("SHEETPATH", sheet.path);
  values.set("#", String(sheet.page));
  values.set("##", String(index.sheets.length));
  return values;
}

// Python's str() of a JSON value, for the one place a project's value is shown: a drawing sheet's name.
function jsonStr(value) {
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : floatRepr(value); // 1.0 reads as 1
  return JSON.stringify(value);
}

/**
 * The drawing sheet the project names for its schematic (`.kicad_pro`'s `schematic.page_layout_descr_file`), `""`
 * for KiCad's default. `project` is the project's text, null for none.
 */
export function customDrawingSheet(project) {
  if (project === null) return "";
  let found;
  try {
    const settings = JSON.parse(project);
    if (settings === null || typeof settings !== "object" || Array.isArray(settings)) return ""; // .get on a non-dict
    let schematic = Object.hasOwn(settings, "schematic") ? settings.schematic : null;
    if (!truthy(schematic)) schematic = {};
    if (typeof schematic !== "object" || Array.isArray(schematic)) return "";
    found = Object.hasOwn(schematic, "page_layout_descr_file") ? schematic.page_layout_descr_file : null;
  } catch {
    return "";
  }
  return strip(truthy(found) ? jsonStr(found) : "");
}

/** A sheet path in its canonical form (`/Power/`), as the engine's `_canonical`. */
export function canonical(path) {
  return `/${String(path).split("/").filter((part) => part).map((part) => `${part}/`).join("")}`;
}

/**
 * The plot payload of the schematic hierarchy `root` belongs to: every sheet instance a page, in page order, each
 * on KiCad's default drawing sheet, the hierarchy's index (`schematic`) and what could not be read (`warnings`),
 * as the engine's route makes them.
 *
 * `files` is the project's folder as text, by path relative to it with `/` between folders: every sheet file the
 * hierarchy names (a sheet's `Sheetfile` is read relative to the sheet that names it; one missing is a warning, as
 * the engine's), and the `.kicad_pro` (the project's root sheet is `<project>.kicad_sch` beside it, the engine's
 * `root_of`; its text variables and drawing sheet).
 *
 * Every page is on KiCad's default drawing sheet, as the engine's route draws it (`drawing_sheet=True`).
 *
 * @param {{ root: string, files: Record<string, string>, sheets?: string[] | null, index?: boolean }} options
 *   `root`
 *   the path, in `files`, of the sheet opened; `sheets` the sheet paths to draw (`/Power/`), null for all;
 *   `index`
 *   false leaves the index out
 * @returns {object} the payload, plain JSON data
 * @throws {Error} for a file that is not a KiCad schematic, or a sheet the hierarchy does not have
 */
export function plotSchematic({ root, files, sheets = null, index = true }) {
  const folder = new Map(Object.entries(files).map(([path, text]) => [normalize(path), text]));
  const [read, found] = readSchematicIndex(root, folder);
  const warnings = [...found];
  const projectPath = withSuffix(read.root, ".kicad_pro");
  const project = folder.get(projectPath) ?? null;
  const custom = customDrawingSheet(project);
  if (custom) {
    warnings.push(`${nameOf(projectPath)} names the drawing sheet ${custom}, which is not drawn: the pages show KiCad's default drawing sheet`);
  }
  const pages = [];
  const wanted = sheets === null ? null : new Set(sheets.map(canonical));
  for (const sheet of read.sheets) {
    if (wanted !== null && !wanted.has(sheet.path)) continue;
    const [width, height] = sheet.paper;
    pages.push({
      name: sheet.name, path: sheet.path, number: sheet.page, file: sheet.fileName, title: plainObject(sheet.title),
      width: r(width), height: r(height), background: SCHEMATIC_BACKGROUND, page: [0, 0, r(width), r(height)],
      layers: pageLayers(read, sheet, sheetValues(read, sheet, project)),
    });
  }
  if (wanted !== null && pages.length !== wanted.size) {
    const known = read.sheets.map((sheet) => sheet.path).join(", ");
    const drawn = new Set(pages.map((page) => page.path));
    const missing = sortedBy([...wanted].filter((path) => !drawn.has(path))).join(", ");
    throw new Error(`${read.rootName} has no sheet ${missing}; its sheets are ${known}`);
  }
  return {
    schemaVersion: PLOT_SCHEMA_VERSION, kind: "schematic", generator: read.generator, sheets: pages, warnings,
    ...(index ? { schematic: indexJson(read) } : {}),
  };
}
