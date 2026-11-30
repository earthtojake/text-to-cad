/**
 * A board's dimensions as the lines KiCad draws for them (`pcb_dimension.cpp`'s `updateGeometry`). A port of the
 * engine's `dimensions`, function for function: the extension lines, crossbar, arrows and leader KiCad builds from
 * what a `(dimension ...)` stores, for the five kinds and a KiCad 5 dimension (read as an aligned one), a crossbar
 * or leader stopped at the text's box.
 *
 * Pure: no DOM, no Node.
 */
import { dist, hypot, pyMin, truthy } from "../builtins.js";
import { atan2, cosSinDegrees } from "../geometry.js";
import { find, findAll, number, pair, value } from "../sexpr.js";
import { lesser, samePoint, valueStr } from "./atoms.js";

const ARROW_ANGLE = 27.5; // degrees each side of the line an arrowhead's barbs open
const INWARD_ARROW_RATIO = 2; // an inward arrow's tail, in arrowhead lengths
const ARROW_LENGTH = 1.27; // 50 mils: KiCad's default arrow length, mm
const DEGREES = 180 / Math.PI; // what math.degrees multiplies by

/** What KiCad draws for one dimension: its segments, circles, line width and text (its `gr_text` node, or null). */
export class Dimension {
  constructor(layer, width, segments, circles, text) {
    Object.assign(this, { layer, width, segments, circles, text });
  }
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1]];
const add = (a, b) => [a[0] + b[0], a[1] + b[1]];

/** KiCad's `VECTOR2::Resize`: the vector's direction, `length` long (negative turns it round). */
function resize(vector, length) {
  const norm = hypot(vector[0], vector[1]);
  if (norm === 0) return [0, 0];
  return [vector[0] * length / norm, vector[1] * length / norm];
}

/** KiCad's `RotatePoint`: counter-clockwise on screen in its y-down frame. */
function turn(vector, degrees) {
  const [cos, sin] = cosSinDegrees(degrees);
  return [vector[0] * cos + vector[1] * sin, vector[1] * cos - vector[0] * sin];
}

/** KiCad's `EDA_ANGLE( vector )`: atan2 in its y-down frame, degrees. */
function angleOf(vector) {
  return vector[0] === 0 && vector[1] === 0 ? 0 : atan2(vector[1], vector[0]) * DEGREES;
}

const sign = (value) => (value > 0 ? 1 : 0) - (value < 0 ? 1 : 0);

/** `drawAnArrow`: two barbs from `at` along `angle`, and a tail first when it has one. */
function arrow(segments, at, angle, length, tail = 0) {
  if (truthy(tail)) segments.push([at, add(at, turn([tail, 0], -angle))]);
  segments.push([at, add(at, turn([length, 0], -angle + ARROW_ANGLE))]);
  segments.push([at, add(at, turn([length, 0], -angle - ARROW_ANGLE))]);
}

function insideOf(point, polygon) {
  let found = false;
  for (let index = 0; index < polygon.length; index += 1) {
    const [x1, y1] = polygon[index];
    const [x2, y2] = polygon[(index + 1) % polygon.length];
    if ((y1 > point[1]) !== (y2 > point[1]) && point[0] < x1 + (point[1] - y1) * (x2 - x1) / (y2 - y1)) found = !found;
  }
  return found;
}

/** Where segment `a`-`b` meets segment `c`-`d`, if it does (else null). */
function crossing(a, b, c, d) {
  const rx = b[0] - a[0];
  const ry = b[1] - a[1];
  const sx = d[0] - c[0];
  const sy = d[1] - c[1];
  const denominator = rx * sy - ry * sx;
  if (Math.abs(denominator) < 1e-12) return null;
  const t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / denominator;
  const u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / denominator;
  if (t >= 0 && t <= 1 && u >= 0 && u <= 1) return [a[0] + t * rx, a[1] + t * ry];
  return null;
}

/** `segPolyIntersection`: walking from `a` towards `b`, the first point on the polygon (else null). */
function hit(polygon, a, b) {
  if (insideOf(a, polygon)) return null;
  let end = b;
  let best = null;
  for (let index = 0; index < polygon.length; index += 1) {
    const point = crossing(a, b, polygon[index], polygon[(index + 1) % polygon.length]);
    if (point !== null && dist(point, a) < dist(end, a)) {
      end = point;
      best = point;
    }
  }
  return best;
}

/** `CollectKnockedOutSegments`: the segment, with the part inside the polygon taken out. */
function knockedOut(polygon, a, b) {
  const first = hit(polygon, a, b);
  const last = hit(polygon, b, a);
  const out = [];
  if (first !== null) out.push([a, first]);
  if (last !== null && !(first !== null && dist(last, a) < 1e-9 && dist(first, b) < 1e-9)) out.push([last, b]);
  if (!insideOf(a, polygon) && !insideOf(b, polygon) && first === null && last === null) out.push([a, b]);
  return out;
}

function pointsOf(node) {
  const pts = find(node, "pts");
  return pts !== null ? findAll(pts, "xy").map((point) => pair(point)) : [];
}

function styleOf(node) {
  const style = find(node, "style");
  const values = {
    thickness: 0.2, arrow_length: ARROW_LENGTH, extension_offset: 0, arrow_direction: "outward",
    extension_height: ARROW_LENGTH * cosSinDegrees(ARROW_ANGLE)[1], text_frame: 0,
  };
  if (style !== null) {
    for (const key of ["thickness", "arrow_length", "extension_offset", "extension_height", "text_frame"]) {
      if (value(style, key) !== null) values[key] = number(value(style, key), values[key]);
    }
    if (value(style, "arrow_direction") !== null) values.arrow_direction = valueStr(style, "arrow_direction");
  }
  return values;
}

/**
 * What KiCad draws for the `(dimension ...)` `node`, in its own (the board's) frame, or null. `textBox(grText,
 * growX, growY)` answers the dimension's text box (`[corners, width, centre]`), for the crossbar and the leader to
 * stop at.
 */
export function dimensionShapes(node, textBox) {
  const layer = value(node, "layer") !== null ? valueStr(node, "layer") : null;
  const grText = find(node, "gr_text");
  const legacy = find(node, "width") !== null && find(node, "type") === null;
  const kind = legacy ? "aligned" : truthy(value(node, "type")) ? valueStr(node, "type") : "aligned";
  const style = styleOf(node);
  const width = legacy ? number(value(node, "width"), style.thickness) : style.thickness;
  const arrowLength = style.arrow_length;
  const offset = style.extension_offset;
  const extensionHeight = style.extension_height;
  const inward = style.arrow_direction === "inward";
  const segments = [];
  const circles = [];
  let start;
  let end;
  let height;
  if (legacy) {
    // KiCad 5 stored what it drew; KiCad reads it as an aligned dimension: feature1's and feature2's first points,
    // and a height from the crossbar (read backwards, as KiCad reads it).
    const [first, second, crossbar] = ["feature1", "feature2", "crossbar"].map((key) => pointsOf(find(node, key) ?? []));
    if (!first.length || !second.length) return null;
    [start, end] = [first[0], second[0]];
    height = 0;
    if (crossbar.length >= 2) {
      const [barStart, barEnd] = [crossbar[1], crossbar[0]];
      const along = sub(barStart, start);
      const across = sub(barEnd, barStart);
      height = hypot(along[0], along[1]) * (along[0] * across[1] - along[1] * across[0] > 0 ? -1 : 1);
    }
  } else {
    const points = pointsOf(node);
    if (points.length < 2) return null;
    [start, end] = [points[0], points[1]];
    height = number(value(node, "height"), 0);
  }
  const glyph = glyphWidth(grText);
  const pen = penOf(grText);

  const box = (growY) => (grText !== null ? textBox(grText, glyph / 2, growY)[0] : null);
  const truthyPolygon = (polygon) => polygon !== null && polygon.length > 0;

  if (kind === "aligned" || kind === "orthogonal") {
    let horizontal = false;
    let extension;
    if (kind === "orthogonal") {
      horizontal = Math.trunc(number(value(node, "orientation"), 0)) === 0;
      extension = horizontal ? [0, height] : [height, 0];
    } else {
      const dimension = sub(end, start);
      extension = height > 0 ? [-dimension[1], dimension[0]] : [dimension[1], -dimension[0]];
    }
    const reach = Math.abs(height) - offset + extensionHeight;
    let foot = add(start, resize(extension, offset));
    segments.push([foot, add(foot, resize(extension, reach))]);
    const barStart = add(start, resize(extension, sign(height) * height));
    let barEnd;
    if (kind === "orthogonal") {
      barEnd = horizontal ? [end[0], barStart[1]] : [barStart[0], end[1]];
      const back = horizontal ? [0, end[1] - barEnd[1]] : [end[0] - barEnd[0], 0];
      foot = sub(barEnd, resize(back, extensionHeight));
      segments.push([foot, add(foot, resize(back, hypot(back[0], back[1]) - offset + extensionHeight))]);
    } else {
      barEnd = add(end, resize(extension, sign(height) * height));
      foot = add(end, resize(extension, offset));
      segments.push([foot, add(foot, resize(extension, reach))]);
    }
    const polygon = box(kind === "aligned" ? -pen : pen);
    segments.push(...(truthyPolygon(polygon) ? knockedOut(polygon, barStart, barEnd) : [[barStart, barEnd]]));
    const along = kind === "orthogonal" ? angleOf(sub(barEnd, barStart)) : angleOf(sub(end, start));
    if (inward) {
      arrow(segments, barStart, along + 180, arrowLength, arrowLength * INWARD_ARROW_RATIO);
      arrow(segments, barEnd, along, arrowLength, arrowLength * INWARD_ARROW_RATIO);
    } else {
      arrow(segments, barStart, along, arrowLength);
      arrow(segments, barEnd, along + 180, arrowLength);
    }
  } else if (kind === "center") {
    let arm = sub(end, start);
    segments.push([sub(start, arm), add(start, arm)]);
    arm = turn(arm, -90);
    segments.push([sub(start, arm), add(start, arm)]);
  } else if (kind === "radial") {
    let arm = [0, arrowLength];
    segments.push([sub(start, arm), add(start, arm)]);
    arm = turn(arm, -90);
    segments.push([sub(start, arm), add(start, arm)]);
    const radial = resize(sub(end, start), number(value(node, "leader_length"), arrowLength * 3));
    const knee = add(end, radial);
    const at = grText !== null ? pair(find(grText, "at")) : null;
    const polygon = box(pen);
    for (const [a, b] of at ? [[end, knee], [knee, at]] : [[end, knee]]) {
      segments.push(...(truthyPolygon(polygon) ? knockedOut(polygon, a, b) : [[a, b]]));
    }
    arrow(segments, end, angleOf(radial), arrowLength);
  } else if (kind === "leader") {
    const line = sub(end, start);
    const begin = add(start, resize(line, offset));
    const at = grText !== null ? pair(find(grText, "at")) : null;
    const frame = Math.trunc(style.text_frame);
    const polygon = box(pen * 2);
    let circle = null;
    if (frame === 2 && grText !== null) {
      const [, across, centre] = textBox(grText, glyph / 2, pen * 2);
      circle = [centre, across / 2 - pen / 2];
    }
    let stop = truthyPolygon(polygon) && frame !== 2 ? hit(polygon, start, end) : null;
    if (circle !== null) stop = circleHit(circle, start, end);
    stop = stop ?? end;
    segments.push([begin, stop]);
    arrow(segments, begin, angleOf(line), arrowLength);
    if (frame === 1 && truthyPolygon(polygon)) {
      for (let index = 0; index < 4; index += 1) segments.push([polygon[index], polygon[(index + 1) % 4]]);
    } else if (circle !== null) {
      circles.push(circle);
    }
    if (at && samePoint(stop, end)) {
      const textStop = circle !== null ? circleHit(circle, end, at) : truthyPolygon(polygon) ? hit(polygon, end, at) : null;
      if (textStop !== null) segments.push([end, textStop]);
    }
  } else {
    return null;
  }
  return new Dimension(layer, width, segments, circles, grText);
}

/** The width of one glyph of the text, KiCad's `GetTextWidth`: its font's size across. */
function glyphWidth(grText) {
  const font = grText !== null ? find(find(grText, "effects") ?? [], "font") : null;
  const size = font !== null ? pair(find(font, "size"), [1, 1]) : [1, 1];
  return Math.abs(size[1]);
}

/** The text's stroke, KiCad's `GetEffectiveTextPenWidth`: its thickness, else a size's eighth. */
function penOf(grText) {
  const font = grText !== null ? find(find(grText, "effects") ?? [], "font") : null;
  const thickness = font !== null ? number(value(font, "thickness"), 0) : 0;
  const size = font !== null ? pair(find(font, "size"), [1, 1]) : [1, 1];
  return truthy(thickness) ? thickness : lesser(Math.abs(size[0]), Math.abs(size[1])) / 8;
}

/** `segCircleIntersection`: walking from `a` towards `b`, the first point on the circle (else null). */
function circleHit(circle, a, b) {
  const [[cx, cy], radius] = circle;
  if (dist(a, [cx, cy]) <= radius) return null;
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const fx = a[0] - cx;
  const fy = a[1] - cy;
  const qa = dx * dx + dy * dy;
  const qb = 2 * (fx * dx + fy * dy);
  const qc = fx * fx + fy * fy - radius * radius;
  const disc = qb * qb - 4 * qa * qc;
  if (qa === 0 || disc < 0) return null;
  const hits = [(-qb - Math.sqrt(disc)) / (2 * qa), (-qb + Math.sqrt(disc)) / (2 * qa)].filter((t) => t >= 0 && t <= 1);
  if (!hits.length) return null;
  const t = pyMin(hits);
  return [a[0] + t * dx, a[1] + t * dy];
}
