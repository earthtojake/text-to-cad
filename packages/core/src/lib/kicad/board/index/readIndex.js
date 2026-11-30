/**
 * A saved board read into its index, in KiCad's frame: its parts (footprints, their fields, outlines and 3D
 * models), pads, tracks, vias, pours and rule areas, unplated holes, `Edge.Cuts` outline, nets, texts, dimensions and
 * stack-up. A port of the engine's `board_index` (`read_stackup`, `_xyz`, `_read_model`, `_counted`, `_outline`,
 * `_read_footprint`, `zone_outline`, `_read_zone`, `read_index`), function for function, with `graphics=False` (the
 * plot names each graphic itself, so the index holds none).
 *
 * Pure: no DOM, no Node.
 */
import { pyMax, pyMod, sortedBy, strip } from "../../builtins.js";
import { area, arcPoints, box, hull } from "../../geometry.js";
import { natural, netclassOf, projectNetclasses, unescapeNetName } from "../../naming.js";
import { Sym, find, findAll, head, isInt, isText, number, pair, value } from "../../sexpr.js";
import { greater, isNum, lesser, str, unique } from "../atoms.js";
import { BoardIndex } from "./boardIndex.js";
import { readPad } from "./pads.js";
import {
  COPPER, FootprintFrame, canonicalCopper, copperLayers, expandCopper, footprintProperty, hidden, itemId, itemLayers,
  layerOf, locked, netOf, netTable, sheetName, viaType,
} from "./read.js";
import { GRAPHICS, chain, closed, graphic, pointsOf } from "./shapes.js";
import { Named, footprintText, readDimension, textItem } from "./texts.js";

// A stack-up's text: a Sym or a string with something in it, else null.
function textOf(node, name) {
  const child = find(node, name);
  if (child === null || child.length < 2 || !isText(child, 1)) return null;
  const said = str(child, 1);
  return strip(said) ? said : null;
}

/** The board's `(setup (stackup ...))` (`{ layers, finish }`), or null for a board that saved none. */
export function readStackup(tree) {
  const node = find(find(tree, "setup") ?? [], "stackup");
  if (node === null) return null;
  const layers = [];
  for (const entry of findAll(node, "layer")) {
    if (entry.length < 2 || !isText(entry, 1)) continue;
    const thickness = value(entry, "thickness");
    layers.push({
      name: str(entry, 1), type: textOf(entry, "type"), color: textOf(entry, "color"),
      thickness: isNum(thickness) ? thickness : null, material: textOf(entry, "material"),
    });
  }
  return { layers, finish: textOf(node, "copper_finish") };
}

/** A model's `(name (xyz x y z))`; null when it has none. */
function xyz(node, name) {
  const found = find(node, name);
  const triple = found !== null ? find(found, "xyz") : null;
  if (triple === null) return null;
  const values = [...triple.slice(1, 4), 0, 0, 0];
  return [number(values[0]), number(values[1]), number(values[2])];
}

/** One `(model ...)` of a footprint: its name and its placement in the footprint's frame; null for none. */
export function readModel(node) {
  if (node.length < 2 || !isText(node, 1) || !strip(str(node, 1))) return null;
  let offset = xyz(node, "offset");
  if (offset === null) {
    const inches = xyz(node, "at"); // KiCad 5 wrote the offset as (at (xyz ..)), in inches
    offset = inches !== null ? [inches[0] * 25.4, inches[1] * 25.4, inches[2] * 25.4] : [0, 0, 0];
  }
  const hide = find(node, "hide");
  const isHidden = node.slice(2).some((item) => item instanceof Sym && item.name === "hide")
    || (hide !== null && (hide.length < 2 || str(hide, 1) !== "no"));
  const opacity = number(value(node, "opacity"), 1);
  return { name: str(node, 1), offset, scale: xyz(node, "scale") ?? [1, 1, 1], rotate: xyz(node, "rotate") ?? [0, 0, 0],
    hidden: isHidden, opacity: lesser(greater(opacity, 0), 1) };
}

/** `pads`, each knowing how many of them share its number. */
function counted(pads) {
  const counts = new Map();
  for (const pad of pads) counts.set(pad.number, (counts.get(pad.number) ?? 0) + 1);
  return pads.map((pad) => (counts.get(pad.number) > 1 ? { ...pad, shared: counts.get(pad.number) } : pad));
}

/** A courtyard's outline: its largest closed loop, else the hull of what it draws. */
function outlineOf(items) {
  if (!items.length) return [];
  const loops = items.filter(([, isClosed]) => isClosed).map(([points]) => points);
  for (const line of chain(items.filter(([, isClosed]) => !isClosed).map(([points]) => points))) {
    if (closed(line)) loops.push(line.slice(0, -1));
  }
  if (loops.length) return [...pyMax(loops, (loop) => Math.abs(area(loop)))];
  return hull(items.flatMap(([points]) => points));
}

/**
 * A footprint: `[part, holes, edges]`, its unplated holes and its Edge.Cuts pieces; its zones, texts and
 * dimensions go to `named`, under the footprint's uuid.
 */
function readFootprint(node, table, copper, named) {
  const frame = new FootprintFrame(node);
  const owner = itemId(node);
  const bottom = layerOf(node) === "B.Cu";
  const ref = footprintProperty(node, "Reference") || "";
  const valueText = footprintProperty(node, "Value") || "";
  const fields = new Map();
  const shown = new Map();
  for (const item of findAll(node, "property")) {
    if (item.length >= 3 && !(isText(item, 1) && ["Reference", "Value"].includes(str(item, 1))) && str(item, 2)) {
      fields.set(str(item, 1), str(item, 2));
    }
    if (item.length >= 3) shown.set(str(item, 1), str(item, 2));
  }
  const attr = find(node, "attr");
  const flags = attr === null ? [] : attr.slice(1).map((_flag, index) => str(attr, index + 1));
  const dnp = attr !== null && flags.includes("dnp");
  const inBom = attr === null || !flags.some((flag) => flag === "exclude_from_bom" || flag === "board_only");
  const pads = [];
  const holes = [];
  const edges = [];
  const courtyard = { "F.CrtYd": [], "B.CrtYd": [] };
  const fab = [];
  for (const child of node.slice(2)) {
    const name = head(child);
    if (name === null) continue;
    if (name === "pad") {
      const [pad, hole] = readPad(child, frame, ref, table);
      if (pad !== null) pads.push(pad);
      if (hole !== null) holes.push(hole);
      continue;
    }
    if (name === "zone") {
      named.add("zone", readZone(child, table, copper, frame.zonesPlaced ? frame : null), owner);
      continue;
    }
    if (name === "property" || name === "fp_text") {
      named.add("text", [footprintText(child, frame, ref, valueText, shown)], owner);
      continue;
    }
    if (name === "dimension" || name === "gr_dimension") {
      named.add("dimension", [readDimension(child, ref || null)], owner); // stored in the board's frame
      continue;
    }
    if (!name.startsWith("fp_") || !GRAPHICS.includes(name.slice(name.indexOf("_") + 1))) continue;
    const drawn = graphic(child);
    if (drawn === null) continue;
    const points = drawn[0].map((point) => frame.place(point));
    const layer = layerOf(child);
    if (layer === "F.CrtYd" || layer === "B.CrtYd") courtyard[layer].push([points, drawn[1]]);
    else if (layer === "F.Fab" || layer === "B.Fab") fab.push(...points);
    else if (layer === "Edge.Cuts") edges.push(drawn[1] ? [...points, points[0]] : points);
  }
  const sides = bottom ? ["B.CrtYd", "F.CrtYd"] : ["F.CrtYd", "B.CrtYd"];
  let outline = outlineOf(courtyard[sides[0]]);
  if (!outline.length) outline = outlineOf(courtyard[sides[1]]);
  if (!outline.length) {
    const drawn = [...pads.flatMap((pad) => pad.polygon), ...fab];
    for (const hole of holes) {
      const reach = hole.diameter / 2;
      drawn.push([hole.at[0] - reach, hole.at[1] - reach], [hole.at[0] + reach, hole.at[1] + reach]);
    }
    outline = box(drawn);
  }
  const part = {
    ref,
    value: valueText,
    footprint: node.length > 1 && isText(node, 1) ? str(node, 1) : "",
    side: bottom ? "bottom" : "top",
    at: [frame.x, frame.y],
    rotation: pyMod(frame.angle, 360),
    fields,
    dnp,
    outline,
    pads: counted(pads),
    inBom,
    locked: locked(node),
    sheet: sheetName(node),
    models: findAll(node, "model").map(readModel).filter((model) => model !== null),
  };
  return [part, holes, edges];
}

/**
 * A zone's outline on the board: as written, or placed through `frame`, its footprint's, when the footprint holds
 * it in its own frame; an arc in it sampled as `pointsOf` samples it.
 */
export function zoneOutline(node, frame = null, tolerance = null) {
  const outline = pointsOf(find(find(node, "polygon") ?? [], "pts"), tolerance);
  return frame !== null ? outline.map((point) => frame.place(point)) : outline;
}

// A zone's `(name ..)`: text with something in it, else null.
function zoneName(node) {
  const child = find(node, "name");
  return child !== null && child.length >= 2 && isText(child, 1) && str(child, 1) ? str(child, 1) : null;
}

function readZone(node, table, copper, frame = null) {
  const rule = find(node, "keepout") !== null;
  let layers = expandCopper(itemLayers(node), copper);
  if (rule) {
    // A rule area keeps out of its copper and of the other layers it names, as the plot draws it.
    layers = unique([...layers, ...itemLayers(node).filter((layer) => !COPPER.test(layer) && !layer.includes("*") && !layer.includes("&"))]);
    const outline = zoneOutline(node, frame);
    return layers.map((layer) => ({ net: null, layer, outline, fills: [], id: itemId(node), name: zoneName(node), priority: 0, layers,
      locked: locked(node), rule: true }));
  }
  if (!layers.length) return [];
  const outline = zoneOutline(node, frame);
  const fills = new Map();
  for (const filled of findAll(node, "filled_polygon")) {
    const layer = layerOf(filled) ?? layers[0];
    if (!fills.has(layer)) fills.set(layer, []);
    fills.get(layer).push(pointsOf(find(filled, "pts")));
  }
  const net = netOf(node, table);
  const priority = find(node, "priority");
  return layers.map((layer) => ({
    net, layer, outline, fills: fills.get(layer) ?? [], id: itemId(node), name: zoneName(node),
    priority: priority !== null && priority.length >= 2 && isInt(priority, 1) ? priority[1] : 0,
    layers, locked: locked(node), rule: false,
  }));
}

/**
 * The board's tree (parsed; its copper under KiCad's names, `canonicalCopper`) as an index in KiCad's frame;
 * `project` is the `.kicad_pro`'s text (null for none), read for the nets' classes.
 */
export function readIndex(tree, { project = null } = {}) {
  if (head(tree) !== "kicad_pcb") throw new Error("not a KiCad board: a .kicad_pcb starts with (kicad_pcb ...)");
  tree = canonicalCopper(tree);
  const table = netTable(tree);
  const copper = copperLayers(tree);
  const parts = [];
  const holes = [];
  const edges = [];
  const tracks = [];
  const vias = [];
  const named = new Named();
  for (const node of tree.slice(1)) {
    const name = head(node);
    if (name === "footprint" || name === "module") { // a KiCad 5 board's footprints are modules
      const [part, partHoles, partEdges] = readFootprint(node, table, copper, named);
      parts.push(part);
      holes.push(...partHoles);
      edges.push(...partEdges);
    } else if (name === "segment" || name === "arc") {
      let points;
      if (name === "segment") points = [pair(find(node, "start")), pair(find(node, "end"))];
      else points = arcPoints(...["start", "mid", "end"].map((key) => pair(find(node, key))));
      if (points.includes(null)) continue;
      tracks.push({ net: netOf(node, table), layer: layerOf(node) || "", width: number(value(node, "width")), points, arc: name === "arc",
        id: itemId(node), locked: locked(node) });
    } else if (name === "via") {
      const at = pair(find(node, "at"));
      if (at === null) continue;
      const layers = itemLayers(node);
      vias.push({ net: netOf(node, table), at, diameter: number(value(node, "size")), drill: number(value(node, "drill")),
        layers: layers.length ? layers : ["F.Cu", "B.Cu"], id: itemId(node), type: viaType(node), locked: locked(node) });
    } else if (name === "zone") {
      named.add("zone", readZone(node, table, copper));
    } else if (name === "gr_text") {
      const layer = layerOf(node);
      const at = find(node, "at");
      if (node.length > 1 && isText(node, 1) && !hidden(node) && layer && at !== null) {
        named.add("text", [textItem(str(node, 1), layer, pair(at, [0, 0]), at.length > 3 ? number(at[3]) : 0, node, null)]);
      }
    } else if (name === "dimension" || name === "gr_dimension") {
      named.add("dimension", [readDimension(node, null)]);
    } else if (name !== null && name.startsWith("gr_") && GRAPHICS.includes(name.slice(3))) {
      const drawn = graphic(node);
      if (drawn === null || layerOf(node) === null) continue;
      if (layerOf(node) === "Edge.Cuts") edges.push(drawn[1] ? [...drawn[0], drawn[0][0]] : drawn[0]);
    }
  }
  const zones = named.named("zone").filter((zone) => !zone.rule);
  const ruleAreas = named.named("zone").filter((zone) => zone.rule);
  const names = new Set([
    ...parts.flatMap((part) => part.pads.map((pad) => pad.net)), ...tracks.map((track) => track.net), ...vias.map((via) => via.net),
    ...zones.map((zone) => zone.net), ...[...table.values()].map((netName) => unescapeNetName(netName)),
  ]);
  const [assigned, patterns] = projectNetclasses(project);
  const nets = sortedBy([...names].filter((netName) => netName), natural).map((netName) => [netName, netclassOf(netName, assigned, patterns)]);
  const declared = (find(tree, "layers") ?? []).slice(1).filter((entry) => Array.isArray(entry) && entry.length >= 2).map((entry) => str(entry, 1));
  return new BoardIndex({
    parts: sortedBy(parts, (part) => natural(part.ref)),
    tracks,
    vias,
    zones,
    holes,
    outline: chain(edges),
    nets,
    origin: [0, 0],
    texts: named.named("text"),
    dimensions: named.named("dimension"),
    layers: declared,
    ruleAreas,
    stackup: readStackup(tree),
  });
}
