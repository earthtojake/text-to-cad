/**
 * The plot's builder: every item of the board drawn onto the sheet, in the file's order. A port of the engine's
 * `plot._Builder` (`__init__`, `_board_variables`, `footprint`, `footprint_text`, `text`, `text_box`, `graphic`,
 * `dimension`, `board_text`, `build`, `board_area`); its copper (`pad`, `pad_names`, `_technical`, `hole`, `track`,
 * `via`, `zone`) is `copper.js`'s, the same class's methods.
 *
 * Pure: no DOM, no Node.
 */
import { dist, pyMax, strip } from "../builtins.js";
import { area, box, inside, rotate } from "../geometry.js";
import { Sym, find, findAll, head, isText, number, pair, value } from "../sexpr.js";
import { textStrokes } from "../../plot2d/strokeFont.js";
import { titleVariables } from "../textVariables.js";
import { asString, greater, isNum, str } from "./atoms.js";
import { Copper } from "./connectivity.js";
import { copperMethods } from "./copper.js";
import { Ends, NetClasses } from "./copperRules.js";
import { dimensionShapes } from "./dimensions.js";
import { FootprintFrame, copperLayers, expandCopper, footprintProperty, itemId, layerOf, locked, netOf, netTable } from "./index/read.js";
import { GRAPHICS, graphic } from "./index/shapes.js";
import { Sheet, dedupe, filled, flag, hidden, legacyText, strokeWidth, textStyle } from "./sheet.js";

const VARIABLE = /\$\{([^}]+)\}/g;

/** `re.sub(r"\$\{([^}]+)\}", ...)` over `names` (a Map): each `${NAME}` it knows replaced, the rest kept. */
export function substitute(text, names) {
  return text.replace(VARIABLE, (whole, name) => (names.has(name) ? names.get(name) : whole));
}

export class Builder {
  /** @param {any[]} tree the board, its copper under KiCad's names; `fileName` its file's name, `project` the `.kicad_pro`'s text */
  constructor(tree, fileName, project) {
    this.tree = tree;
    // Each graphic drawn with its uuid and its footprint's: the ids are settled once all are drawn.
    this.named = [];
    this.fileName = fileName;
    this.project = project;
    this.table = netTable(tree);
    this.copper = copperLayers(tree);
    const setup = find(tree, "setup") ?? [];
    this.maskMargin = number(value(setup, "pad_to_mask_clearance"), 0);
    this.pasteMargin = number(value(setup, "pad_to_paste_clearance"), 0);
    this.pasteRatio = number(value(setup, "pad_to_paste_clearance_ratio"), 0);
    this.sheet = new Sheet();
    this.ends = new Ends(tree, this.table);
    this.classes = new NetClasses(tree, project);
    this.variables = this.boardVariables();
  }

  /** What a board text's `${...}` names: its title block, its file and the project's text variables. */
  boardVariables() {
    return titleVariables(this.tree, { fileName: this.fileName, project: this.project });
  }

  // -- footprints -------------------------------------------------------------------------------

  footprint(node) {
    const frame = new FootprintFrame(node);
    const ref = footprintProperty(node, "Reference") || "";
    const valueText = footprintProperty(node, "Value") || "";
    const fields = new Map();
    for (const item of findAll(node, "property")) if (item.length >= 3) fields.set(str(item, 1), str(item, 2));
    const selector = ref ? `#${ref}` : null;
    const owner = itemId(node);
    const margins = [value(node, "solder_mask_margin"), value(node, "solder_paste_margin"), value(node, "solder_paste_ratio"), value(node, "clearance")];
    for (const child of node.slice(2)) {
      const name = head(child);
      if (name === "pad") this.pad(child, frame, ref, margins);
      else if (name === "zone") this.zone(child, frame.zonesPlaced ? frame : null);
      else if (name === "property" || name === "fp_text") this.footprintText(child, frame, ref, valueText, fields);
      else if (name !== null && name.startsWith("fp_") && GRAPHICS.includes(name.slice(3))) this.graphic(child, frame, selector, owner);
      else if (name === "dimension") this.dimension(child);
    }
  }

  footprintText(node, frame, ref, valueText, fields) {
    if (hidden(node)) return;
    let text;
    if (head(node) === "property") {
      if (node.length < 3 || !isText(node, 2)) return;
      text = asString(node[2]);
    } else { // fp_text reference|value|user "text"
      if (node.length < 3) return;
      text = legacyText(str(node, 2));
      const which = str(node, 1);
      if (which === "reference") text = ref;
      else if (which === "value") text = valueText;
    }
    const names = new Map([...this.variables, ...fields, ["REFERENCE", ref], ["VALUE", valueText]]);
    text = substitute(text, names);
    if (!strip(text)) return;
    const layer = layerOf(node);
    const at = find(node, "at");
    if (layer === null || at === null) return;
    const position = frame.place(pair(at, [0, 0]));
    let angle = at.length > 3 && isNum(at[3]) ? at[3] : 0;
    // A footprint's text keeps upright unless it is unlocked (KiCad's PCB_TEXT::GetDrawRotation): turned to read
    // between -90 and 90 degrees.
    const unlocked = flag(node, "unlocked") || at.slice(1).some((atom) => atom instanceof Sym && atom.name === "unlocked");
    if (!unlocked) {
      while (angle > 90) angle -= 180;
      while (angle <= -90) angle += 180;
    }
    this.text(layer, text, position, angle, node, { selector: ref ? `#${ref}` : null });
  }

  text(layer, text, at, angle, node, { selector = null } = {}) {
    const [size, thickness, justify, italic] = textStyle(node);
    const strokes = textStrokes(text, { size, at, angle, justify, mirror: justify.includes("mirror"), italic, markup: true });
    const flags = selector ? { ref: selector } : {};
    const found = find(node, "layer");
    if (found !== null && found.slice(2).some((atom) => atom instanceof Sym && atom.name === "knockout") && strokes.length) {
      // Knocked out: a box round the text in the layer's colour, the letters cut from it (KiCad's knockout cache:
      // the text's box, in its own frame, grown by its knockout margin).
      const margin = greater(thickness / 2, size[0] / 9) + thickness / 2;
      const flat = strokes.flatMap((stroke) => stroke.map(([x, y]) => rotate(x - at[0], y - at[1], -angle)));
      const corners = box(flat);
      const [left, top, right, bottom] = [corners[0][0] - margin, corners[0][1] - margin, corners[2][0] + margin, corners[2][1] + margin];
      flags.knockout = [[left, top], [right, top], [right, bottom], [left, bottom]]
        .map(([x, y]) => rotate(x, y, angle)).map(([dx, dy]) => [at[0] + dx, at[1] + dy]);
    }
    this.sheet.text(layer, text, strokes, thickness, flags);
  }

  /** A text's box in the stroke font, grown along and across it, turned with it (for a dimension): `[corners, width, centre]`. */
  textBox(node, growX, growY) {
    const text = node.length > 1 ? str(node, 1) : "";
    const [size, , justify, italic] = textStyle(node);
    const atNode = find(node, "at");
    const at = pair(atNode, [0, 0]);
    const angle = (atNode ?? []).length > 3 ? number(atNode[3]) : 0;
    let flat = textStrokes(text, { size, at, justify, italic, markup: true }).flat();
    if (!flat.length) flat = [at];
    const corners = box(flat);
    const [left, top, right, bottom] = [corners[0][0] - growX, at[1] - size[0] / 2 - growY, corners[2][0] + growX, at[1] + size[0] / 2 + growY];
    const centre = [(left + right) / 2, (top + bottom) / 2];
    const turned = [[left, top], [left, bottom], [right, bottom], [right, top]].map(([x, y]) => {
      const [dx, dy] = rotate(x - centre[0], y - centre[1], angle);
      return [centre[0] + dx, centre[1] + dy];
    });
    // KiCad turns the box about its own centre; the text's turn is about its anchor, the box's centre here.
    return [turned, right - left, centre];
  }

  graphic(node, frame, selector, owner = null) {
    const drawn = graphic(node);
    const layer = layerOf(node);
    if (drawn === null || layer === null) return;
    let [points] = drawn;
    const isClosed = drawn[1];
    if (frame !== null) points = points.map((point) => frame.place(point));
    const width = strokeWidth(node);
    const flags = selector ? { ref: selector } : {};
    // What a pick names it by (`#shape:<id>`) and what it is, a line unless it says: the index's Shape.
    const uid = itemId(node);
    if (uid) {
      const name = head(node) ?? "_";
      const shape = name.slice(name.indexOf("_") + 1);
      flags.id = uid;
      if (shape !== "line") flags.shape = shape;
      if (locked(node)) flags.locked = true;
    }
    // A shape on copper that carries a net is copper of that net: drawn with it, and joined with it in the ratsnest.
    const net = expandCopper([layer], this.copper).length ? netOf(node, this.table) : null;
    if (net) flags.net = net;
    if (isClosed && filled(node)) {
      this.sheet.polygon(layer, points, { width, ...flags });
      if (net) this.sheet.copper.push(Copper.polygon(net, [layer], points));
    } else {
      this.sheet.path(layer, points, width, { closed: isClosed, ...flags });
      if (net) {
        const ends = isClosed ? [...points, points[0]] : points;
        for (let index = 0; index + 1 < ends.length; index += 1) {
          this.sheet.copper.push(Copper.segment(net, layer, ends[index], ends[index + 1], width));
        }
      }
    }
    const main = this.sheet.layers.get(layer)?.get("main") ?? [];
    const drawnItem = main.length ? main.at(-1) : null; // a graphic draws in the main tier
    if (uid && drawnItem !== null && drawnItem.id === uid) this.named.push([drawnItem, uid, owner]);
  }

  dimension(node) {
    const drawn = dimensionShapes(node, (text, growX, growY) => this.textBox(text, growX, growY));
    if (drawn === null || drawn.layer === null) return;
    for (const [start, end] of drawn.segments) this.sheet.path(drawn.layer, [start, end], drawn.width);
    for (const [centre, radius] of drawn.circles) this.sheet.circle(drawn.layer, centre, radius, { width: drawn.width });
    const grText = drawn.text;
    if (grText !== null && grText.length > 1 && isText(grText, 1) && strip(asString(grText[1]))) {
      const at = find(grText, "at");
      if (at !== null) this.text(drawn.layer, asString(grText[1]), pair(at, [0, 0]), at.length > 3 ? number(at[3]) : 0, grText);
    }
  }

  // -- the board --------------------------------------------------------------------------------

  boardText(node) {
    if (node.length > 1 && isText(node, 1) && !hidden(node)) {
      const layer = layerOf(node);
      const at = find(node, "at");
      if (layer && at !== null) {
        const text = substitute(legacyText(asString(node[1])), this.variables);
        this.text(layer, text, pair(at, [0, 0]), at.length > 3 ? number(at[3]) : 0, node);
      }
    }
  }

  build() {
    for (const node of this.tree.slice(1)) {
      const name = head(node);
      if (name === "footprint" || name === "module") this.footprint(node);
      else if (name === "segment" || name === "arc") this.track(node);
      else if (name === "via") this.via(node);
      else if (name === "zone") this.zone(node);
      else if (name === "gr_text") this.boardText(node);
      else if (name === "dimension") this.dimension(node);
      else if (name !== null && name.startsWith("gr_") && GRAPHICS.includes(name.slice(3))) this.graphic(node, null, null);
    }
    // A uuid that copies of one footprint share names each under its footprint's, as the index names them.
    const counts = new Map();
    for (const [, uid] of this.named) counts.set(uid, (counts.get(uid) ?? 0) + 1);
    for (const [item, uid, owner] of this.named) {
      if (owner && counts.get(uid) > 1) item.id = `${owner}/${uid}`;
    }
    return this.sheet;
  }

  /** The board's area on the `area` layer: the outline's largest closed loop filled, the loops inside it open. */
  boardArea(outline) {
    const loops = outline.filter((line) => line.length >= 4 && dist(line[0], line.at(-1)) <= 0.011).map((line) => line.slice(0, -1));
    if (!loops.length) return;
    const outer = pyMax(loops, (loop) => Math.abs(area(loop)));
    const holes = loops.filter((loop) => loop !== outer && inside(loop[0], outer));
    const item = { t: "poly", pts: dedupe(outer) };
    if (holes.length) item.holes = holes.map(dedupe);
    if (item.pts.length >= 3) this.sheet.add("area", item);
  }
}

Object.assign(Builder.prototype, copperMethods);
