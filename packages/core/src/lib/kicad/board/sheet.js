/**
 * The plot's stack of layers and the sheet its items are filed on, with the readers of a text's style and a few
 * shapes the plot draws. A port of the engine's `plot` (`_side`, `_kind`, `_number`, `_stack`, `_num`, `_xy`,
 * `_dedupe`, `_Sheet`, `_stroke_width`, `_filled`, `_hidden`, `_flag`, `_text_style`, `_slot`, `_custom`, `_scaled`,
 * `_legacy_text`), function for function. `_stroke_width`, `_filled` and `_hidden` are the index's
 * (`index/shapes.js`, `index/read.js`), the same code in the engine twice.
 *
 * Pure: no DOM, no Node.
 */
import { DIGIT, asciiDigits, pyRound, sortedBy, truthy } from "../builtins.js";
import { cosSin } from "../geometry.js";
import { find, isSym, isText, number, pair, value } from "../sexpr.js";
import { greater, lesser, str } from "./atoms.js";
import { COPPER, hidden } from "./index/read.js";
import { filled, strokeWidth } from "./index/shapes.js";

export { filled, hidden, strokeWidth };

export const DIGITS = 4;
// KiCad's default text stroke, as a share of the text's height, for text that names none.
const TEXT_STROKE = 0.15;
// A copper layer's items, bottom to top, as KiCad stacks its sub-layers.
export const TIERS = ["pour", "main", "via", "pad", "label"];

// --- the stack ---------------------------------------------------------------------------------

export function sideOf(layer) {
  return layer.startsWith("F.") ? "front" : layer.startsWith("B.") ? "back" : "both";
}

const KINDS = {
  SilkS: "silk", Fab: "fab", CrtYd: "courtyard", Mask: "mask", Paste: "paste", Adhes: "adhesive", "Edge.Cuts": "outline", Margin: "margin",
};

export function kindOf(layer) {
  if (COPPER.test(layer)) return "copper";
  const suffix = layer.includes(".") ? layer.slice(layer.indexOf(".") + 1) : layer;
  const key = layer === "Edge.Cuts" || layer === "Margin" ? layer : suffix;
  return Object.hasOwn(KINDS, key) ? KINDS[key] : "user";
}

const NOT_DIGIT = new RegExp(`[^${DIGIT}]`, "gu");

/** `int(re.sub(r"\D", "", layer) or 0)`: a layer's digits as a number. */
export function numberOf(layer) {
  const digits = layer.replace(NOT_DIGIT, "");
  return digits ? Number(asciiDigits(digits)) : 0;
}

/** Every drawable board layer, bottom to top as KiCad draws them with the front copper active. */
export function stack(declared, copper) {
  const inner = sortedBy(copper.filter((name) => name.startsWith("In")), numberOf, { reverse: true });
  const users = sortedBy(declared.filter((name) => name.startsWith("User.")), numberOf, { reverse: true });
  const out = ["B.Fab", "B.CrtYd", "B.Adhes", "B.Paste", "B.SilkS", "B.Mask"];
  out.push(...(copper.includes("B.Cu") ? ["B.Cu"] : []), ...inner);
  out.push(...users, "Margin", "Edge.Cuts", "Eco2.User", "Eco1.User", "Cmts.User", "Dwgs.User");
  out.push("F.Fab", "F.CrtYd", "F.Adhes", "F.Paste", "F.SilkS", "F.Mask", ...(copper.includes("F.Cu") ? ["F.Cu"] : []));
  return out.filter((layer) => declared.includes(layer) || COPPER.test(layer));
}

// --- items -------------------------------------------------------------------------------------

/** A number as the payload writes it: four decimals, never -0. */
export function num(value) {
  const rounded = pyRound(value, DIGITS);
  return rounded === 0 ? 0 : rounded;
}

export function xy(point) {
  return [num(point[0]), num(point[1])];
}

export function dedupe(points) {
  const out = [];
  for (const point of points) {
    if (!out.length || Math.abs(point[0] - out.at(-1)[0]) > 1e-9 || Math.abs(point[1] - out.at(-1)[1]) > 1e-9) out.push(point);
  }
  return out;
}

/**
 * The payload being built: items filed by layer and tier, the copper for the ratsnest, every point. Each drawing
 * method takes its options as the engine's keywords: `width`, `tier`, `closed`, `framed`, and the flags, which the
 * item carries in the order given.
 */
export class Sheet {
  constructor() {
    this.layers = new Map();
    this.copper = [];
    this.points = [];
  }

  add(layer, item, points = [], tier = "main") {
    let tiers = this.layers.get(layer);
    if (!tiers) this.layers.set(layer, (tiers = new Map()));
    let items = tiers.get(tier);
    if (!items) tiers.set(tier, (items = []));
    items.push(item);
    for (const point of points) this.points.push(point);
  }

  items(layer) {
    const tiers = this.layers.get(layer) ?? new Map();
    return TIERS.flatMap((tier) => tiers.get(tier) ?? []);
  }

  polygon(layer, points, { width = 0, tier = "main", ...flags } = {}) {
    const pts = dedupe(points);
    if (pts.length < 3) return;
    const item = { t: "poly", pts };
    if (width > 0) item.w = width;
    Object.assign(item, flags);
    this.add(layer, item, pts, tier);
  }

  path(layer, points, width, { closed = false, tier = "main", framed = true, ...flags } = {}) {
    const pts = dedupe(points);
    if (pts.length < 2) return;
    const item = { t: "path", pts, w: greater(0, width) };
    if (closed) item.closed = true;
    Object.assign(item, flags);
    this.add(layer, item, framed ? pts : [], tier);
  }

  circle(layer, at, radius, { width = 0, tier = "main", ...flags } = {}) {
    if (radius <= 0) return;
    const item = { t: "circle", at, r: radius, w: greater(0, width) };
    Object.assign(item, flags);
    this.add(layer, item, [[at[0] - radius, at[1] - radius], [at[0] + radius, at[1] + radius]], tier);
  }

  text(layer, text, strokes, width, { framed = true, ...flags } = {}) {
    const kept = strokes.map(dedupe).filter((stroke) => stroke.length >= 2);
    if (!kept.length) return;
    const item = { t: "text", text, w: width, strokes: kept };
    Object.assign(item, flags);
    this.add(layer, item, framed ? kept.flat() : []);
  }

  label(layer, item, tier = "label") {
    this.add(layer, item, [], tier);
  }
}

/** A KiCad flag: `(name)`, `(name yes)` or a bare `name` atom. */
export function flag(node, name) {
  const found = find(node, name);
  if (found !== null) return found.length < 2 || ["yes", "true"].includes(str(found, 1));
  return node.slice(1).some((atom) => isSym(atom, name));
}

/** A text's `(effects ...)`: `[[height, width], stroke, justify, italic]`. */
export function textStyle(node) {
  const effects = find(node, "effects");
  const font = effects !== null ? find(effects, "font") : null;
  const size = font !== null ? pair(find(font, "size"), [1, 1]) : [1, 1];
  const thickness = font !== null ? number(value(font, "thickness"), 0) : 0;
  const justifyNode = effects !== null ? find(effects, "justify") : null;
  const justify = (justifyNode ?? []).slice(1).map((_atom, index) => str(justifyNode, index + 1));
  const italic = font !== null && flag(font, "italic");
  const bold = font !== null && flag(font, "bold");
  const height = Math.abs(size[0]);
  // KiCad's pen for text that names none: a fifth of its size when bold, else its default share.
  const pen = truthy(thickness) ? thickness : bold ? lesser(height, Math.abs(size[1])) / 5 : height * TEXT_STROKE;
  return [[height, Math.abs(size[1])], pen, justify, italic];
}

/** A slotted hole's outline, centred, before its turn: a stadium `width` by `height`. */
export function slot(width, height) {
  const radius = lesser(width, height) / 2;
  const hw = width / 2 - radius;
  const hh = height / 2 - radius;
  const out = [];
  for (const [cx, cy, start] of [[hw, -hh, -Math.PI / 2], [hw, hh, 0], [-hw, hh, Math.PI / 2], [-hw, -hh, Math.PI]]) {
    for (let step = 0; step < 7; step += 1) {
      const [cos, sin] = cosSin(start + (Math.PI / 2) * step / 6);
      out.push([cx + radius * cos, cy + radius * sin]);
    }
  }
  return out;
}

export function custom(pad) {
  return pad.length > 3 && isText(pad, 3) && str(pad, 3) === "custom";
}

export function scaled(polygon, centre, factor) {
  return polygon.map(([x, y]) => [centre[0] + (x - centre[0]) * factor, centre[1] + (y - centre[1]) * factor]);
}

/** KiCad 5's `%R` and `%V`, which KiCad reads as `${REFERENCE}` and `${VALUE}` in any text. */
export function legacyText(text) {
  return text.replaceAll("%V", "${VALUE}").replaceAll("%R", "${REFERENCE}");
}
