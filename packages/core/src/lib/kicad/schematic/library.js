/**
 * Reading a schematic's parts: its embedded symbols (`lib_symbols`), a placed symbol's transform, a page's paper
 * and title block. The engine's `schematic._hidden`, `_yes`, `_uuid`, `_properties`, `_font_size`, `_lib_symbol`,
 * `_hidden_pin`, `symbol_transform`, `screen_transform`, `_placed`, `_paper` and `_title`, function for function.
 *
 * A library symbol's drawing is y up, about its anchor; a placed symbol's transform (its angle, counter-clockwise,
 * then its mirror) maps it onto the page (y down).
 *
 * Pure: no DOM, no Node.
 */
import { DIGIT, asciiDigits, pyMod, roundHalfEven } from "../builtins.js";
import { cosSinDegrees } from "../geometry.js";
import { find, findAll, head, isSym, number, pair, value } from "../sexpr.js";
import { isYes, nth, round4, str, valueStr } from "./model.js";

/** `(hide yes)`, or an older file's bare `hide`, on the node or its effects. */
export function hidden(node) {
  if (isYes(value(node, "hide", ""))) return true;
  if (node.slice(1).some((atom) => isSym(atom, "hide"))) return true;
  const effects = find(node, "effects");
  return effects !== null && effects !== node && hidden(effects);
}

/** `(name yes)` / `(name no)`, else `fallback`. */
export function yes(node, name, fallback) {
  const found = value(node, name);
  return found === null ? fallback : isYes(found);
}

/** A node's uuid, lower case, or null for none (`_uuid`: an empty one is none; a `0` is `"0"`). */
export function uuid(node) {
  const child = find(node, "uuid");
  if (child === null || child.length < 2 || child[1] === "") return null;
  return str(child, 1).toLowerCase();
}

/** A node's properties, name to value, in the file's order (a name given twice: its last value, first place). */
export function properties(node) {
  const out = new Map();
  for (const prop of findAll(node, "property")) {
    if (prop.length > 2) out.set(str(prop, 1), str(prop, 2));
  }
  return out;
}

/** A text's letter size `[height, width]`, from its effects' font. */
export function fontSize(node) {
  const effects = node !== null ? find(node, "effects") : null;
  const font = effects !== null ? find(effects, "font") : null;
  const size = font !== null ? pair(find(font, "size"), [1.27, 1.27]) : [1.27, 1.27];
  return [Math.abs(size[0]), Math.abs(size[1])];
}

const SUBSYMBOL = new RegExp(`_([${DIGIT}]+)_([${DIGIT}]+)(?=\\n?$)`, "u");

/** A pin's own `(hide yes)` or bare `hide`, not its name's or number's. */
export function hiddenPin(node) {
  return isYes(value(node, "hide", "")) || node.slice(1).some((atom) => isSym(atom, "hide"));
}

/**
 * A symbol as the schematic embeds it: its pins and its drawing (`graphics`, `[unit, style, node]`), by unit (0:
 * every unit) and body style (0: every style), with what it `extends` of `library` (the embedded nodes by name).
 */
export function libSymbol(node, library) {
  const name = str(node, 1);
  const parent = valueStr(node, "extends");
  const base = parent !== null && library.has(parent) ? libSymbol(library.get(parent), library) : null;
  const powerNode = find(node, "power");
  let power;
  if (powerNode !== null) power = powerNode.length > 1 && str(powerNode, 1) === "local" ? "local" : "global";
  else power = base ? base.power : null;
  const names = find(node, "pin_names");
  const numbers = find(node, "pin_numbers");
  const pins = base ? [...base.pins] : [];
  const graphics = base ? [...base.graphics] : [];
  let units = 1;
  for (const sub of findAll(node, "symbol")) {
    const match = SUBSYMBOL.exec(str(sub, 1));
    const unit = match ? Number(asciiDigits(match[1])) : 0;
    const style = match ? Number(asciiDigits(match[2])) : 0;
    units = Math.max(units, unit);
    for (const item of sub.slice(1)) {
      const kind = head(item);
      if (kind === "pin") {
        const at = find(item, "at") ?? [null, 0, 0, 0];
        const nameNode = find(item, "name");
        const numberNode = find(item, "number");
        pins.push({
          number: numberNode !== null && numberNode.length > 1 ? str(numberNode, 1) : "",
          name: nameNode !== null && nameNode.length > 1 ? str(nameNode, 1) : "",
          type: item.length > 1 ? str(item, 1) : "passive",
          shape: item.length > 2 && isSym(item[2]) ? item[2].name : "line",
          at: [number(nth(at, 1)), number(nth(at, 2))],
          angle: at.length > 3 ? number(at[3]) : 0,
          length: number(value(item, "length"), 2.54),
          hidden: hiddenPin(item), unit, style,
          nameSize: fontSize(nameNode), numberSize: fontSize(numberNode),
        });
      } else if (["polyline", "rectangle", "circle", "arc", "bezier", "text", "text_box"].includes(kind)) {
        graphics.push([unit, style, item]);
      }
    }
  }
  return {
    name, power, pins, graphics,
    pinNamesOffset: names !== null ? number(value(names, "offset"), 0.508) : 0.508,
    pinNamesHidden: names !== null && hidden(names),
    pinNumbersHidden: numbers !== null && hidden(numbers),
    properties: new Map([...(base ? base.properties : []), ...properties(node)]),
    units: Math.max(units, base ? base.units : 1),
  };
}

/**
 * The map from a library symbol's frame (mm, y up, about its anchor) to a placed symbol's offset on the sheet (mm,
 * y down): KiCad's `TRANSFORM`, its angle (counter-clockwise on the page) applied, then its mirror (`x`: about the
 * horizontal axis, `y`: about the vertical one).
 */
export function symbolTransform(angle, mirror) {
  const turns = roundHalfEven(angle / 90);
  const quarter = pyMod(turns, 4);
  const [cos, sin] = Math.abs(angle / 90 - turns) < 1e-9 ? [[1, 0], [0, 1], [-1, 0], [0, -1]][quarter] : cosSinDegrees(angle);
  return (point) => {
    let x = point[0];
    let y = -point[1];
    [x, y] = [x * cos + y * sin, -x * sin + y * cos];
    if (mirror === "x") y = -y;
    else if (mirror === "y") x = -x;
    return [x, y];
  };
}

/** `symbolTransform` for an offset already in the sheet's frame (y down): what KiCad applies to a placed symbol's fields. */
export function screenTransform(angle, mirror) {
  const lib = symbolTransform(angle, mirror);
  return (point) => lib([point[0], -point[1]]);
}

/** A library point placed on the sheet by a symbol at `at`, to four decimals. */
export function placed(at, transform, point) {
  const [dx, dy] = transform(point);
  return round4([at[0] + dx, at[1] + dy]);
}

const SIZES = new Map([
  ["A5", [210, 148]], ["A4", [297, 210]], ["A3", [420, 297]], ["A2", [594, 420]], ["A1", [841, 594]], ["A0", [1189, 841]],
  ["A", [279.4, 215.9]], ["B", [431.8, 279.4]], ["C", [558.8, 431.8]], ["D", [863.6, 558.8]], ["E", [1117.6, 863.6]],
  ["USLetter", [279.4, 215.9]], ["USLegal", [355.6, 215.9]], ["USLedger", [431.8, 279.4]],
]);

/** The page's size, mm: `(paper "A4")`, `(paper "User" W H)`, `portrait` turned. */
export function paper(node) {
  const found = find(node, "paper");
  if (found === null || found.length < 2) return SIZES.get("A4");
  const name = str(found, 1);
  let size = name === "User" && found.length > 3 ? [number(found[2]), number(found[3])] : SIZES.get(name) ?? SIZES.get("A4");
  if (found.slice(2).some((atom) => isSym(atom, "portrait"))) size = [size[1], size[0]];
  return [size[0], size[1]];
}

/** A sheet's title block as data: `title`, `date`, `rev`, `company`, `comment1`... (a Map, in the file's order). */
export function title(node) {
  const block = find(node, "title_block");
  const out = new Map();
  if (block === null) return out;
  for (const item of block.slice(1)) {
    const name = head(item);
    if (name === "comment" && item.length > 2) out.set(`comment${str(item, 1)}`, str(item, 2));
    else if (name && item.length > 1) out.set(name, str(item, 1));
  }
  return out;
}
