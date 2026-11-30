/**
 * A schematic's graphics and texts as plot items: ported from the engine's Python plotter's (until 0.12) `_r`, `_pt`,
 * `_pts`, `_effects`, `_stroke`, `_color`, `_fill`, `_with_color`, `_text` and `_shape`.
 *
 * An item is the board's primitive (`path`, `poly`, `circle`, `text`), its keys in the engine's order, its flags
 * (`ref`, `net`, `id`, ...) after them in the order the caller gives.
 *
 * Pure: no DOM, no Node.
 */
import { pyRound } from "../builtins.js";
import { arcPoints, bezierPoints, cosSin } from "../geometry.js";
import { find, findAll, head, isSym, number, pair, value } from "../sexpr.js";
import { textStrokes } from "../../plot2d/strokeFont.js";
import { WIRE_WIDTH, isYes, str, valueStr } from "./model.js";

const DIGITS = 4;

/** A coordinate as the payload holds it: four decimals, never -0. */
export const r = (value) => pyRound(value, DIGITS) + 0;
/** A point as the payload holds it. */
export const pt = (point) => [r(point[0]), r(point[1])];
/** Points as the payload holds them. */
export const pts = (points) => points.map(pt);

const has = (node, name) => node.slice(1).some((atom) => isSym(atom, name));

/** A text's effects: size `[height, width]`, stroke width `w`, `justify`, `italic`, `hidden`. */
export function effectsOf(node) {
  const effects = node !== null ? find(node, "effects") : null;
  const font = effects !== null ? find(effects, "font") : null;
  const size = font !== null ? pair(find(font, "size"), [1.27, 1.27]) : [1.27, 1.27];
  const bold = font !== null && (isYes(value(font, "bold", "")) || has(font, "bold"));
  const italic = font !== null && (isYes(value(font, "italic", "")) || has(font, "italic"));
  const thickness = font !== null ? number(value(font, "thickness"), 0) : 0;
  const height = Math.abs(size[0]);
  const plain = height / 6 < WIRE_WIDTH ? height / 6 : WIRE_WIDTH;
  const width = thickness || (bold ? height / 5 : plain);
  const justifyNode = effects !== null ? find(effects, "justify") : null;
  const justify = justifyNode !== null ? justifyNode.slice(1).map((_, index) => str(justifyNode, index + 1)) : [];
  let hidden = effects !== null && (isYes(value(effects, "hide", "")) || has(effects, "hide"));
  hidden = hidden || (node !== null && (isYes(value(node, "hide", "")) || has(node, "hide")));
  return { size: [height, Math.abs(size[1])], w: width, justify, italic, hidden };
}

/** A colour `(color r g b a)` as `[#RRGGBB, opacity]`, `[null, 1]` for none or a clear one. */
export function colorOf(node) {
  if (node === null || node.length < 5) return [null, 1];
  const [red, green, blue, alpha] = node.slice(1, 5).map((atom) => number(atom));
  if (alpha <= 0) return [null, 1];
  return [`#${hex(red)}${hex(green)}${hex(blue)}`, alpha];
}

// Python's f"{int(v):02X}": truncated, upper case, two digits at least (a sign counts as one).
function hex(value) {
  const whole = Math.trunc(value);
  const digits = Math.abs(whole).toString(16).toUpperCase();
  return whole < 0 ? `-${digits}` : digits.padStart(2, "0");
}

/** A stroke's width (its default for 0), its colour (`#rrggbb`, null for the theme's) and its opacity. */
export function strokeOf(node, fallback = WIRE_WIDTH) {
  const stroke = find(node, "stroke");
  const width = stroke !== null ? number(value(stroke, "width"), 0) : number(value(node, "width"), 0);
  const [color, opacity] = stroke !== null ? colorOf(find(stroke, "color")) : [null, 1];
  return [width > 0 ? width : fallback, color, opacity];
}

/** A shape's fill: `none`, `outline` (its stroke's colour), `background` or `color`, with its colour and opacity. */
export function fillOf(node) {
  const fill = find(node, "fill");
  if (fill === null) return ["none", null, 1];
  let kind = valueStr(fill, "type", "none");
  const [color, opacity] = colorOf(find(fill, "color"));
  if (kind === "color" && color === null) kind = "none";
  if (kind === "none" && color !== null) kind = "color"; // a sheet's fill: (fill (color ...)) with no type
  return [kind, color, opacity];
}

/** `item` with its own colour, and its opacity where it is not opaque. */
export function withColor(item, color, opacity) {
  if (color !== null) {
    item.color = color;
    if (opacity < 1) item.opacity = r(opacity);
  }
  return item;
}

/** A text as a `text` item at `at`, turned `angle`, or null where it draws nothing (empty, hidden, no strokes). */
export function textItem(text, at, angle, effects, { justify = null, flags = {} } = {}) {
  if (!text || effects.hidden) return null;
  const strokes = textStrokes(text, { size: effects.size, at, angle, justify: justify === null ? effects.justify : justify,
    italic: effects.italic, markup: true });
  if (!strokes.length) return null;
  // A letter's strokes to the micrometre: the text is most of a page's payload.
  return {
    t: "text", text, w: r(effects.w),
    strokes: strokes.map((stroke) => stroke.map(([x, y]) => [pyRound(x, 3) + 0, pyRound(y, 3) + 0])), ...flags,
  };
}

/**
 * A graphic (`polyline`, `rectangle`, `circle`, `arc`, `bezier`) as plot items, its points mapped by `place`: its
 * fill (a `poly`) where it has one, then its outline (a `path`).
 */
export function shapeItems(node, place, defaultWidth, flags = {}) {
  const kind = head(node);
  const [width, color, opacity] = strokeOf(node, defaultWidth);
  const [fill, fillColor, fillOpacity] = fillOf(node);
  let closed = false;
  let points;
  if (kind === "polyline") {
    points = findAll(find(node, "pts") ?? [], "xy").map((xy) => pair(xy));
    closed = points.length > 2 && points[0][0] === points.at(-1)[0] && points[0][1] === points.at(-1)[1];
  } else if (kind === "rectangle") {
    const start = pair(find(node, "start"), [0, 0]);
    const end = pair(find(node, "end"), [0, 0]);
    points = [start, [end[0], start[1]], end, [start[0], end[1]], start];
    closed = true;
  } else if (kind === "circle") {
    const center = pair(find(node, "center"), [0, 0]);
    const radius = number(value(node, "radius"), 0);
    points = [];
    for (let k = 0; k < 49; k += 1) {
      const [cos, sin] = cosSin(2 * Math.PI * k / 48);
      points.push([center[0] + radius * cos, center[1] + radius * sin]);
    }
    closed = true;
  } else if (kind === "arc") {
    const start = pair(find(node, "start"), [0, 0]);
    const mid = pair(find(node, "mid"), null);
    const end = pair(find(node, "end"), [0, 0]);
    points = mid !== null ? arcPoints(start, mid, end) : [start, end];
  } else if (kind === "bezier") {
    points = bezierPoints(findAll(find(node, "pts") ?? [], "xy").map((xy) => pair(xy)));
  } else {
    return [];
  }
  const placed = points.map((point) => place(point));
  if (placed.length < 2) return [];
  const items = [];
  if (fill !== "none" && placed.length > 2) {
    const item = { t: "poly", pts: pts(closed ? placed.slice(0, -1) : placed), ...flags };
    if (fill === "background") item.fill = "background";
    else if (fill === "color") withColor(item, fillColor, fillOpacity);
    else withColor(item, color, opacity);
    items.push(item);
  }
  items.push(withColor({ t: "path", pts: pts(placed), w: r(width), ...(closed ? { closed: true } : {}), ...flags }, color, opacity));
  return items;
}
