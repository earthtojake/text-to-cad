/**
 * A placed symbol as plot items: its body from the drawing the file embeds, its pins (their names and numbers as
 * the symbol shows them) and its shown fields. Ported from the engine's Python plotter's (until 0.12)
 * `_pin_geometry`, `_pin_items`, `_plain`, `_field_items` and `_symbol_items`.
 *
 * Pure: no DOM, no Node.
 */
import { hypot } from "../builtins.js";
import { cosSinDegrees } from "../geometry.js";
import { find, findAll, head, number } from "../sexpr.js";
import { textStrokes } from "../../plot2d/strokeFont.js";
import { effectsOf, pt, pts, r, shapeItems, textItem } from "./items.js";
import { screenTransform, symbolTransform } from "./library.js";
import { WIRE_WIDTH, nth, selectorOrNone, str } from "./model.js";

const TEXT_MARGIN = 0.1016; // KiCad's PIN_TEXT_MARGIN, 4 mils: a pin's text off its line
const INVERT_RADIUS = 0.381; // an inverted pin's bubble
const CLOCK_SIZE = 0.508;

/** A pin's tip and body end on the sheet, and its direction from the tip to the body. */
export function pinGeometry(symbol, pin) {
  const transform = symbolTransform(symbol.angle, symbol.mirror);
  const [cos, sin] = cosSinDegrees(pin.angle);
  const endLib = [pin.at[0] + pin.length * cos, pin.at[1] + pin.length * sin];
  let tip = transform(pin.at);
  let end = transform(endLib);
  tip = [symbol.at[0] + tip[0], symbol.at[1] + tip[1]];
  end = [symbol.at[0] + end[0], symbol.at[1] + end[1]];
  const length = hypot(end[0] - tip[0], end[1] - tip[1]);
  const direction = length > 1e-9 ? [(end[0] - tip[0]) / length, (end[1] - tip[1]) / length] : [1, 0];
  return [tip, end, direction];
}

/** A pin's text effects: its size, the thinner of a wire's width and a sixth of its height. */
export function plain(size) {
  return { size, w: size[0] / 6 < WIRE_WIDTH ? size[0] / 6 : WIRE_WIDTH, justify: [], italic: false, hidden: false };
}

/** A pin's line (and bubble, and clock), its name and its number, onto `layers`. */
export function pinItems(symbol, lib, pin, net, layers) {
  const [tip, end, [dx, dy]] = pinGeometry(symbol, pin);
  const ref = selectorOrNone("pad", { ref: symbol.ref, pad: pin.number });
  const flags = { ...(ref ? { ref } : {}), ...(net ? { net } : {}) };
  let lineEnd = end;
  if (pin.shape === "inverted" || pin.shape === "inverted_clock") {
    lineEnd = [end[0] - dx * 2 * INVERT_RADIUS, end[1] - dy * 2 * INVERT_RADIUS];
    const center = [end[0] - dx * INVERT_RADIUS, end[1] - dy * INVERT_RADIUS];
    layers.get("pins").push({ t: "circle", at: pt(center), r: r(INVERT_RADIUS), w: r(WIRE_WIDTH), ...flags });
  }
  if (pin.length > 0) layers.get("pins").push({ t: "path", pts: pts([tip, lineEnd]), w: r(WIRE_WIDTH), ...flags });
  if (["clock", "inverted_clock", "clock_low", "edge_clock_high"].includes(pin.shape)) {
    const nx = -dy;
    const ny = dx;
    const points = [[end[0] + nx * CLOCK_SIZE, end[1] + ny * CLOCK_SIZE], [end[0] + dx * CLOCK_SIZE, end[1] + dy * CLOCK_SIZE],
      [end[0] - nx * CLOCK_SIZE, end[1] - ny * CLOCK_SIZE]];
    layers.get("pins").push({ t: "path", pts: pts(points), w: r(WIRE_WIDTH), ...flags });
  }
  const horizontal = Math.abs(dx) >= Math.abs(dy);
  const angle = horizontal ? 0 : 90;
  // "Above" a pin's line: up the page for a horizontal pin, to the left for a vertical one (its text turned).
  const above = horizontal ? [0, -1] : [-1, 0];
  const middle = [(tip[0] + end[0]) / 2, (tip[1] + end[1]) / 2];
  const name = pin.name && pin.name !== "~" ? pin.name : "";
  const showNames = name && !lib.pinNamesHidden;
  const showNumbers = pin.number && !lib.pinNumbersHidden;
  const numberSize = pin.numberSize[0];
  const nameSize = pin.nameSize[0];
  if (showNames && lib.pinNamesOffset > 0) {
    // Inside the body, past its end, justified away from the pin; the number above the line.
    const at = [end[0] + dx * lib.pinNamesOffset, end[1] + dy * lib.pinNamesOffset];
    const forward = horizontal ? dx > 0 : dy < 0; // a vertical pin's text reads up the page
    const item = textItem(name, at, angle, plain(pin.nameSize), { justify: [forward ? "left" : "right"], flags });
    if (item) layers.get("pin_names").push(item);
    if (showNumbers) {
      const off = TEXT_MARGIN + numberSize / 2 + WIRE_WIDTH / 2;
      const number = textItem(pin.number, [middle[0] + above[0] * off, middle[1] + above[1] * off], angle, plain(pin.numberSize),
        { justify: [], flags });
      if (number) layers.get("pin_numbers").push(number);
    }
    return;
  }
  if (showNames) {
    const off = TEXT_MARGIN + nameSize / 2 + WIRE_WIDTH / 2;
    const item = textItem(name, [middle[0] + above[0] * off, middle[1] + above[1] * off], angle, plain(pin.nameSize), { justify: [], flags });
    if (item) layers.get("pin_names").push(item);
  }
  if (showNumbers) {
    const off = TEXT_MARGIN + numberSize / 2 + WIRE_WIDTH / 2;
    const sign = showNames ? -1 : 1;
    const item = textItem(pin.number, [middle[0] + sign * above[0] * off, middle[1] + sign * above[1] * off], angle,
      plain(pin.numberSize), { justify: [], flags });
    if (item) layers.get("pin_numbers").push(item);
  }
}

// Python's min and max of a run of numbers: the first of equals.
function extent(values) {
  let low = values[0];
  let high = values[0];
  for (const value of values) {
    if (value < low) low = value;
    if (value > high) high = value;
  }
  return [low, high];
}

/**
 * A placed symbol's shown fields, each where KiCad draws it. The file holds a field's position as drawn (the
 * symbol's transform already applied) and its angle and justification as the unturned symbol has them: so its box
 * (its text laid at its position, justified, turned by its own angle) is mirrored about its position and turned by
 * the symbol's transform there, and its text centred in that box, horizontal, or vertical where the symbol's
 * quarter turn makes it so.
 */
export function fieldItems(symbol, node) {
  const items = [];
  const transform = screenTransform(symbol.angle, symbol.mirror);
  const turned = Math.abs(cosSinDegrees(symbol.angle)[1]) > 0.5;
  const ref = selectorOrNone("part", { ref: symbol.ref });
  for (const prop of findAll(node, "property")) {
    if (prop.length < 3) continue;
    const name = str(prop, 1);
    let text = str(prop, 2);
    if (name === "Reference") text = symbol.ref;
    const effects = effectsOf(prop);
    if (effects.hidden || !text || find(prop, "at") === null) continue;
    const atNode = find(prop, "at");
    const at = [number(nth(atNode, 1)), number(nth(atNode, 2))];
    const own = atNode.length > 3 ? number(atNode[3]) : 0;
    const strokes = textStrokes(text, { size: effects.size, at, angle: own, justify: effects.justify, markup: true });
    const points = strokes.flat();
    if (!points.length) continue;
    const [lowX, highX] = extent(points.map((point) => point[0]));
    const [lowY, highY] = extent(points.map((point) => point[1]));
    const cx = (lowX + highX) / 2;
    const cy = (lowY + highY) / 2;
    const moved = transform([cx - at[0], cy - at[1]]);
    const center = [at[0] + moved[0], at[1] + moved[1]];
    let horizontal = Math.abs(cosSinDegrees(own)[1]) < 0.5;
    if (turned) horizontal = !horizontal;
    const item = textItem(text, center, horizontal ? 0 : 90, effects, { justify: [], flags: { field: name, ...(ref ? { ref } : {}) } });
    if (item) items.push(item);
  }
  return items;
}

/** A placed symbol's body, texts and pins (where its library is embedded) and its fields, onto `layers`. */
export function symbolItems(symbol, lib, node, nets, layers) {
  const ref = selectorOrNone("part", { ref: symbol.ref });
  const flags = { ...(ref ? { ref } : {}), ...(symbol.uuid ? { id: symbol.uuid } : {}) };
  if (lib !== null) {
    const transform = symbolTransform(symbol.angle, symbol.mirror);
    const place = (point) => {
      const [x, y] = transform(point);
      return [symbol.at[0] + x, symbol.at[1] + y];
    };
    const graphics = lib.graphics.filter(([unit, style]) => (unit === 0 || unit === symbol.unit) && (style === 0 || style === symbol.bodyStyle));
    // Fills first, under every outline, as KiCad draws a body's background behind its lines.
    const drawn = [];
    for (const [, , item] of graphics) {
      const kind = head(item);
      if (kind === "text" || kind === "text_box") continue;
      drawn.push(...shapeItems(item, place, WIRE_WIDTH, flags));
    }
    layers.get("symbols").push(...drawn.filter((item) => item.t === "poly"), ...drawn.filter((item) => item.t !== "poly"));
    for (const [, , item] of graphics) {
      if (head(item) !== "text") continue;
      const effects = effectsOf(item);
      const atNode = find(item, "at") ?? [null, 0, 0, 0];
      let own = atNode.length > 3 ? number(atNode[3]) : 0;
      own = Math.abs(own) > 360 ? own / 10 : own;
      const horizontal = (Math.abs(cosSinDegrees(own)[1]) < 0.5) !== (Math.abs(cosSinDegrees(symbol.angle)[1]) > 0.5);
      const text = textItem(str(item, 1), place([number(nth(atNode, 1)), number(nth(atNode, 2))]), horizontal ? 0 : 90, effects,
        { justify: [], flags });
      if (text) layers.get("symbols").push(text);
    }
    for (const pin of lib.pins) {
      if ((pin.unit !== 0 && pin.unit !== symbol.unit) || (pin.style !== 0 && pin.style !== symbol.bodyStyle) || pin.hidden) continue;
      pinItems(symbol, lib, pin, nets.get(pin.number) ?? null, layers);
    }
  }
  layers.get("fields").push(...fieldItems(symbol, node));
}
