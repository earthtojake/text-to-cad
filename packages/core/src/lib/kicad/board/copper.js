/**
 * The builder's copper: pads (their copper, clearance, names, mask and paste), holes, tracks, vias and zones. A
 * port of the engine's `plot._Builder` (`pad`, `pad_names`, `_technical`, `hole`, `track`, `via`, `zone`), method
 * for method: `copperMethods` are `Builder`'s (`builder.js`), `this` the builder.
 *
 * Pure: no DOM, no Node.
 */
import { cosSin, arcPoints, box, hull, penOutlines, rotate, union } from "../geometry.js";
import { Sym, find, findAll, number, pair, value } from "../sexpr.js";
import { greater, isNum, lesser, str, unique, valueStr } from "./atoms.js";
import { Copper } from "./connectivity.js";
import { flashed, hatch, unusedLayers } from "./copperRules.js";
import { COPPER, expandCopper, itemLayers, layerOf, netOf } from "./index/read.js";
import { zoneOutline } from "./index/readIndex.js";
import { padPieces } from "./index/pads.js";
import { pointsOf } from "./index/shapes.js";
import { padLabels, viaLabels } from "./labels.js";
import { custom, num, scaled, slot } from "./sheet.js";

// A pour's drawn outline, and an unplated hole's own layer.
const HAIRLINE = 0;
// A plated hole's wall as KiCad paints it: 20 um of plating (ADVANCED_CFG's HoleWallThickness), drawn 1.5 times as
// thick (HoleWallPaintingMultiplier).
const HOLE_WALL = 0.020 * 1.5;

function pad(node, frame, ref, margins) {
  const kind = node.length > 2 ? str(node, 2) : "";
  const numberText = node.length > 1 ? str(node, 1) : "";
  const at = find(node, "at");
  const centre = frame.place(pair(at, [0, 0]));
  const angle = at !== null && at.length > 3 ? number(at[3]) : 0;
  const layers = itemLayers(node);
  const drill = find(node, "drill");
  const offset = drill !== null ? pair(find(drill, "offset"), [0, 0]) : [0, 0];
  const placed = (ring) => ring.map(([x, y]) => rotate(x + offset[0], y + offset[1], angle)).map(([dx, dy]) => [centre[0] + dx, centre[1] + dy]);

  // A custom pad is its anchor and primitives united: a piece or more, each with its holes.
  const pieces = padPieces(node).map(([outer, holes]) => [placed(outer), holes.map(placed)]);
  const shape = pieces[0][0];
  const everywhere = pieces.flatMap(([outer]) => outer);

  const each = (layer, outline = pieces, extra = {}) => {
    for (const [outer, holes] of outline) this.sheet.polygon(layer, outer, { ...(holes.length ? { holes } : {}), ...extra });
  };
  const size = pair(find(node, "size"), [0, 0]);
  const selector = ref && numberText ? `#${ref}.${numberText}` : null;
  const flags = {};
  if (selector) flags.ref = selector;
  const net = netOf(node, this.table);
  if (net) flags.net = net;
  const copper = expandCopper(layers, this.copper);
  const hole = this.hole(drill, centre, angle, kind, size);
  let opening;
  if (kind === "np_thru_hole") {
    opening = hole !== null ? hole : shape;
    // An unplated hole has copper only where its pad is larger than the hole (KiCad's FlashLayer).
    const sizes = (drill ?? []).slice(1).filter(isNum);
    const form = node.length > 3 ? str(node, 3) : "";
    if (sizes.length && !((form === "circle" || form === "oval") && offset[0] === 0 && offset[1] === 0 && sizes[0] >= Math.abs(size[0]) - 1e-9
      && (form === "circle" || sizes.at(-1) >= Math.abs(size[1]) - 1e-9))) {
      for (const layer of copper) each(layer, pieces, { tier: "pad", ...(selector ? { ref: selector } : {}) });
    }
  } else {
    opening = shape;
    const [mode, zones] = kind === "thru_hole" ? unusedLayers(node) : ["all", []];
    const flashedLayers = flashed(mode, zones, copper, ["F.Cu", "B.Cu"],
      (layer) => pieces.some(([outer]) => this.ends.polygon(layer, outer, net)));
    // KiCad outlines a pad's clearance on the layer being edited, the front copper: a hairline around the pad, its own
    // clearance (the pad's or its footprint's, else its net class's) out.
    const local = value(node, "clearance");
    const clearance = number(local, number(margins[3], this.classes.clearance(net)));
    const extra = {};
    if (flashedLayers.includes("F.Cu") && clearance > 0) {
      extra.clearance = num(clearance);
      if (custom(node)) {
        // Not convex: the outline that far out is the pad grown by its clearance, drawn as given; the pad's hull
        // grown, where it asks KiCad to keep its clearance from its hull (`(clearance convexhull)`).
        const options = find(node, "options");
        const rings = options !== null && valueStr(options, "clearance", "None") === "convexhull" ? [hull(everywhere)] : pieces.map(([outer]) => outer);
        extra.grown = union(rings.flatMap((ring) => [ring, ...penOutlines(ring, 2 * clearance, { closed: true, tolerance: 0.02 })]))
          .map(([outer]) => outer);
      }
    }
    for (const layer of flashedLayers) each(layer, pieces, { tier: "pad", ...flags, ...(layer === "F.Cu" ? extra : {}) });
    if (net) {
      const turned = rotate(offset[0], offset[1], angle);
      const anchor = [centre[0] + turned[0], centre[1] + turned[1]];
      for (const [outer] of pieces) this.sheet.copper.push(Copper.polygon(net, copper, outer, { anchor, pad: true }));
    }
    this.padNames(node, numberText, net, everywhere, size, copper, kind);
  }
  // Mask openings and paste, derived from the pad: KiCad's own margins, applied as one offset.
  const maskMargin = number(value(node, "solder_mask_margin"), number(margins[0], this.maskMargin));
  for (const layer of this.technical(layers, "Mask")) {
    each(layer, opening !== shape ? [[opening, []]] : pieces, { width: greater(0, 2 * maskMargin), ...flags });
  }
  if (kind !== "np_thru_hole") {
    const ratio = number(value(node, "solder_paste_margin_ratio"), number(margins[2], this.pasteRatio));
    let pasteMargin = number(value(node, "solder_paste_margin"), number(margins[1], this.pasteMargin));
    const smaller = lesser(Math.abs(size[0]), Math.abs(size[1]));
    pasteMargin += ratio * smaller;
    for (const layer of this.technical(layers, "Paste")) {
      if (pasteMargin < 0 && smaller > 0) {
        const factor = greater(0, 1 + 2 * pasteMargin / smaller);
        const shifted = rotate(offset[0], offset[1], angle); // shrunk about the shape's own centre
        const middle = [centre[0] + shifted[0], centre[1] + shifted[1]];
        each(layer, pieces.map(([outer, holes]) => [scaled(outer, middle, factor), holes.map((ring) => scaled(ring, middle, factor))]), flags);
      } else {
        each(layer, pieces, { width: 2 * pasteMargin, ...flags });
      }
    }
  }
}

/** A pad's number and net name: on its copper for a surface pad, over everything for one through the board. */
function padNames(node, numberText, net, shape, size, copper, kind) {
  if (!copper.length || shape.length < 3) return;
  const corners = box(shape);
  const form = node.length > 3 ? str(node, 3) : "";
  const labels = padLabels({
    number: numberText, net, pinType: valueStr(node, "pintype"), box: [corners[0][0], corners[0][1], corners[2][0], corners[2][1]], size,
    roundShape: form === "circle" || form === "oval", custom: form === "custom",
  });
  let layer;
  let tier;
  if (kind !== "thru_hole" && copper.length === 1 && (copper[0] === "F.Cu" || copper[0] === "B.Cu")) [layer, tier] = [copper[0], "label"];
  else [layer, tier] = ["names", "main"];
  for (const label of labels) this.sheet.label(layer, label, tier);
}

function technical(layers, suffix) {
  const out = [];
  for (const layer of layers) {
    if (layer === `*.${suffix}`) out.push(`F.${suffix}`, `B.${suffix}`);
    else if (layer === `F.${suffix}` || layer === `B.${suffix}`) out.push(layer);
  }
  return unique(out);
}

/**
 * A pad's hole on the `drills` layer: a circle, or a slot's outline, a plated one carrying its wall's width; answers
 * the outline of what was drilled (for the mask opening of an unplated hole), or null.
 */
function hole(drill, centre, angle, kind, size) {
  if (drill === null || (kind !== "thru_hole" && kind !== "np_thru_hole")) return null;
  const sizes = drill.slice(1).filter(isNum);
  if (!sizes.length) return null;
  // The hole is at the pad's own position: a drill offset moves the copper shape, never the hole.
  const at = centre;
  const plated = kind === "thru_hole";
  // KiCad keeps a hole's wall inside its pad: no wider than half the pad.
  const wall = plated ? lesser(lesser(HOLE_WALL, Math.abs(size[0]) / 2), Math.abs(size[1]) / 2) : 0;
  const mark = { hole: plated ? "pad" : "npth" };
  if (drill.slice(1).some((item) => item instanceof Sym && item.name === "oval") && sizes.length >= 2 && Math.abs(sizes[0] - sizes[1]) > 1e-9) {
    const outline = slot(sizes[0], sizes[1]).map(([px, py]) => rotate(px, py, angle)).map(([x, y]) => [at[0] + x, at[1] + y]);
    this.sheet.polygon("drills", outline, { width: wall, ...mark });
    return outline;
  }
  const radius = sizes[0] / 2;
  this.sheet.circle("drills", at, radius, { width: wall, ...mark });
  const steps = 24;
  const out = [];
  for (let k = 0; k < steps; k += 1) {
    const [cos, sin] = cosSin(2 * Math.PI * k / steps);
    out.push([at[0] + radius * cos, at[1] + radius * sin]);
  }
  return out;
}

// -- copper ---------------------------------------------------------------------------------------

function track(node) {
  const layer = layerOf(node);
  if (layer === null) return;
  let points;
  if (node[0].name === "segment") {
    points = [pair(find(node, "start")), pair(find(node, "end"))];
  } else {
    const ends = ["start", "mid", "end"].map((key) => pair(find(node, key)));
    if (ends.includes(null)) return;
    points = arcPoints(...ends);
  }
  if (points.includes(null)) return;
  const width = number(value(node, "width"), 0);
  const net = netOf(node, this.table);
  this.sheet.path(layer, points, width, net ? { net } : {});
  if (net) {
    for (let index = 0; index + 1 < points.length; index += 1) this.sheet.copper.push(Copper.segment(net, layer, points[index], points[index + 1], width));
  }
}

function via(node) {
  const at = pair(find(node, "at"));
  if (at === null) return;
  let kind = "through";
  for (const atom of node.slice(1)) {
    // KiCad 10 writes a buried via (inner layers only) apart from a blind one; KiCad 9's "blind" was both. The
    // payload's kinds are KiCad 9's, so a buried via is drawn and joined as a blind one.
    if (atom instanceof Sym && ["blind", "buried", "micro"].includes(atom.name)) kind = atom.name === "buried" ? "blind" : atom.name;
  }
  const size = number(value(node, "size"), 0);
  const net = netOf(node, this.table);
  const saved = number(value(node, "drill"), 0);
  const drill = saved !== 0 ? saved : this.classes.viaDrill(net, kind === "micro"); // `or`: NaN is true there, as here
  const spanned = itemLayers(node);
  const order = [...this.copper];
  let layers;
  if (kind === "through" || spanned.length < 2) {
    layers = order;
  } else {
    let ends = spanned.filter((layer) => order.includes(layer)).map((layer) => order.indexOf(layer)).sort((a, b) => a - b);
    if (!ends.length) ends = [0, order.length - 1];
    layers = order.slice(ends[0], ends.at(-1) + 1);
  }
  const flags = { via: kind };
  if (net) flags.net = net;
  const radius = size / 2;
  const annular = greater(0, (size - drill) / 2);
  const [mode, zones] = unusedLayers(node);
  for (const layer of flashed(mode, zones, layers, layers.length ? [layers[0], layers.at(-1)] : [], (name) => this.ends.disc(name, at, radius, net))) {
    if (annular > 0) this.sheet.circle(layer, at, radius - annular / 2, { width: annular, tier: "via", ...flags });
  }
  const mark = { hole: "via", via: kind };
  if (kind !== "through" && layers.length) mark.span = [layers[0], layers.at(-1)];
  this.sheet.circle("vias", at, drill / 2, { width: greater(0, lesser(HOLE_WALL, radius - drill / 2)), ...mark });
  for (const label of viaLabels({ net, at, width: size, kind, span: layers, copper: order })) this.sheet.label("names", label, "main");
  if (net) this.sheet.copper.push(Copper.disc(net, layers, at, size));
}

function zone(node, frame = null) {
  const keepout = find(node, "keepout") !== null;
  let layers = expandCopper(itemLayers(node), this.copper);
  if (keepout) {
    // A rule area is an outline and its hatch, on every layer it keeps out of (KiCad draws no fill).
    layers = unique([...layers, ...itemLayers(node).filter((layer) => !COPPER.test(layer) && !layer.includes("*") && !layer.includes("&"))]);
  }
  if (!layers.length) return;
  const net = netOf(node, this.table);
  const flags = net && !keepout ? { net } : {};
  const outline = zoneOutline(node, frame);
  const attr = find(node, "attr");
  const teardrop = attr !== null && find(attr, "teardrop") !== null;
  const fills = new Map();
  for (const filledNode of findAll(node, "filled_polygon")) {
    const layer = layerOf(filledNode) ?? layers[0];
    if (!fills.has(layer)) fills.set(layer, []);
    fills.get(layer).push(pointsOf(find(filledNode, "pts")));
  }
  const hatchNode = find(node, "hatch");
  const style = hatchNode !== null && hatchNode.length > 1 ? str(hatchNode, 1) : "edge";
  const pitch = hatchNode !== null && hatchNode.length > 2 ? number(hatchNode[2], 0.5) : 0.5;
  for (const layer of layers) {
    for (const fill of fills.get(layer) ?? []) {
      this.sheet.polygon(layer, fill, { tier: "pour", pour: true, ...(teardrop ? { teardrop: true } : {}), ...flags });
      if (net && fill.length >= 3) this.sheet.copper.push(Copper.polygon(net, [layer], fill));
    }
    if (outline.length && !teardrop) {
      const tier = keepout ? "pour" : "main";
      this.sheet.path(layer, outline, HAIRLINE, { closed: true, tier, ...flags });
      if ((style === "edge" || style === "full") && pitch > 0) {
        const slope = COPPER.test(layer) ? -1 : 1;
        const pairs = hatch(outline, pitch * (style === "full" ? 2 : 1), style === "full" ? -1 : pitch, slope);
        if (pairs.length) this.sheet.path(layer, pairs, HAIRLINE, { tier, framed: false, pairs: true, ...flags });
      }
    }
  }
}

/** The builder's copper methods, `this` the `Builder`. */
export const copperMethods = { pad, padNames, technical, hole, track, via, zone };
