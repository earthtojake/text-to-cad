/**
 * The rules the plot draws copper by: which layers a pad or via keeps its copper on, where tracks end, a net's
 * class's clearance and via drills, and a zone's border hatch. A port of the engine's `plot` (`_unused_layers`,
 * `_Ends`, `_flashed`, `_NetClasses`, `_hatch`), function for function.
 *
 * Pure: no DOM, no Node.
 */
import { SPACE, hypot, sortedBy, truthy } from "../builtins.js";
import { box, inside, polygonDistance } from "../geometry.js";
import { netclassOf, projectNetclasses } from "../naming.js";
import { find, findAll, head, isText, number, pair, value } from "../sexpr.js";
import { greater, lesser, str } from "./atoms.js";
import { layerOf, netOf } from "./index/read.js";
import { flag } from "./sheet.js";

// The drill KiCad gives a via that names none: its net class's, else KiCad's own default (netclass.cpp).
export const VIA_DRILL = 0.3;
export const MICROVIA_DRILL = 0.1;

/**
 * How a pad or via keeps its copper on layers nothing connects to (KiCad's unconnected layer mode: `all`, `ends`,
 * `connected+ends` or `connected`), and the layers a zone connects it on (`zone_layer_connections`).
 */
export function unusedLayers(node) {
  const connections = find(node, "zone_layer_connections");
  const zones = (connections ?? []).slice(1).flatMap((_atom, index) => (isText(connections, index + 1) ? [str(connections, index + 1)] : []));
  if (flag(node, "start_end_only")) return ["ends", zones];
  if (!flag(node, "remove_unused_layers")) return ["all", zones];
  return [flag(node, "keep_end_layers") ? "connected+ends" : "connected", zones];
}

// Whether every cell from these sides on is a whole number a double holds, so a walk of `+ 1` steps meets each.
const exact = (...sides) => sides.every((side) => Math.abs(side) < 2 ** 52);

/**
 * Where each track and arc ends, by copper layer: what keeps a pad's or via's copper on a layer whose unused copper
 * is removed (KiCad's `FlashLayer`: connected there by a track).
 */
export class Ends {
  static CELL = 2;

  constructor(tree, table) {
    this.cells = new Map();
    for (const node of tree.slice(1)) {
      const name = head(node);
      if (name !== "segment" && name !== "arc") continue;
      const layer = layerOf(node);
      if (layer === null) continue;
      const net = netOf(node, table);
      const half = number(value(node, "width"), 0) / 2;
      for (const key of ["start", "end"]) {
        const point = pair(find(node, key));
        if (point !== null) {
          const [cx, cy] = [Ends.cell(point[0]), Ends.cell(point[1])];
          const cell = Ends.key(layer, cx, cy);
          let found = this.cells.get(cell);
          if (!found) this.cells.set(cell, (found = Object.assign([], { layer, cx, cy })));
          found.push([point[0], point[1], half, net]);
        }
      }
    }
  }

  // Python's `math.floor(value / CELL)`, which refuses infinity (OverflowError) and NaN (ValueError): a RangeError.
  static cell(value) {
    const cell = Math.floor(value / Ends.CELL);
    if (!Number.isFinite(cell)) throw new RangeError(`a track's end or a pad reaches ${value}: not a place on a board`);
    return cell;
  }

  static key(layer, cx, cy) {
    return `${layer}\u0000${cx},${cy}`;
  }

  /**
   * The ends filed in the cells about a box, one cell more each way, as the engine's walk over exact integers
   * finds them. A box over more cells than are filed, or out past 2^52 cells (where a double's `x + 1` is `x`),
   * reads the filed cells instead, in their own order: what is near is asked only whether any end is.
   */
  * near(layer, x0, y0, x1, y1) {
    const [left, top, right, bottom] = [Ends.cell(x0) - 1, Ends.cell(y0) - 1, Ends.cell(x1) + 1, Ends.cell(y1) + 1];
    const across = right - left + 1;
    const down = bottom - top + 1;
    if (across <= 0 || down <= 0) return;
    if (across * down > this.cells.size || !exact(left, top, right, bottom)) {
      for (const found of this.cells.values()) {
        if (found.layer === layer && found.cx >= left && found.cx <= right && found.cy >= top && found.cy <= bottom) yield* found;
      }
      return;
    }
    for (let x = 0; x < across; x += 1) {
      for (let y = 0; y < down; y += 1) yield* this.cells.get(Ends.key(layer, left + x, top + y)) ?? [];
    }
  }

  disc(layer, at, radius, net) {
    for (const [x, y, half, other] of this.near(layer, at[0] - radius, at[1] - radius, at[0] + radius, at[1] + radius)) {
      if (other === net && hypot(x - at[0], y - at[1]) <= radius + half) return true;
    }
    return false;
  }

  polygon(layer, polygon, net) {
    const corners = box(polygon);
    for (const [x, y, half, other] of this.near(layer, corners[0][0], corners[0][1], corners[2][0], corners[2][1])) {
      if (other === net && (inside([x, y], polygon) || polygonDistance([x, y], polygon) <= half)) return true;
    }
    return false;
  }
}

/** The copper layers a pad or via keeps its copper on: all, its end layers, and those a zone or track joins it on. */
export function flashed(mode, zones, layers, ends, joined) {
  if (mode === "all") return [...layers];
  return layers.filter((layer) => (mode !== "connected" && ends.includes(layer)) || (mode !== "ends" && (zones.includes(layer) || joined(layer))));
}

const DIGITS = "\\d(?:_?\\d)*";
const FLOAT = new RegExp(`^[${SPACE}]*([+-]?(?:(?:${DIGITS}(?:\\.(?:${DIGITS})?)?|\\.${DIGITS})(?:e[+-]?${DIGITS})?|inf(?:inity)?|nan))[${SPACE}]*$`, "i");

// Python's float() of what a project's JSON holds: a number, a boolean, or text that spells one; else a ValueError or
// TypeError (which ends the reading of the classes, as the engine's try does).
function pyFloat(item) {
  if (typeof item === "number") return item;
  if (typeof item === "boolean") return item ? 1 : 0;
  if (typeof item === "string") {
    const match = FLOAT.exec(item);
    if (!match) throw new RangeError(`could not convert string to float: ${JSON.stringify(item)}`);
    const spelt = match[1].replaceAll("_", "").toLowerCase();
    if (spelt.endsWith("inf") || spelt.endsWith("infinity")) return spelt.startsWith("-") ? -Infinity : Infinity;
    if (spelt.endsWith("nan")) return NaN;
    return Number(spelt);
  }
  throw new TypeError(`float() argument must be a string or a real number, not ${item === null ? "None" : typeof item}`);
}

// Python's `str()` of a JSON value a class's name is (a whole number taken for an int: JSON.parse cannot tell `1.0`).
function jsonStr(item) {
  if (typeof item === "string") return item;
  if (typeof item === "boolean") return item ? "True" : "False";
  if (typeof item === "number") return String(item);
  return JSON.stringify(item);
}

// Python's `mapping.get(key)` on a JSON object: an AttributeError on anything else (here a TypeError).
function get(mapping, key) {
  if (mapping === null || typeof mapping !== "object" || Array.isArray(mapping)) throw new TypeError(`${key} of a non-object`);
  return Object.hasOwn(mapping, key) ? mapping[key] : null;
}

const isObject = (item) => item !== null && typeof item === "object" && !Array.isArray(item);

// Python's `for item in value` over what JSON holds: an object's keys, a string's characters; a TypeError else.
function iterate(item) {
  if (Array.isArray(item)) return item;
  if (typeof item === "string") return [...item];
  if (isObject(item)) return Object.keys(item);
  throw new TypeError("not iterable");
}

/**
 * A net's class's numbers the picture needs: its clearance (a pad's clearance outline) and its via drills (for a
 * via that names none), from a KiCad 5 board's own `(net_class ...)` list or the project's `net_settings`, else
 * KiCad's defaults. `project` is the `.kicad_pro`'s text, null for none.
 */
export class NetClasses {
  static DEFAULT = [0.2, VIA_DRILL, MICROVIA_DRILL]; // clearance, via drill, microvia drill (netclass.cpp)

  constructor(tree, project) {
    this.classes = new Map();
    this.members = new Map();
    for (const entry of findAll(tree, "net_class")) {
      if (entry.length < 2) continue;
      const name = str(entry, 1);
      this.classes.set(name, ["clearance", "via_drill", "uvia_drill"].map((key, index) => number(value(entry, key), NetClasses.DEFAULT[index])));
      for (const net of findAll(entry, "add_net")) {
        if (net.length > 1) this.members.set(str(net, 1), name);
      }
    }
    [this.assigned, this.patterns] = projectNetclasses(project);
    if (project !== null && project !== undefined) {
      try {
        const settings = get(JSON.parse(project), "net_settings");
        const classes = truthy(settings) ? settings : {};
        const listed = get(classes, "classes");
        for (const entry of iterate(truthy(listed) ? listed : [])) {
          if (isObject(entry) && truthy(get(entry, "name"))) {
            const name = jsonStr(get(entry, "name"));
            const numbers = ["clearance", "via_drill", "microvia_drill"].map((key, index) => pyFloat(get(entry, key) !== null ? get(entry, key) : NetClasses.DEFAULT[index]));
            if (!this.classes.has(name)) this.classes.set(name, numbers);
          }
        }
      } catch {
        // the engine's (OSError, ValueError, AttributeError, TypeError): the classes read so far stand
      }
    }
  }

  of(net) {
    const member = this.members.get(net || "");
    const name = member || (net ? netclassOf(net, this.assigned, this.patterns) : "Default");
    return this.classes.get(name) ?? this.classes.get("Default") ?? NetClasses.DEFAULT;
  }

  clearance(net) {
    return this.of(net)[0];
  }

  viaDrill(net, micro) {
    return this.of(net)[micro ? 2 : 1];
  }
}

/**
 * The most hatch lines one edge of a zone crosses: a zone a KiCad board can hold (under 2.2 m across, its hatch
 * every 0.1 mm or more) crosses under 50,000; past this, or where a line's number is past what a double counts
 * one by one (2^52), the zone is refused, a RangeError, where the engine would take minutes and gigabytes over
 * it, or never finish.
 */
export const MAX_HATCH = 2 ** 20;

// The first and last line an edge crosses, as the engine's math.ceil and math.floor give them: they refuse
// infinity (OverflowError) and NaN (ValueError).
function hatchSteps(first, last, start) {
  if (!(Number.isFinite(first) && Number.isFinite(last))) throw new RangeError(`a zone's hatch reaches ${first} to ${last}: not a place on a board`);
  if (start <= last && (last - start >= MAX_HATCH || Math.abs(last) >= 2 ** 52)) {
    throw new RangeError(`a zone's edge crosses hatch lines ${start} to ${last}, over ${MAX_HATCH}: not a zone on a board`);
  }
}

/**
 * A zone's border hatch, as KiCad's `SHAPE_POLY_SET::GenerateHatchLines` lays it: lines of `slope` every `spacing`
 * (in their intercept) across the outline, each cut to the outline, or only its two ends `length` long (measured
 * along x) for an edge hatch; as point pairs.
 */
export function hatch(outline, spacing, length, slope) {
  if (outline.length < 3 || spacing <= 0) return [];
  const xs = outline.map((p) => p[0]);
  const ys = outline.map((p) => p[1]);
  const minX = xs.reduce(lesser);
  const maxX = xs.reduce(greater);
  const minY = ys.reduce(lesser);
  const maxY = ys.reduce(greater);
  let top;
  let low;
  if (slope > 0) {
    top = maxY - slope * minX;
    low = minY - slope * maxX;
  } else {
    top = maxY - slope * maxX;
    low = minY - slope * minX;
  }
  low = Math.trunc(low / spacing) * spacing;
  // Each edge crosses the lines whose intercept lies between its ends': filed by line, not walked per line.
  const lines = new Map();
  outline.forEach(([ax, ay], index) => {
    const [bx, by] = outline[(index + 1) % outline.length];
    const ia = ay - slope * ax;
    const ib = by - slope * bx;
    const first = Math.ceil((lesser(ia, ib) - low) / spacing);
    const last = Math.floor((greater(ia, ib) - low) / spacing);
    const start = greater(first, 0);
    hatchSteps(first, last, start);
    for (let step = start; step < last + 1; step += 1) {
      const a = low + step * spacing;
      if (a >= top) break;
      let x;
      if (ax === bx) {
        x = ax;
      } else {
        const m = (by - ay) / (bx - ax);
        if (Math.abs(m - slope) < 1e-12) continue;
        x = (ay - m * ax - a) / (slope - m);
      }
      const y = slope * x + a;
      if (minX - 1e-9 <= x && x <= maxX + 1e-9 && minY - 1e-9 <= y && y <= maxY + 1e-9) {
        let found = lines.get(step);
        if (!found) lines.set(step, (found = []));
        found.push([x, y]);
      }
    }
  });
  const out = [];
  for (const step of [...lines.keys()].sort((a, b) => a - b)) {
    const crossings = sortedBy(lines.get(step), (point) => -point[0]);
    for (let index = 0; index + 1 < crossings.length; index += 1) {
      const p1 = crossings[index];
      const p2 = crossings[index + 1];
      if (Math.abs(p1[0] - p2[0]) < 1e-9 && Math.abs(p1[1] - p2[1]) < 1e-9) continue;
      if (!inside([(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2], outline)) continue;
      const dx = p2[0] - p1[0];
      if (length < 0 || Math.abs(dx) < 2 * length) {
        out.push(p1, p2);
      } else {
        const run = (p2[1] - p1[1]) / dx;
        const stepX = dx > 0 ? length : -length;
        out.push(p1, [p1[0] + stepX, p1[1] + stepX * run], p2, [p2[0] - stepX, p2[1] - stepX * run]);
      }
    }
  }
  return out;
}
