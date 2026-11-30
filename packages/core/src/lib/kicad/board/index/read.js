/**
 * The readers of a board file's items the index and the plot share: an item's layer, uuid, lock, net and
 * layers, the board's copper and net table, a footprint's frame and fields. A port of the engine's
 * `board_index` (`layer_of`, `item_id`, `sheet_name`, `locked`, `_hidden`, `net_table`, `net_of`, `item_layers`,
 * `canonical_copper`, `copper_layers`, `expand_copper`, `FootprintFrame`, `footprint_property`, `_copper_side`,
 * `_via_type`), function for function.
 *
 * Pure: no DOM, no Node.
 */
import { DIGIT, strip } from "../../builtins.js";
import { rotate } from "../../geometry.js";
import { unescapeNetName } from "../../naming.js";
import { Sym, find, findAll, head, isInt, isSym, isText, mapList, number, pair, value } from "../../sexpr.js";
import { asString, eqText, isNum, str, unique } from "../atoms.js";

/** KiCad's copper layer names (`F.Cu`, `B.Cu`, `In1.Cu`...): Python's `re.match(r"^(F|B|In\d+)\.Cu$")`, whose `$`
 * also matches before a last newline. */
export const COPPER = new RegExp(`^(?:F|B|In[${DIGIT}]+)\\.Cu\\n?$`, "u");

/** An item's `(layer NAME)`, or null. */
export function layerOf(node) {
  const child = find(node, "layer");
  if (child === null || child.length < 2) return null;
  return str(child, 1);
}

const ID = /^[0-9a-f]+(?:-[0-9a-f]+)*$/;
const NIL = /^[0-]+$/;

/**
 * The uuid KiCad saved `node` with -- its `(uuid "...")`, an older board's `(tstamp ...)` -- lower case; null for
 * none, or KiCad's nil uuid.
 */
export function itemId(node) {
  for (const key of ["uuid", "tstamp"]) {
    const found = find(node, key);
    if (found === null || found.length < 2) continue;
    const atom = found[1];
    if (isNum(atom) && !isInt(found, 1)) return null; // a tstamp the reader took for a number it cannot give back
    // An all-digit tstamp reads as an integer: KiCad wrote it as eight hex digits.
    const textOf = isNum(atom) ? (atom >= 0 ? String(atom).padStart(8, "0") : "") : strip(str(found, 1)).toLowerCase();
    return ID.test(textOf) && !NIL.test(textOf) ? textOf : null;
  }
  return null;
}

const SHEET_SUFFIX = /\.(?:kicad_sch|sch)$/i;

/** The schematic sheet a footprint was placed from, by its name (`/power/ldo/` is `power/ldo`); null for none. */
export function sheetName(node) {
  let found = value(node, "sheetname");
  if (!isText([found], 0) || !strip(asString(found), "/ ")) found = footprintProperty(node, "Sheetname");
  if (!isText([found], 0)) return null;
  const name = asString(found).split("/").filter((part) => strip(part)).map((part) => strip(part).replace(SHEET_SUFFIX, "")).join("/");
  return name || null;
}

/** Whether KiCad saved `node` locked: `(locked yes)`, `(locked)`, or an older board's bare `locked` atom. */
export function locked(node) {
  const found = find(node, "locked");
  if (found !== null) return found.length < 2 || ["yes", "true"].includes(str(found, 1));
  return node.slice(1).some((atom) => isSym(atom, "locked"));
}

/** A text KiCad does not show (`(hide yes)`, an older board's `hide`). */
export function hidden(node) {
  const child = find(node, "hide");
  const said = child === null || child.length < 2 ? "" : str(child, 1);
  return said === "yes" || node.slice(1).some((atom) => isSym(atom, "hide"));
}

/** An older board's net table, `(net 3 "GND")`: its numbers' names (a Map). */
export function netTable(tree) {
  const table = new Map();
  for (const node of findAll(tree, "net")) {
    if (node.length >= 3 && isInt(node, 1) && isText(node, 2)) table.set(node[1], asString(node[2]));
  }
  return table;
}

/** The net an item is on, as KiCad shows its name: `(net "GND")`, or an older board's `(net 3)` in `table`; null for none. */
export function netOf(node, table) {
  const found = find(node, "net");
  let name = null;
  if (found !== null && found.length >= 2) {
    const last = found.at(-1);
    if (isText(found, found.length - 1)) name = asString(last);
    else if (isInt(found, 1)) name = table.has(found[1]) ? table.get(found[1]) : null;
  }
  if (name === null) {
    const named = value(node, "net_name");
    name = isText([named], 0) ? asString(named) : null;
  }
  name = name ? unescapeNetName(name) : null;
  return name || null;
}

/** An item's layers: its `(layers ...)` (a pad's, a via's, a zone's), else its one `(layer ..)`. */
export function itemLayers(node) {
  const layers = find(node, "layers");
  if (layers !== null) return layers.slice(1).map((_atom, index) => str(layers, index + 1));
  const layer = layerOf(node);
  return layer ? [layer] : [];
}

const COPPER_KINDS = ["signal", "power", "mixed", "jumper"];

/**
 * `tree` with KiCad 5's renamed copper layers under KiCad's own names (KiCad 5 numbered copper 0, front, to 31,
 * back); `tree` itself when nothing is renamed.
 */
export function canonicalCopper(tree) {
  const table = find(tree, "layers");
  const renames = new Map();
  for (const entry of (table ?? []).slice(1)) {
    if (!(Array.isArray(entry) && entry.length >= 3 && isNum(entry[0]))) continue;
    const numberOf = Math.trunc(entry[0]);
    const name = str(entry, 1);
    const kind = str(entry, 2);
    if (COPPER.test(name) || !COPPER_KINDS.includes(kind)) continue;
    const canonical = numberOf === 0 ? "F.Cu" : numberOf === 31 ? "B.Cu" : numberOf >= 1 && numberOf <= 30 ? `In${numberOf}.Cu` : null;
    if (canonical !== null) renames.set(name, canonical);
  }
  if (!renames.size) return tree;

  const renamed = (atom) => {
    if (isText([atom], 0) && renames.has(asString(atom))) {
      const name = renames.get(asString(atom));
      return atom instanceof Sym ? Sym.of(name) : name;
    }
    return atom;
  };

  const walk = (node) => {
    if (!Array.isArray(node)) return node;
    const name = head(node);
    if ((name === "layer" || name === "layers") && node !== table) {
      return mapList(node, (atom, index) => (index === 0 ? atom : Array.isArray(atom) ? walk(atom) : renamed(atom)));
    }
    if (node === table) {
      return mapList(node, (entry, index) => {
        if (index === 0) return entry;
        if (Array.isArray(entry) && entry.length >= 2) return mapList(entry, (atom, at) => (at === 1 ? renamed(atom) : atom));
        return entry;
      });
    }
    return mapList(node, (child) => walk(child));
  };

  return walk(tree);
}

/** The board's copper layers as its layer table declares them, front first. */
export function copperLayers(tree) {
  const table = find(tree, "layers");
  const names = (table ?? []).slice(1)
    .filter((entry) => Array.isArray(entry) && entry.length >= 2 && str(entry, 1).endsWith(".Cu"))
    .map((entry) => str(entry, 1));
  return names.length ? names : ["F.Cu", "B.Cu"];
}

/** The copper layers among `layers`, `*.Cu` and `F&B.Cu` spelled out over `copper`. */
export function expandCopper(layers, copper) {
  const out = [];
  for (const layer of layers) {
    if (layer === "*.Cu" || layer === "F&B.Cu") out.push(...(layer === "*.Cu" ? copper : ["F.Cu", "B.Cu"]));
    else if (COPPER.test(layer)) out.push(layer);
  }
  return unique(out);
}

/**
 * One footprint's frame: its children's points as they land on the board (KiCad's frame), placed by `(at x y
 * angle)` or KiCad 11's `(transform (translate ..) (rotate ..) (scale ..))`; its own zones are in its frame where it
 * is placed by a transform (`zonesPlaced`).
 */
export class FootprintFrame {
  constructor(node) {
    const transform = find(node, "transform");
    this.zonesPlaced = transform !== null;
    if (transform !== null) {
      [this.x, this.y] = pair(find(transform, "translate"), [0, 0]);
      this.angle = number(value(transform, "rotate"), 0);
      this.scale = pair(find(transform, "scale"), [1, 1]);
    } else {
      const at = find(node, "at");
      [this.x, this.y] = pair(at, [0, 0]);
      this.angle = at !== null && at.length > 3 ? number(at[3]) : 0;
      this.scale = [1, 1];
    }
  }

  place(point) {
    const [dx, dy] = rotate(point[0] * this.scale[0], point[1] * this.scale[1], this.angle);
    return [this.x + dx, this.y + dy];
  }
}

/** A footprint's field `name` (`Reference`, `Value`, `MPN`...), an older board's `fp_text reference` included; null. */
export function footprintProperty(node, name) {
  for (const item of findAll(node, "property")) {
    if (item.length >= 3 && eqText(item[1], name)) return str(item, 2);
  }
  for (const item of findAll(node, "fp_text")) { // an older board's reference and value
    if (item.length >= 3 && str(item, 1) === name.toLowerCase()) return str(item, 2);
  }
  return null;
}

/** Which side a pad's copper is on: `top`, `bottom`, `both` (through the board), or null for none. */
export function copperSide(layers) {
  const names = new Set(layers);
  if (names.has("*.Cu") || names.has("F&B.Cu")) return "both";
  const front = names.has("F.Cu");
  const back = names.has("B.Cu");
  if (front && back) return "both";
  if (front) return "top";
  if (back) return "bottom";
  return [...names].some((name) => COPPER.test(name)) ? "both" : null;
}

/** A via's type, as KiCad writes it: `blind`, `buried` (KiCad 10), `micro`, else through. */
export function viaType(node) {
  for (const atom of node.slice(1)) {
    if (atom instanceof Sym && ["blind", "buried", "micro"].includes(atom.name)) return atom.name;
  }
  return "through";
}
