/**
 * A KiCad board as the picture the viewer draws, made in the page from the file's text: the port of the
 * engine's `cad.engine.formats.kicad.plot` (`build_plot`), whose payload (schema 4, `docs/plot-payload.md`) it
 * makes from the same text: the same structure and key order, the same strings, every number the same double.
 * `harness/board.parity.test.js` holds it to the engine's own payloads (`harness/fixtures`, the equality rule in
 * `harness/payloadEqual.js`). The pours are drawn as the file saved them: there is no refill here, and no `pours`
 * key (the engine's route adds one for its own refill; `build_plot` has none).
 *
 * The port's parts, bottom up, in `board/`: the index (`board/index/`, `board_index.py`), the names over copper
 * (`labels.js`), the ratsnest (`connectivity.js`), the dimensions (`dimensions.js`), the sheet and its stack
 * (`sheet.js`), the copper's rules (`copperRules.js`) and the builder (`builder.js`, its copper in `copper.js`).
 *
 * Pure: no fetch, no DOM, no Node; the caller has the files' text in hand.
 */
import { PLOT_SCHEMA_VERSION } from "../plot2d/plot.js";
import { box } from "./geometry.js";
import { SexprError, find, head, parse, value } from "./sexpr.js";
import { isTrack } from "../plot2d/trackNames.js";
import { isNum, str, valueStr } from "./board/atoms.js";
import { Builder } from "./board/builder.js";
import { ratsnest } from "./board/connectivity.js";
import { COPPER, canonicalCopper, copperLayers } from "./board/index/read.js";
import { readIndex } from "./board/index/readIndex.js";
import { DIGITS, kindOf, num, sideOf, stack, xy } from "./board/sheet.js";

export { PLOT_SCHEMA_VERSION };

/** The canvas behind a board in the payload: the viewer's neutral dark grey. */
export const BOARD_BACKGROUND = "#292929";
// A board with no outline is framed on everything it draws, with this much air around it.
const BARE_MARGIN = 1;
const HAIRLINE = 0;
// The layers of what goes through the board, and what is drawn under everything: [id, kind].
const THROUGH = [["drills", "drill"], ["vias", "via"], ["ratsnest", "ratsnest"], ["names", "names"]];
const UNDER = [["area", "area"]];

/** A file that could not be read as a KiCad board (the engine's `PlotError`): its message names the file. */
export class PlotError extends Error {
  constructor(message, options) {
    super(message, options);
    this.name = "PlotError";
  }
}

// Python's `Path(name).suffix` and `.stem`: the last dot's, unless the name starts with it or ends with it.
function suffixAt(name) {
  const at = name.lastIndexOf(".");
  return at > 0 && at < name.length - 1 ? at : -1;
}

const suffixOf = (name) => (suffixAt(name) < 0 ? "" : name.slice(suffixAt(name)));
const stemOf = (name) => (suffixAt(name) < 0 ? name : name.slice(0, suffixAt(name)));

function treeOf(name, text) {
  let tree;
  try {
    tree = parse(text);
  } catch (error) {
    if (error instanceof SexprError) throw new PlotError(`${name} is not a readable KiCad board (${error.message})`);
    throw error;
  }
  if (head(tree) !== "kicad_pcb") throw new PlotError(`${name} is not a KiCad board: a .kicad_pcb starts with (kicad_pcb ...)`);
  return canonicalCopper(tree);
}

/** What wrote the file, for words: `pcbnew 10.99`. */
function generatorOf(tree) {
  return [valueStr(tree, "generator"), valueStr(tree, "generator_version")].filter((part) => part !== null).join(" ");
}

/** The sheet's box in KiCad's frame: the outline's, else everything drawn with air around it. */
function frameOf(index, points) {
  const outline = index.outline.flat();
  if (outline.length) {
    const corners = box(outline);
    return [corners[0][0], corners[0][1], corners[2][0], corners[2][1]];
  }
  if (!points.length) return [0, 0, 10, 10];
  const corners = box(points);
  return [corners[0][0] - BARE_MARGIN, corners[0][1] - BARE_MARGIN, corners[2][0] + BARE_MARGIN, corners[2][1] + BARE_MARGIN];
}

const moved = (dx, dy) => ([x, y]) => xy([x - dx, y - dy]);

function shifted(item, dx, dy) {
  const out = {};
  const move = moved(dx, dy);
  for (const [key, entry] of Object.entries(item)) {
    if (key === "pts" || key === "knockout") out[key] = entry.map(move);
    else if (key === "holes" || key === "grown" || key === "strokes") out[key] = entry.map((ring) => ring.map(move));
    else if (key === "at") out[key] = move(entry);
    else if (key === "w" || key === "r") out[key] = num(entry);
    else out[key] = entry;
  }
  return out;
}

// The engine's payload_bytes refuses a payload that holds infinity or NaN (json.dumps' allow_nan=False), and its
// route with it: so does the port, a RangeError (the arithmetic of numbers near a double's limit makes them).
function assertFinite(payload) {
  const pending = [payload];
  while (pending.length) {
    const entry = pending.pop();
    if (typeof entry === "number") {
      if (!Number.isFinite(entry)) throw new RangeError(`Out of range float values are not JSON compliant: ${entry}`);
    } else if (Array.isArray(entry)) {
      for (const item of entry) pending.push(item);
    } else if (entry !== null && typeof entry === "object") {
      for (const key in entry) pending.push(entry[key]);
    }
  }
  return payload;
}

function build(name, tree, project) {
  const index = readIndex(tree, { project });
  const builder = new Builder(tree, name, project);
  const sheet = builder.build();
  const lines = ratsnest(sheet.copper);
  for (const [start, end] of lines) sheet.path("ratsnest", [start, end], HAIRLINE);
  const [left, top, right, bottom] = frameOf(index, sheet.points);
  builder.boardArea(index.outline);
  const declared = (find(tree, "layers") ?? []).slice(1).filter((entry) => Array.isArray(entry) && entry.length >= 2).map((entry) => str(entry, 1));
  const layerStack = [...UNDER, ...stack(declared, copperLayers(tree)).map((layer) => [layer, kindOf(layer)]), ...THROUGH];
  // The names layer stands whenever anything is named, so a view can hide a surface pad's names on its copper too,
  // and a track's (laid out by the renderer: a path with a net and a width).
  let named = false;
  for (const tiers of sheet.layers.values()) {
    for (const items of tiers.values()) {
      if (items.some((item) => item.t === "label" || isTrack(item))) named = true;
    }
  }
  const layers = [];
  for (const [layer, kind] of layerStack) {
    const items = sheet.items(layer);
    if (!items.length && !COPPER.test(layer) && !(layer === "names" && named)) continue;
    layers.push({ id: layer, kind, side: kind !== "area" && kind !== "names" ? sideOf(layer) : "both",
      items: items.map((item) => shifted(item, left, top)) });
  }
  const board = index.mapped((x, y) => [x - left, y - top]).asJson(DIGITS);
  // How thick the board is (its stack-up's `(general (thickness ..))`): what a 3D view stands it at.
  const thickness = value(find(tree, "general") ?? [], "thickness");
  if (isNum(thickness) && thickness > 0 && thickness < 100) board.thickness = num(thickness);
  return assertFinite({
    schemaVersion: PLOT_SCHEMA_VERSION,
    kind: "board",
    generator: generatorOf(tree),
    unrouted: lines.length,
    sheets: [{ name: stemOf(name), width: num(right - left), height: num(bottom - top), background: BOARD_BACKGROUND, layers }],
    board,
  });
}

/**
 * The plot payload of a board (`build_plot(path, data)`): the sheet and its layers, `board` (the index, in
 * sheet millimetres), `unrouted`, as the engine makes them from the same bytes.
 *
 * @param {{ name: string, board: string, project?: string | null }} files `name` the board's file name
 *   (`blinky.kicad_pcb`: the sheet's name and `${FILENAME}`), `board` its text, and `project` the text of the
 *   `.kicad_pro` beside it (net classes, text variables), null for none
 * @returns {object} the payload, plain JSON data: `JSON.stringify` of it is what the engine's route answers,
 *   but for the spelling of its numbers and the route's `pours`
 * @throws {PlotError} for a name that is no `.kicad_pcb` or text that is not a KiCad board, and for a board or
 *   project the engine cannot plot either: where the engine raises Python's own error (a number past a float's
 *   range, an arc too large to draw, a project's `net_settings` of the wrong shape, nesting past its recursion
 *   limit), the port's RangeError or TypeError is a PlotError here, the error its `cause`
 */
export function plotBoard({ name, board, project = null }) {
  if (suffixOf(name).toLowerCase() !== ".kicad_pcb") throw new PlotError(`${name} is not a KiCad board (.kicad_pcb)`);
  try {
    return build(name, treeOf(name, board), project);
  } catch (error) {
    if (error instanceof RangeError || error instanceof TypeError) {
      throw new PlotError(`${name} could not be plotted: ${error.message}`, { cause: error });
    }
    throw error;
  }
}
