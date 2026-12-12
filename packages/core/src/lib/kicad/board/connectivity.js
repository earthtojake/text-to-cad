/**
 * Which copper touches which: a board's connectivity, and the ratsnest of what is still apart. A port of the
 * engine's `connectivity` (`Copper`, `touches`, `_Groups`, `_candidate_pairs`, `_clusters`, `_anchors`, `_nearest`,
 * `ratsnest`), function for function: two pieces of copper on one net are joined when they share a layer and their
 * shapes meet; the pieces that remain apart and hold a pad are joined by their shortest tree between nearest pads.
 *
 * Pure: no DOM, no Node.
 */
import { compareText, dist, pyMax, pyMin } from "../builtins.js";
import { inside, polygonDistance, polygonsOverlap, segmentDistance, segmentsDistance } from "../geometry.js";

// The grid's cell, millimetres: a few pads wide, so a pad meets its neighbours and little else.
const CELL = 2;

function boxOf(points, reach) {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  return [pyMin(xs) - reach, pyMin(ys) - reach, pyMax(xs) + reach, pyMax(ys) + reach];
}

/**
 * One piece of copper on a net: a polygon (a pad, a pour's fill), a segment of a width (a track) or a disc (a via),
 * on `layers` (a Set). `anchors` are where a ratsnest line may end on it.
 */
export class Copper {
  constructor(net, layers, shape, points, width = 0, anchors = [], pad = false, box = [0, 0, 0, 0]) {
    Object.assign(this, { net, layers, shape, points, width, anchors, pad, box });
  }

  static polygon(net, layers, points, { anchor = null, pad = false } = {}) {
    const pts = [...points];
    return new Copper(net, new Set(layers), "polygon", pts, 0, anchor ? [anchor] : [], pad, boxOf(pts, 0));
  }

  static segment(net, layer, start, end, width) {
    return new Copper(net, new Set([layer]), "segment", [start, end], width, [start, end], false, boxOf([start, end], width / 2));
  }

  static disc(net, layers, centre, diameter) {
    return new Copper(net, new Set(layers), "disc", [centre], diameter, [centre], false, boxOf([centre], diameter / 2));
  }
}

function boxesMeet(a, b) {
  return a.box[0] <= b.box[2] && b.box[0] <= a.box[2] && a.box[1] <= b.box[3] && b.box[1] <= a.box[3];
}

/** How far the segment `a`-`b` is from `polygon`: 0 when it enters or crosses it. */
function segmentPolygonDistance(a, b, polygon) {
  if (inside(a, polygon) || inside(b, polygon)) return 0;
  return pyMin(polygon.map((p, index) => segmentsDistance(a, b, p, polygon[(index + 1) % polygon.length])));
}

/** Whether two polygons overlap, the cheap tests first: a pour is almost always found holding the pad's anchor. */
function polygonsTouch(a, b) {
  const [small, large] = a.points.length <= b.points.length ? [a, b] : [b, a];
  if (small.anchors.some((anchor) => inside(anchor, large.points))) return true;
  const [left, top, right, bottom] = small.box;
  for (const vertex of large.points) {
    if (left <= vertex[0] && vertex[0] <= right && top <= vertex[1] && vertex[1] <= bottom && inside(vertex, small.points)) return true;
  }
  return polygonsOverlap(small.points, large.points);
}

const sharesLayer = (a, b) => {
  for (const layer of a.layers) if (b.layers.has(layer)) return true;
  return false;
};

/** Whether two pieces of copper are joined: they share a layer and their shapes meet. */
export function touches(a, b) {
  if (!sharesLayer(a, b) || !boxesMeet(a, b)) return false;
  const [first, second] = compareText(b.shape, a.shape) < 0 ? [b, a] : [a, b]; // disc < polygon < segment
  if (first.shape === "disc") {
    const centre = first.points[0];
    const reach = first.width / 2;
    if (second.shape === "disc") return dist(centre, second.points[0]) <= reach + second.width / 2;
    if (second.shape === "polygon") return polygonDistance(centre, second.points) <= reach;
    return segmentDistance(centre, ...second.points) <= reach + second.width / 2;
  }
  if (first.shape === "polygon") {
    if (second.shape === "polygon") return polygonsTouch(first, second);
    return segmentPolygonDistance(...second.points, first.points) <= second.width / 2;
  }
  return segmentsDistance(...first.points, ...second.points) <= (first.width + second.width) / 2;
}

class Groups {
  constructor(count) {
    this.parent = Array.from({ length: count }, (_, index) => index);
  }

  find(index) {
    while (this.parent[index] !== index) {
      this.parent[index] = this.parent[this.parent[index]];
      index = this.parent[index];
    }
    return index;
  }

  join(a, b) {
    a = this.find(a);
    b = this.find(b);
    if (a !== b) this.parent[Math.max(a, b)] = Math.min(a, b);
  }
}

// A box over more cells than this is not filed in the grid: it is paired with every item whose cells meet its own,
// the pairs the grid would give it (a ratsnest's clusters do not depend on the order pairs come in).
const WIDE = 1 << 18;

/**
 * The grid cells an item's box spans, `[left, top, right, bottom]`: Python's `math.floor` of each side, which
 * refuses infinity (OverflowError) and NaN (ValueError), here a RangeError.
 */
function cellsOf(item) {
  const span = item.box.map((value) => Math.floor(value / CELL));
  if (!span.every(Number.isFinite)) throw new RangeError(`a piece of copper reaches ${item.box.join(", ")}: not a place on a board`);
  return span;
}

/**
 * Pairs of items whose boxes share a grid cell, each pair once, in the engine's order. A box over `WIDE` cells,
 * or out where a double's `x + 1` is `x` (past 2^52 cells), is paired by where its cells meet another's: a huge or
 * a far piece of copper costs neither every cell nor forever.
 */
function* candidatePairs(items) {
  const cells = new Map();
  const spans = items.map(cellsOf);
  const wide = [];
  spans.forEach(([left, top, right, bottom], index) => {
    const across = right - left + 1;
    const down = bottom - top + 1;
    if (across * down > WIDE || ![left, top, right, bottom].every((side) => Math.abs(side) < 2 ** 52)) {
      wide.push(index);
      return;
    }
    for (let x = 0; x < across; x += 1) {
      for (let y = 0; y < down; y += 1) {
        const key = `${left + x},${top + y}`;
        let members = cells.get(key);
        if (!members) cells.set(key, (members = []));
        if (members.at(-1) !== index) members.push(index);
      }
    }
  });
  const seen = new Set();
  const count = items.length;
  const once = (a, b) => {
    const key = a < b ? a * count + b : b * count + a;
    if (a === b || seen.has(key)) return false;
    seen.add(key);
    return true;
  };
  for (const members of cells.values()) {
    for (let position = 0; position < members.length; position += 1) {
      const a = members[position];
      for (let other = position + 1; other < members.length; other += 1) {
        const b = members[other];
        if (once(a, b)) yield a < b ? [a, b] : [b, a];
      }
    }
  }
  for (const a of wide) {
    const [left, top, right, bottom] = spans[a];
    for (let b = 0; b < count; b += 1) {
      const [l, t, r, d] = spans[b];
      if (l <= right && r >= left && t <= bottom && d >= top && once(a, b)) yield a < b ? [a, b] : [b, a];
    }
  }
}

function clusters(items) {
  const groups = new Groups(items.length);
  for (const [a, b] of candidatePairs(items)) {
    if (groups.find(a) !== groups.find(b) && touches(items[a], items[b])) groups.join(a, b);
  }
  const found = new Map();
  items.forEach((item, index) => {
    const root = groups.find(index);
    if (!found.has(root)) found.set(root, []);
    found.get(root).push(item);
  });
  return [...found.values()];
}

/** Where a line to this cluster ends: its pads' centres; none for a cluster without a pad. */
function anchorsOf(cluster) {
  return cluster.filter((item) => item.pad).flatMap((item) => item.anchors);
}

function nearest(a, b) {
  let best = [Infinity, a[0], b[0]];
  for (const p of a) {
    for (const q of b) {
      const distance = dist(p, q);
      if (distance < best[0]) best = [distance, p, q];
    }
  }
  return best;
}

/**
 * The lines joining each net's separate pieces of copper: the net's clusters, each a group of touching items with
 * a pad in it, joined by their shortest tree between nearest pads. `[[start, end], ...]`.
 */
export function ratsnest(items) {
  const byNet = new Map();
  for (const item of items) {
    if (!item.net) continue;
    if (!byNet.has(item.net)) byNet.set(item.net, []);
    byNet.get(item.net).push(item);
  }
  const lines = [];
  for (const net of [...byNet.keys()].sort(compareText)) {
    const found = clusters(byNet.get(net)).map(anchorsOf).filter((anchors) => anchors.length);
    if (found.length < 2) continue;
    // Prim's tree over the clusters, each step the nearest pair of anchors to the tree. The engine measures every
    // cluster apart against every one joined at each step, k^3 / 6 measures for k clusters (an unrouted net of a
    // thousand pads: minutes); each cluster apart here keeps its nearest to the tree so far, the first joined of
    // those as near, and meets only the one joined last: the same step, ties and all, from k^2 / 2 measures.
    const apart = found.slice(1).map((_cluster, index) => index + 1);
    const near = new Map(apart.map((index) => [index, nearest(found[0], found[index])]));
    while (apart.length) {
      let best = null;
      for (const index of apart) {
        const [distance, p, q] = near.get(index);
        if (best === null || distance < best[0]) best = [distance, p, q, index];
      }
      lines.push([best[1], best[2]]);
      apart.splice(apart.indexOf(best[3]), 1);
      for (const index of apart) {
        const measured = nearest(found[best[3]], found[index]);
        if (measured[0] < near.get(index)[0]) near.set(index, measured);
      }
    }
  }
  return lines;
}
