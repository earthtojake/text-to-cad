/**
 * Labels and hierarchical sheets as plot items: a label's text and flag, a sheet's box, its fields and its pins.
 * Ported from the engine's Python plotter's (until 0.12) `_direction`, `_text_length`, `_flag`, `_label_items` and
 * `_sheet_items`.
 *
 * Pure: no DOM, no Node.
 */
import { pyRound } from "../builtins.js";
import { cosSinDegrees } from "../geometry.js";
import { find, findAll, number } from "../sexpr.js";
import { textStrokes } from "../../plot2d/strokeFont.js";
import { effectsOf, fillOf, pts, r, strokeOf, textItem, withColor } from "./items.js";
import { WIRE_WIDTH, nth, sheetSelector, str } from "./model.js";

const FLAGGED = ["input", "bidirectional", "tri_state"];
const SHAPED = ["input", "output", "bidirectional", "tri_state"];

/** The way a label's body runs from its anchor: angle 0 to the right, 90 up the page (to nine decimals). */
export function direction(angle) {
  const [cos, sin] = cosSinDegrees(angle);
  return [pyRound(cos, 9), pyRound(-sin, 9)];
}

// Python's max of a run of numbers: the first of equals.
function greatest(values) {
  let high = values[0];
  for (const value of values) if (value > high) high = value;
  return high;
}

/** How wide a text of letters `size` tall is drawn, mm. */
export function textLength(text, size) {
  const xs = textStrokes(text, { size: [size, size], justify: ["left"], markup: true }).flat().map((point) => point[0]);
  if (!xs.length) return 0;
  let low = xs[0];
  for (const x of xs) if (x < low) low = x;
  return greatest(xs) - low;
}

/**
 * A label's flag outline in its own frame, the anchor at (0, 0), its body along +x: `input` points at the anchor,
 * `output` away, `bidirectional` and `tri_state` both ways, `passive` none.
 */
export function flag(shape, length, height, near = 0) {
  const half = height / 2;
  const tip = FLAGGED.includes(shape) ? half : 0;
  const far = ["output", "bidirectional", "tri_state"].includes(shape) ? half : 0;
  let points = tip ? [[near, 0]] : [];
  points.push([near + tip, -half], [near + tip + length, -half]);
  if (far) points.push([near + tip + length + far, 0]);
  points.push([near + tip + length, half], [near + tip, half]);
  if (!tip) points = [[near, -half], ...points.slice(1), [near, half]];
  return [...points, points[0]];
}

/** A label's text, and for a global or hierarchical one its flag, onto `layers`. */
export function labelItems(label, layers, net) {
  const size = label.size;
  const effects = { size: [size, size], w: size / 6 < WIRE_WIDTH ? size / 6 : WIRE_WIDTH, justify: [], italic: false, hidden: false };
  const [dx, dy] = direction(label.angle);
  const horizontal = Math.abs(dx) >= Math.abs(dy);
  const angle = horizontal ? 0 : 90;
  const flags = { label: label.kind, ...(net ? { net } : {}), ...(label.uuid ? { id: label.uuid } : {}) };
  const [x, y] = label.at;
  if (label.kind === "local") {
    // Its text sits on its wire, starting at its anchor, read the right way up.
    const lift = size * 0.15 + WIRE_WIDTH;
    const forward = horizontal ? dx > 0 : dy < 0;
    const at = horizontal ? [x, y - lift] : [x - lift, y];
    const item = textItem(label.text, at, angle, effects, { justify: [forward ? "left" : "right", "bottom"], flags });
    if (item) layers.get("labels").push(item);
    return;
  }
  const length = textLength(label.text, size);
  let outline;
  let middle;
  if (label.kind === "global") {
    const height = size * 1.6;
    const margin = size * 0.4;
    outline = flag(label.shape, length + 2 * margin, height);
    const tip = FLAGGED.includes(label.shape) ? height / 2 : 0;
    middle = tip + margin + length / 2;
  } else { // hierarchical: a small flag at the anchor, the text after it
    const height = size;
    outline = flag(label.shape, SHAPED.includes(label.shape) ? 0 : size / 2, height);
    const reach = greatest(outline.map((point) => point[0]));
    middle = reach + size * 0.3 + length / 2;
  }
  // Its own frame turned onto the page: along (dx, dy), across (-dy, dx) for a horizontal label.
  const placed = outline.map(([px, py]) => [x + px * dx - py * dy, y + px * dy + py * dx]);
  layers.get("labels").push({ t: "path", pts: pts(placed), w: r(WIRE_WIDTH), closed: true, ...flags });
  const center = [x + dx * middle, y + dy * middle];
  const item = textItem(label.text, center, angle, effects, { justify: [], flags });
  if (item) layers.get("labels").push(item);
}

/** A hierarchical sheet's box, its fields and its pins (each with its flag and name), onto `layers`. */
export function sheetItems(sheet, node, layers) {
  if (sheet.at === null || sheet.size === null) return;
  const [[x, y], [w, h]] = [sheet.at, sheet.size];
  const flags = { ref: sheetSelector(sheet.path), ...(sheet.uuid ? { id: sheet.uuid } : {}) };
  const [width, color, opacity] = strokeOf(node, WIRE_WIDTH);
  const box = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
  const [fill, fillColor, fillOpacity] = fillOf(node);
  if (fill === "color" && fillColor) layers.get("sheets").push(withColor({ t: "poly", pts: pts(box), ...flags }, fillColor, fillOpacity));
  layers.get("sheets").push(withColor({ t: "path", pts: pts([...box, box[0]]), w: r(width), closed: true, ...flags }, color, opacity));
  for (const prop of findAll(node, "property")) {
    if (prop.length < 3 || find(prop, "at") === null) continue;
    const name = str(prop, 1);
    const role = name === "Sheetname" || name === "Sheet name" ? "name" : name === "Sheetfile" || name === "Sheet file" ? "file" : "field";
    const text = role !== "file" ? str(prop, 2) : `File: ${str(prop, 2)}`;
    const atNode = find(prop, "at");
    const item = textItem(text, [number(nth(atNode, 1)), number(nth(atNode, 2))], atNode.length > 3 ? number(atNode[3]) : 0,
      effectsOf(prop), { flags: { role, ...flags } });
    if (item) layers.get("sheets").push(item);
  }
  const pinNodes = findAll(node, "pin");
  for (let index = 0; index < Math.min(pinNodes.length, sheet.pins.length); index += 1) {
    const pin = sheet.pins[index];
    const effects = effectsOf(pinNodes[index]);
    const size = effects.size[0];
    // A sheet pin's flag points into the box from its edge; its text runs on, inside the box.
    const [dx, dy] = direction(pin.angle + 180);
    const horizontal = Math.abs(dx) >= Math.abs(dy);
    const outline = flag(pin.shape, 0, size);
    const placed = outline.map(([px, py]) => [pin.at[0] + px * dx - py * dy, pin.at[1] + px * dy + py * dx]);
    const pinFlags = { ...flags, role: "pin", ...(pin.net ? { net: pin.net } : {}) };
    layers.get("sheets").push({ t: "path", pts: pts(placed), w: r(WIRE_WIDTH), closed: true, ...pinFlags });
    const reach = greatest(outline.map((point) => point[0])) + size * 0.3;
    const length = textLength(pin.name, size);
    const center = [pin.at[0] + dx * (reach + length / 2), pin.at[1] + dy * (reach + length / 2)];
    const item = textItem(pin.name, center, horizontal ? 0 : 90, { ...effects, justify: [] }, { justify: [], flags: pinFlags });
    if (item) layers.get("sheets").push(item);
  }
}
