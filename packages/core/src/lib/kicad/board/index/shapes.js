/**
 * A board's graphics as points: circles, outlines chained end to end, `(pts ...)` lists, KiCad 5's arcs, every
 * `gr_*`/`fp_*` shape, its stroke and its fill. A port of the engine's `board_index` (`_circle`, `_close`, `_chain`,
 * `_closed`, `points_of`, `_legacy_arc`, `graphic`, `_stroke_width`, `_filled`), function for function.
 *
 * Pure: no DOM, no Node.
 */
import { hypot } from "../../builtins.js";
import { CHORD_TOLERANCE, arcPoints, bezierPoints, chords, cosSin, rotate } from "../../geometry.js";
import { find, head, number, pair, value } from "../../sexpr.js";
import { greater, samePoint, str } from "../atoms.js";

export const JOIN = 1e-4; // a polygon's point this close to the one before it is that point, mm
// KiCad's outline chaining epsilon (DEFAULT_CHAINING_EPSILON_MM): segments whose ends are this close are one outline.
export const CHAIN = 0.01;
export const CIRCLE_SEGMENTS = 24;
export const GRAPHICS = ["line", "rect", "poly", "circle", "arc", "curve"];

/** A circle as `segments` points, the same bits on every platform (`cosSin`). */
export function circle(center, radius, segments = CIRCLE_SEGMENTS) {
  const out = [];
  for (let k = 0; k < segments; k += 1) {
    const [cos, sin] = cosSin(2 * Math.PI * k / segments);
    out.push([center[0] + radius * cos, center[1] + radius * sin]);
  }
  return out;
}

export function close(a, b, within = JOIN) {
  return Math.abs(a[0] - b[0]) <= within && Math.abs(a[1] - b[1]) <= within;
}

// Python's deque, as much of it as `chain` uses: grown at both ends without copying (`left` holds the front reversed).
class Deque {
  constructor(items) {
    this.left = [];
    this.right = [...items];
  }

  get length() {
    return this.left.length + this.right.length;
  }

  first() {
    return this.left.length ? this.left.at(-1) : this.right[0];
  }

  last() {
    return this.right.length ? this.right.at(-1) : this.left[0];
  }

  extend(items) {
    for (const item of items) this.right.push(item);
  }

  extendleft(items) {
    for (const item of items) this.left.push(item);
  }

  toArray() {
    return [...this.left].reverse().concat(this.right);
  }
}

/**
 * Open polylines joined end to end, as KiCad chains an outline's segments: from each line's end, on to the piece
 * whose end is nearest it within `CHAIN`, until none is; then, if that end meets the line's start, the line is
 * closed (a closed line repeats its first point), else it grows from its start the same way. Each piece's ends are
 * filed in a grid of `CHAIN` cells, so a line's end meets only its neighbours.
 */
export function chain(pieces) {
  const pending = pieces.filter((piece) => piece.length >= 2).map((piece) => [...piece]);
  const cells = new Map();
  const cell = (point) => [Math.floor(point[0] / CHAIN), Math.floor(point[1] / CHAIN)];
  pending.forEach((piece, index) => {
    for (const end of [piece[0], piece.at(-1)]) {
      const key = cell(end).join(",");
      if (!cells.has(key)) cells.set(key, []);
      cells.get(key).push(index);
    }
  });
  const used = pending.map(() => false);

  // The unused piece with an end nearest `point` (the first in the outline's order of those as near), and whether
  // that end is its start.
  const nearest = (point) => {
    const [x, y] = cell(point);
    const found = new Set();
    for (const dx of [-1, 0, 1]) {
      for (const dy of [-1, 0, 1]) {
        for (const index of cells.get(`${x + dx},${y + dy}`) ?? []) found.add(index);
      }
    }
    let best = null;
    for (const index of [...found].sort((a, b) => a - b)) {
      if (used[index]) continue;
      for (const [atStart, end] of [[true, pending[index][0]], [false, pending[index].at(-1)]]) {
        if (close(point, end, CHAIN)) {
          const dx = point[0] - end[0];
          const dy = point[1] - end[1];
          const distance = dx * dx + dy * dy;
          if (best === null || distance < best[0]) best = [distance, index, atStart];
        }
      }
    }
    return best === null ? null : [best[1], best[2]];
  };

  const closedLine = (line) => line.length > 2 && close(line.first(), line.last(), CHAIN);

  const lines = [];
  pending.forEach((start, first) => {
    if (used[first]) return;
    used[first] = true;
    const line = new Deque(start);
    for (let found; (found = nearest(line.last())) !== null;) {
      const [index, atStart] = found;
      used[index] = true;
      line.extend(atStart ? pending[index].slice(1) : pending[index].slice(0, -1).reverse());
    }
    for (let found; !closedLine(line) && (found = nearest(line.first())) !== null;) {
      const [index, atStart] = found;
      used[index] = true;
      line.extendleft(atStart ? pending[index].slice(1) : pending[index].slice(0, -1).reverse());
    }
    const joined = line.toArray();
    if (joined.length > 2 && close(joined[0], joined.at(-1), CHAIN)) joined[joined.length - 1] = joined[0];
    lines.push(joined);
  });
  return lines;
}

export function closed(line) {
  return line.length > 3 && samePoint(line[0], line.at(-1));
}

/** A `(pts ...)` list: its points, an `(arc ...)` in it sampled (within `tolerance` of it, given one). */
export function pointsOf(node, tolerance = null) {
  const out = [];
  for (const child of (node ?? []).slice(1)) {
    const name = head(child);
    if (name === "xy") {
      out.push(pair(child));
    } else if (name === "arc") {
      const [start, mid, end] = ["start", "mid", "end"].map((key) => pair(find(child, key)));
      if (start !== null && mid !== null && end !== null) {
        const sampled = arcPoints(start, mid, end, tolerance);
        out.push(...(out.length && close(out.at(-1), sampled[0]) ? sampled.slice(1) : sampled));
      }
    }
  }
  return out;
}

/** A KiCad 5 arc, `(start <centre>) (end <start>) (angle <degrees>)`, as its start, middle and end. */
export function legacyArc(center, start, angle) {
  const turned = (degrees) => {
    const [x, y] = rotate(start[0] - center[0], start[1] - center[1], degrees);
    return [center[0] + x, center[1] + y];
  };
  return [start, turned(-angle / 2), turned(-angle)];
}

/**
 * A graphic item (`gr_*`, `fp_*` or a custom pad's primitive) as `[points, closed]` (a rectangle, a circle, a
 * polygon close on themselves; a line, an arc or a curve do not), or null. An arc's and a circle's chords lie within
 * `CHORD_TOLERANCE` of it.
 */
export function graphic(node) {
  const name = head(node) ?? "";
  const kind = name.includes("_") ? name.slice(name.indexOf("_") + 1) : name;
  if (kind === "line") {
    const start = pair(find(node, "start"));
    const end = pair(find(node, "end"));
    return start && end ? [[start, end], false] : null;
  }
  if (kind === "arc") {
    let [start, mid, end] = ["start", "mid", "end"].map((key) => pair(find(node, key)));
    if (start && end && mid === null && value(node, "angle") !== null) {
      [start, mid, end] = legacyArc(start, end, number(value(node, "angle")));
    }
    return start && mid && end ? [arcPoints(start, mid, end, CHORD_TOLERANCE), false] : null;
  }
  if (kind === "circle") {
    const center = pair(find(node, "center"));
    const end = pair(find(node, "end"));
    if (!center || !end) return null;
    const radius = hypot(end[0] - center[0], end[1] - center[1]);
    return [circle(center, radius, greater(CIRCLE_SEGMENTS, chords(radius, 2 * Math.PI, CHORD_TOLERANCE))), true];
  }
  if (kind === "rect") {
    const start = pair(find(node, "start"));
    const end = pair(find(node, "end"));
    if (!start || !end) return null;
    return [[start, [end[0], start[1]], end, [start[0], end[1]]], true];
  }
  if (kind === "poly") {
    const points = pointsOf(find(node, "pts"), CHORD_TOLERANCE);
    return points.length ? [points, true] : null;
  }
  if (kind === "curve") {
    const points = pointsOf(find(node, "pts"));
    return points.length ? [bezierPoints(points), false] : null;
  }
  return null;
}

/** A graphic's pen: its `(stroke (width ..))`, an older board's `(width ..)`. */
export function strokeWidth(node) {
  const stroke = find(node, "stroke");
  if (stroke !== null) return number(value(stroke, "width"), 0);
  return number(value(node, "width"), 0);
}

/** Whether a closed graphic is filled: `(fill yes)`, `(fill solid)`, KiCad 6's `(fill (type solid))`. */
export function filled(node) {
  const fill = find(node, "fill");
  if (fill === null || fill.length < 2) return false;
  let said;
  if (Array.isArray(fill[1])) { // KiCad 6: (fill (type solid))
    const type = find(fill, "type");
    said = type === null || type.length < 2 ? "None" : str(type, 1);
  } else {
    said = str(fill, 1);
  }
  return said === "yes" || said === "solid";
}
