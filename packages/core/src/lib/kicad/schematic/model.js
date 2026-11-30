/**
 * What a KiCad schematic holds, as the engine's `cad.engine.formats.kicad.schematic` records it: its constants,
 * the point key the nets are joined on, the records (plain objects here, the engine's dataclasses' fields in
 * camelCase) and the index as the plot payload's `schematic` (`SchematicIndex.as_json`). Beside them, how the
 * port reads an atom as Python's `str()` and `"yes"` do, and names a part, a pin and a sheet as the engine's
 * references do.
 *
 * Pure: no DOM, no Node.
 */
import { SPACE, floatRepr, pyRound, roundHalfEven } from "../builtins.js";
import { naturalSorted } from "../naming.js";
import { Sym, find, isFloat } from "../sexpr.js";
import { canonicalSheetPath } from "../../schematicRefs.js";

/** KiCad's schematic unit, 100 nm: two points closer than this are one. */
export const UNIT = 1e-4;
/** The default line widths KiCad draws a stroke of width 0 with, mm: a wire's and a symbol's, a bus's. */
export const WIRE_WIDTH = 0.1524;
export const BUS_WIDTH = 0.3048;
export const JUNCTION_DIAMETER = 0.9144;
export const NO_CONNECT_SIZE = 1.2192;
/** The fields a part number is found under, in the order they are looked for. */
export const MPN_FIELDS = ["MPN", "Manufacturer_Part_Number", "Manufacturer Part Number", "Mfr. Part #", "MFR_PN", "PartNumber",
  "Part Number"];
/** KiCad's driver priorities (`CONNECTION_SUBGRAPH::PRIORITY`). */
export const PRIORITY = Object.freeze({ none: 0, pin: 1, sheet_pin: 2, hierarchical: 3, local: 4, local_power: 5, power: 6, global: 7 });
export const STRONG = PRIORITY.hierarchical;
export const GLOBAL = PRIORITY.power;

/** A point's key on KiCad's 100 nm grid (`_key`): two whole numbers, as one string. */
export function key(point) {
  return `${roundHalfEven(point[0] / UNIT)},${roundHalfEven(point[1] / UNIT)}`;
}

/** `_key`'s two whole numbers. */
export function keyPair(point) {
  return [roundHalfEven(point[0] / UNIT), roundHalfEven(point[1] / UNIT)];
}

/** A point to four decimals, never -0 (`_round`). */
export function round4(point) {
  return [pyRound(point[0], 4) + 0, pyRound(point[1], 4) + 0];
}

// --- atoms as Python reads them -----------------------------------------------------------------

// Python's repr of a string, near enough for the one place it can show: an atom where a list stands.
function stringRepr(text) {
  const quote = text.includes("'") && !text.includes('"') ? '"' : "'";
  const escaped = text.replace(/[\\\n\r\t]|[\x00-\x1f\x7f]/g, (c) => ({ "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t" })[c]
    ?? `\\x${c.charCodeAt(0).toString(16).padStart(2, "0")}`);
  return quote + (quote === "'" ? escaped.replaceAll("'", "\\'") : escaped) + quote;
}

function repr(node, index) {
  const atom = node[index];
  if (Array.isArray(atom)) return `[${atom.map((_, i) => repr(atom, i)).join(", ")}]`;
  if (atom instanceof Sym) return `Sym(${stringRepr(atom.name)})`;
  if (typeof atom === "string") return stringRepr(atom);
  return isFloat(node, index) ? floatRepr(atom) : String(atom);
}

/**
 * Python's `str(node[index])`: an atom's text (`sexpr.text`: a float as Python writes it, `1.0`), and for a list
 * where an atom should stand, its repr. Throws where Python's indexing does (past the end).
 */
export function str(node, index) {
  if (index >= node.length) throw new RangeError(`list index out of range: ${index} of ${node.length}`);
  const atom = node[index];
  if (Array.isArray(atom)) return `[${atom.map((_, i) => repr(atom, i)).join(", ")}]`;
  if (atom instanceof Sym) return atom.name;
  if (typeof atom === "string") return atom;
  return isFloat(node, index) ? floatRepr(atom) : String(atom);
}

/**
 * Python's `str()` of a value `json.loads` made (a whole number taken for an int: `JSON.parse` cannot tell `1.0`
 * from `1`): a string itself, anything else its repr.
 */
export function jsonStr(value) {
  if (typeof value === "string") return value;
  return jsonRepr(value);
}

function jsonRepr(value) {
  if (typeof value === "string") return stringRepr(value);
  if (value === null) return "None";
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : floatRepr(value);
  if (Array.isArray(value)) return `[${value.map(jsonRepr).join(", ")}]`;
  return `{${Object.entries(value).map(([name, item]) => `${stringRepr(name)}: ${jsonRepr(item)}`).join(", ")}}`;
}

/** Python's `str(sexpr.value(node, name, fallback))` where the value is there: `str` of the child's first atom. */
export function valueStr(node, name, fallback = null) {
  const child = find(node, name);
  if (child === null || child.length < 2) return fallback;
  return str(child, 1);
}

/** `str(value) == "yes"` of an atom (a list is never `yes`). */
export function isYes(atom) {
  return atom === "yes" || (atom instanceof Sym && atom.name === "yes");
}

/** `node[index]`, throwing where Python's indexing would (past the end of the list). */
export function nth(node, index) {
  if (index >= node.length) throw new RangeError(`list index out of range: ${index} of ${node.length}`);
  return node[index];
}

/** A dict's key set on a payload object as JSON would carry it (a key `__proto__` an own key, not the prototype). */
export function setKey(object, name, value) {
  Object.defineProperty(object, name, { value, enumerable: true, writable: true, configurable: true });
  return object;
}

/** A Map (a Python dict) as a payload object, in its order. */
export function plainObject(map) {
  const out = {};
  for (const [name, value] of map) setKey(out, name, value);
  return out;
}

// --- references ----------------------------------------------------------------------------------

const PART_RE = /^[A-Za-z_][A-Za-z0-9_+-]*$/;
const PAD_RE = /^[A-Za-z_][A-Za-z0-9_+-]*\.[A-Za-z0-9_+-]+$/;
const NEEDS_QUOTES = new RegExp(`[${SPACE}"@#,]`);

/**
 * The engine's `refs.selector_or_none("part" | "pad", ref=..., pad=...)`: `#R1`, `#R1.2`, or null for what the
 * language cannot name. (`boardRefs.formatBoardRefSelector` is no twin: it checks neither the designator nor the
 * pad number.)
 */
export function selectorOrNone(kind, { ref, pad = null }) {
  if (typeof ref !== "string" || !PART_RE.test(ref)) return null;
  if (kind === "part") return `#${ref}`;
  if (typeof pad !== "string" || !PAD_RE.test(`${ref}.${pad}`)) return null;
  return `#${ref}.${pad}`;
}

/**
 * The engine's `schematic_refs.format_sheet_selector`: `#sheet:/Power/`, JSON-quoted where the path holds Python's
 * whitespace, a quote, `@`, `#` or a comma. (`schematicRefs.formatSheetSelector` is its twin but for whitespace,
 * which it reads as JavaScript's `\s`: `\x1c`-`\x1f` and `\x85` are Python's too, U+FEFF is not.)
 */
export function sheetSelector(path) {
  const canonical = canonicalSheetPath(path);
  return `#sheet:${NEEDS_QUOTES.test(canonical) ? JSON.stringify(canonical) : canonical}`;
}

// --- the index as data ---------------------------------------------------------------------------

/** A symbol's manufacturer's part number (`Symbol.mpn`): the first of the usual fields that holds one. */
export function mpnOf(symbol) {
  for (const name of MPN_FIELDS) {
    const found = symbol.fields.get(name);
    if (found) return found;
  }
  return null;
}

/** Every pin of every placed symbol, in order (`SchematicIndex.pins`). */
export function indexPins(index) {
  return index.symbols.flatMap((symbol) => symbol.pins);
}

/** The index as plain data, the plot payload's `schematic` (`SchematicIndex.as_json`). */
export function indexJson(index, digits = 4) {
  const num = (value) => pyRound(value, digits) + 0;
  const xy = (point) => [num(point[0]), num(point[1])];
  const parts = new Map();
  for (const symbol of index.symbols) {
    if (symbol.power) continue;
    let part = parts.get(symbol.ref);
    if (part === undefined) {
      part = {
        ref: symbol.ref, value: symbol.value, footprint: symbol.footprint, lib_id: symbol.libId, mpn: mpnOf(symbol),
        fields: plainObject(symbol.fields), dnp: symbol.dnp, in_bom: symbol.inBom, on_board: symbol.onBoard, units: [],
      };
      parts.set(symbol.ref, part);
    }
    part.units.push({ unit: symbol.unit, sheet: symbol.sheet, at: xy(symbol.at), angle: num(symbol.angle), mirror: symbol.mirror,
      id: symbol.uuid });
  }
  return {
    root: index.rootName,
    sheets: index.sheets.map((sheet) => ({
      path: sheet.path, name: sheet.name, file: sheet.fileName, page: sheet.page, parent: sheet.parent, id: sheet.uuid,
      ...(sheet.at && sheet.size ? { at: xy(sheet.at), size: xy(sheet.size) } : {}),
      pins: sheet.pins.map((pin) => ({ name: pin.name, shape: pin.shape, at: xy(pin.at), net: pin.net, id: pin.uuid })),
    })),
    parts: naturalSorted(parts.values(), (part) => part.ref),
    pins: indexPins(index).filter((pin) => !pin.ref.startsWith("#")).map((pin) => ({
      part: pin.ref, number: pin.number, name: pin.name, type: pin.type, sheet: pin.sheet, at: xy(pin.at), net: pin.net,
      hidden: pin.hidden,
    })),
    wires: index.wires.map((wire) => ({ kind: wire.kind, sheet: wire.sheet, points: wire.points.map(xy), net: wire.net, id: wire.uuid })),
    junctions: index.junctions.map((item) => ({ sheet: item.sheet, at: xy(item.at), net: item.net, id: item.uuid })),
    labels: index.labels.map((label) => ({
      kind: label.kind, text: label.text, sheet: label.sheet, at: xy(label.at), angle: num(label.angle), shape: label.shape,
      net: label.net, id: label.uuid,
    })),
    no_connects: index.noConnects.map((item) => ({ sheet: item.sheet, at: xy(item.at), id: item.uuid })),
    bus_entries: index.busEntries.map((item) => ({ sheet: item.sheet, points: item.points.map(xy), id: item.uuid })),
    nets: index.nets.map((net) => ({ name: net.name, pins: net.pins.map((pin) => `${pin.ref}.${pin.number}`), sheets: [...net.sheets] })),
  };
}
