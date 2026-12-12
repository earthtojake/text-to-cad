/**
 * A board's texts and dimensions as the index reads them, and the naming of items whose uuids copies of a
 * footprint share. A port of the engine's `board_index` (`_text_effects`, `_text_box`, `_text_item`,
 * `_footprint_text`, `_read_dimension`, `_Named`), function for function.
 *
 * Pure: no DOM, no Node.
 */
import { BOARD_ITEM_KINDS } from "../../../boardRefs.js";
import { formatG, hypot, pyMax, pyMin, strip, truthy } from "../../builtins.js";
import { cosSinDegrees } from "../../geometry.js";
import { find, head, isText, number, pair, value } from "../../sexpr.js";
import { textStrokes } from "../../../plot2d/strokeFont.js";
import { asString, isNum, str, valueStr } from "../atoms.js";
import { hidden, itemId, layerOf, locked } from "./read.js";
import { pointsOf } from "./shapes.js";

/** A text's `(effects ...)`: `[[height, width], stroke, justify]`, as the plot reads them. */
export function textEffects(node) {
  const effects = find(node, "effects");
  const font = effects !== null ? find(effects, "font") : null;
  const size = font !== null ? pair(find(font, "size"), [1, 1]) : [1, 1];
  const thickness = font !== null ? number(value(font, "thickness"), 0) : 0;
  const justifyNode = effects !== null ? find(effects, "justify") : null;
  const justify = (justifyNode ?? []).slice(1).map((_atom, index) => str(justifyNode, index + 1));
  return [[Math.abs(size[0]), Math.abs(size[1])], truthy(thickness) ? thickness : Math.abs(size[0]) * 0.15, justify];
}

/**
 * The box `text`'s letters fill where KiCad puts it: drawn unturned about its anchor in the stroke font, its stroke
 * round it, then turned and placed as KiCad turns text.
 */
export function textBox(text, at, angle, node) {
  const [size, thickness, justify] = textEffects(node);
  const points = textStrokes(text, { size, justify, mirror: justify.includes("mirror"), markup: true }).flat();
  if (!points.length) return [];
  const reach = thickness / 2;
  const x0 = pyMin(points.map(([x]) => x)) - reach;
  const y0 = pyMin(points.map(([, y]) => y)) - reach;
  const x1 = pyMax(points.map(([x]) => x)) + reach;
  const y1 = pyMax(points.map(([, y]) => y)) + reach;
  const [cos, sin] = cosSinDegrees(angle);
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map(([x, y]) => [at[0] + x * cos + y * sin, at[1] - x * sin + y * cos]);
}

export function textItem(text, layer, at, angle, node, part) {
  return { id: itemId(node), text, layer, at, angle, size: textEffects(node)[0][0], polygon: textBox(text, at, angle, node), part,
    locked: locked(node) };
}

const VARIABLE = /\$\{([^}]+)\}/g;

/**
 * A footprint's text as the plot draws it (a field shown, an `fp_text`; `${REFERENCE}` and its kin substituted),
 * or null for one it does not draw. `fields` is a Map of the footprint's fields.
 */
export function footprintText(node, frame, ref, valueText, fields) {
  if (hidden(node) || node.length < 3) return null;
  let text;
  if (head(node) === "property") {
    if (!isText(node, 2)) return null;
    text = asString(node[2]);
  } else { // fp_text reference|value|user "text"
    const which = str(node, 1);
    text = which === "reference" ? ref : which === "value" ? valueText : str(node, 2);
  }
  const own = { REFERENCE: ref, VALUE: valueText };
  text = text.replace(VARIABLE, (whole, name) => (Object.hasOwn(own, name) ? own[name] : fields.has(name) ? fields.get(name) : whole));
  const layer = layerOf(node);
  const at = find(node, "at");
  if (!strip(text) || layer === null || at === null) return null;
  const angle = at.length > 3 ? number(at[3]) : 0;
  return textItem(text, layer, frame.place(pair(at, [0, 0])), angle, node, ref || null);
}

const DIMENSION_TYPES = ["aligned", "orthogonal", "leader", "center", "radial"];

/**
 * A dimension, from KiCad 6's `(dimension (type ..) (pts ..) (height ..) ...)` or a KiCad 5 board's, whose
 * extension lines and crossbar are saved as it drew them.
 */
export function readDimension(node, part) {
  const layer = layerOf(node);
  if (layer === null) return null;
  const shown = find(node, "gr_text");
  let valueText = shown !== null && shown.length > 1 && isText(shown, 1) ? asString(shown[1]) : "";
  const lines = [];
  const kindAtom = value(node, "type");
  const kind = truthy(kindAtom) ? valueStr(node, "type") : "aligned";
  let measured;
  if (find(node, "crossbar") !== null) { // KiCad 5
    for (const key of ["feature1", "feature2", "crossbar"]) {
      const ends = pointsOf(find(find(node, key) ?? [], "pts"));
      if (ends.length >= 2) lines.push([ends[0], ends[1]]);
    }
    measured = node.length > 1 && isNum(node[1]) ? node[1] : null;
  } else {
    const ends = pointsOf(find(node, "pts"));
    if (ends.length < 2) return null;
    const [[sx, sy], [ex, ey]] = ends;
    const height = number(value(node, "height"), 0);
    measured = hypot(ex - sx, ey - sy);
    if (kind === "orthogonal") {
      const vertical = number(value(node, "orientation"), 0) === 1;
      const [near, far] = vertical ? [[sx + height, sy], [sx + height, ey]] : [[sx, sy + height], [ex, sy + height]];
      lines.push([[sx, sy], near], [near, far], [far, [ex, ey]]);
      measured = vertical ? Math.abs(ey - sy) : Math.abs(ex - sx);
    } else if (kind === "center") {
      const dx = ex - sx;
      const dy = ey - sy;
      lines.push([[sx - dx, sy - dy], [sx + dx, sy + dy]], [[sx + dy, sy - dx], [sx - dy, sy + dx]]);
    } else if (kind === "leader" || kind === "radial") {
      lines.push([[sx, sy], [ex, ey]]);
    } else if (measured > 0) { // aligned: the crossbar stands `height` off the measured line, KiCad's way round (y down)
      const ox = -(ey - sy) / measured * height;
      const oy = (ex - sx) / measured * height;
      const near = [sx + ox, sy + oy];
      const far = [ex + ox, ey + oy];
      lines.push([[sx, sy], near], [near, far], [far, [ex, ey]]);
    }
  }
  if (!valueText && isNum(measured) && kind !== "leader" && kind !== "center") valueText = `${formatG(measured, 4)} mm`;
  let polygon = [];
  if (shown !== null && valueText) {
    const at = find(shown, "at");
    if (at !== null) polygon = textBox(valueText, pair(at, [0, 0]), at.length > 3 ? number(at[3]) : 0, shown);
  }
  if (!lines.length && !polygon.length) return null;
  return { id: itemId(node), type: DIMENSION_TYPES.includes(kind) ? kind : "aligned", layer, value: valueText, lines, polygon, part,
    locked: locked(node) };
}

/**
 * Items as they are read, each with its footprint's uuid: an item whose uuid another of its kind shares -- copies
 * of one footprint that kept their items' uuids -- is named under its footprint's, `<footprint uuid>/<uuid>`. A zone
 * is read as one item per layer, all one zone.
 */
export class Named {
  constructor() {
    this.read = new Map(BOARD_ITEM_KINDS.map((kind) => [kind, []]));
  }

  add(kind, items, owner = null) {
    const kept = items.filter((item) => item !== null);
    if (kept.length) this.read.get(kind).push([kept, owner]);
  }

  named(kind) {
    const read = this.read.get(kind);
    const counts = new Map();
    for (const [items] of read) {
      const uid = items[0].id;
      if (uid) counts.set(uid, (counts.get(uid) ?? 0) + 1);
    }
    return read.flatMap(([items, owner]) => items.map((item) => (owner && (counts.get(item.id) ?? 0) > 1
      ? { ...item, id: `${owner}/${item.id}` } : item)));
  }
}
