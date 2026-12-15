/**
 * A pad's copper in its own frame, and a footprint's pad as the index reads it. A port of the engine's
 * `board_index` (`_rounded_rect`, `_oval`, `_primitive_filled`, `custom_pad_pieces`, `pad_pieces`, `pad_shape`,
 * `_read_pad`), function for function.
 *
 * Pure: no DOM, no Node.
 */
import { pyMin, truthy } from "../../builtins.js";
import { cosSin, disc, penOutlines, rotate, union } from "../../geometry.js";
import { find, head, isText, number, pair, value } from "../../sexpr.js";
import { greater, isNum, lesser, str, valueStr } from "../atoms.js";
import { copperSide, itemLayers, netOf } from "./read.js";
import { CIRCLE_SEGMENTS, circle, graphic, strokeWidth } from "./shapes.js";

const CORNER_SEGMENTS = 4;

/** A rectangle, its corners rounded by `radius` or cut by `chamfer` (the named ones, a Set). */
export function roundedRect(width, height, radius, chamfer = 0, corners = new Set()) {
  const hw = width / 2;
  const hh = height / 2;
  radius = greater(0, lesser(lesser(radius, hw), hh));
  const out = [];
  // KiCad's corners (y down), walked top left, top right, bottom right, bottom left; (sx, sy) points from each into
  // the pad. Corner k's rounding sweeps pi + k pi/2 to a quarter turn on.
  const walk = [
    ["top_left", -hw, -hh, 1, 1],
    ["top_right", hw, -hh, -1, 1],
    ["bottom_right", hw, hh, -1, -1],
    ["bottom_left", -hw, hh, 1, -1],
  ];
  walk.forEach(([name, cx, cy, sx, sy], k) => {
    if (corners.has(name) && chamfer > 0) {
      const onSide = [cx, cy + sy * chamfer];
      const onTopOrBottom = [cx + sx * chamfer, cy];
      out.push(...(k % 2 === 0 ? [onSide, onTopOrBottom] : [onTopOrBottom, onSide]));
    } else if (radius > 0) {
      const ox = cx + sx * radius;
      const oy = cy + sy * radius;
      for (let step = 0; step <= CORNER_SEGMENTS; step += 1) {
        const angle = Math.PI + k * Math.PI / 2 + (Math.PI / 2) * step / CORNER_SEGMENTS;
        const [cos, sin] = cosSin(angle);
        out.push([ox + radius * cos, oy + radius * sin]);
      }
    } else {
      out.push([cx, cy]);
    }
  });
  return out;
}

export function oval(width, height) {
  if (Math.abs(width - height) < 1e-9) return circle([0, 0], width / 2);
  const out = [];
  const half = Math.floor(CIRCLE_SEGMENTS / 2);
  const at = (angle) => cosSin(angle);
  if (width > height) {
    const radius = height / 2;
    const reach = width / 2 - height / 2;
    for (let step = 0; step <= half; step += 1) { // the right end, top to bottom
      const [cos, sin] = at(-Math.PI / 2 + Math.PI * step / half);
      out.push([reach + radius * cos, radius * sin]);
    }
    for (let step = 0; step <= half; step += 1) {
      const [cos, sin] = at(Math.PI / 2 + Math.PI * step / half);
      out.push([-reach + radius * cos, radius * sin]);
    }
  } else {
    const radius = width / 2;
    const reach = height / 2 - width / 2;
    for (let step = 0; step <= half; step += 1) {
      const [cos, sin] = at(Math.PI + Math.PI * step / half);
      out.push([radius * cos, -reach + radius * sin]);
    }
    for (let step = 0; step <= half; step += 1) {
      const [cos, sin] = at(Math.PI * step / half);
      out.push([radius * cos, reach + radius * sin]);
    }
  }
  return out;
}

/**
 * Whether a custom pad's primitive covers its inside: a polygon unless its `(fill ..)` says not; a circle or
 * rectangle when its fill says so, or, saying nothing, drawn with no pen (KiCad 5's filled shape).
 */
export function primitiveFilled(node, width) {
  const fill = find(node, "fill");
  let said = null;
  if (fill !== null && fill.length >= 2) {
    if (Array.isArray(fill[1])) {
      const type = find(fill, "type");
      said = type === null || type.length < 2 ? null : str(type, 1);
    } else {
      said = str(fill, 1);
    }
  }
  if (said !== null) return said === "yes" || said === "solid";
  return (head(node) ?? "").endsWith("poly") || width <= 0;
}

/**
 * A custom pad's copper in its own frame, as KiCad makes it: its anchor and each primitive united (`union`): the
 * pieces, largest first, each `[outline, holes]`.
 */
export function customPadPieces(pad) {
  const size = pair(find(pad, "size"), [0, 0]);
  const width = Math.abs(size[0]);
  const height = Math.abs(size[1]);
  const options = find(pad, "options");
  let anchor = "circle";
  if (options !== null) {
    const said = value(options, "anchor");
    anchor = truthy(said) ? valueStr(options, "anchor") : "circle";
  }
  const covered = [];
  if (width > 0 && (anchor === "circle" || height > 0)) {
    covered.push(anchor === "circle" ? disc([0, 0], width / 2) : roundedRect(width, height, 0));
  }
  for (const primitive of (find(pad, "primitives") ?? []).slice(1)) {
    if (!Array.isArray(primitive)) continue;
    const drawn = graphic(primitive);
    if (drawn === null) continue;
    const [points, closed] = drawn;
    const pen = strokeWidth(primitive);
    if (closed && points.length >= 3 && primitiveFilled(primitive, pen)) covered.push(points);
    if (pen > 0 || !closed) covered.push(...penOutlines(points, greater(pen, 0), { closed }));
  }
  const pieces = union(covered);
  return pieces.length ? pieces : [[roundedRect(width, height, 0), []]];
}

// A pad's shape name, `(pad "1" smd <shape> ...)`: rect when it names none.
function shapeOf(pad) {
  return pad.length > 3 && isText(pad, 3) ? str(pad, 3) : "rect";
}

/** The pad's copper as pieces with holes, in its own frame: one piece but for a custom pad. */
export function padPieces(pad) {
  return shapeOf(pad) === "custom" ? customPadPieces(pad) : [[padShape(pad), []]];
}

/** The pad's copper outline in its own frame, centred on its shape (not yet offset or turned). */
export function padShape(pad) {
  const shape = shapeOf(pad);
  const size = pair(find(pad, "size"), [0, 0]);
  const width = Math.abs(size[0]);
  const height = Math.abs(size[1]);
  if (shape === "circle") return circle([0, 0], width / 2);
  if (shape === "oval") return oval(width, height);
  if (shape === "trapezoid") {
    const [dx, dy] = pair(find(pad, "rect_delta"), [0, 0]).map((item) => item / 2);
    const hw = width / 2;
    const hh = height / 2;
    return [[-hw - dy, hh + dx], [hw + dy, hh - dx], [hw - dy, -hh + dx], [-hw + dy, -hh - dx]];
  }
  if (shape === "rect" || shape === "roundrect") {
    const radius = shape === "roundrect" ? number(value(pad, "roundrect_rratio"), 0) * lesser(width, height) : 0;
    const chamferNode = find(pad, "chamfer");
    const corners = new Set((chamferNode ?? []).slice(1).map((_item, index) => str(chamferNode, index + 1)));
    const chamfer = corners.size ? number(value(pad, "chamfer_ratio"), 0) * lesser(width, height) : 0;
    return roundedRect(width, height, radius, chamfer, corners);
  }
  if (shape === "custom") return customPadPieces(pad)[0][0];
  return roundedRect(width, height, 0);
}

/** A footprint's pad as the index reads it: `[pad, hole]`, either null (an unplated hole is a hole, not a pad). */
export function readPad(node, frame, ref, table) {
  const kind = node.length > 2 ? str(node, 2) : "";
  const at = find(node, "at");
  const local = pair(at, [0, 0]);
  const angle = at !== null && at.length > 3 ? number(at[3]) : 0;
  const center = frame.place(local);
  const drill = find(node, "drill");
  const drillSizes = (drill ?? []).slice(1).filter(isNum);
  if (kind === "np_thru_hole") {
    const size = drillSizes.length ? drillSizes[0] : pair(find(node, "size"), [0, 0])[0];
    return [null, { at: center, diameter: size, part: ref }];
  }
  const side = copperSide(itemLayers(node));
  if (side === null) return [null, null]; // paste or mask only: no copper to point at
  const offset = drill !== null ? pair(find(drill, "offset"), [0, 0]) : [0, 0];
  const polygon = padShape(node).map(([x, y]) => {
    const [dx, dy] = rotate(x + offset[0], y + offset[1], angle);
    return [center[0] + dx, center[1] + dy];
  });
  return [{
    part: ref,
    number: node.length > 1 ? str(node, 1) : "",
    name: valueStr(node, "pinfunction"),
    net: netOf(node, table),
    type: valueStr(node, "pintype"),
    side,
    at: center,
    polygon,
    drill: drillSizes.length && kind === "thru_hole" ? pyMin(drillSizes) : null,
    shared: 1,
  }, null];
}
