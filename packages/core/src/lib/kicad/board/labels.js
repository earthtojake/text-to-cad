/**
 * The names KiCad's PCB editor writes over copper, as the payload's `label` items: a pad's number and net, a via's
 * net. A port of the engine's `labels` (`_round`, `_label`, `pad_labels`, `_copper_number`, `via_labels`); its
 * `short_net_name` is `plot2d/trackNames.shortNetName`, and a track's names are the renderer's (`trackNames.js`).
 *
 * Pure: no DOM, no Node.
 */
import { asciiDigits, pyRound, strip } from "../builtins.js";
import { KICAD_PX_PER_MM, shortNetName } from "../../plot2d/trackNames.js";
import { lesser } from "./atoms.js";

/** The largest name KiCad draws (PCB_RENDER_SETTINGS::MAX_FONT_SIZE), mm. */
const MAX_FONT = 10;
/** A pad's names show once its smaller side is this many millimetres at KiCad's zoom 1, a via's net once its width is. */
const PAD_LOD_MM = 0.5;
const VIA_LOD_MM = 10;

const round = (value) => pyRound(value, 4);

// Python's len() of a string: its code points.
const length = (text) => [...text].length;

function label(text, at, height, width, angle, stroke, lod, kind) {
  return { t: "label", kind, text, at: [at[0], at[1]], size: [round(height), round(width)], angle, w: round(stroke), lod: round(lod) };
}

/**
 * A pad's number and net name, as KiCad's PCB editor writes them over the pad: `box` its bounding box `[left, top,
 * right, bottom]` on the board, `size` its padstack size before its turn, `roundShape` a circle or oval pad,
 * `custom` a custom-shaped pad (whose box KiCad keeps).
 */
export function padLabels({ number, net, pinType, box, size, roundShape, custom }) {
  let name = "";
  if (net) name = shortNetName(net);
  if (pinType && pinType.includes("no_connect")) name = "x";
  else if (net && pinType === "free" && shortNetName(net).startsWith("unconnected-(")) name = "*";
  if (!name && !number) return [];
  const [left, top, right, bottom] = box;
  const centre = [(left + right) / 2, (top + bottom) / 2];
  let padW = right - left;
  let padH = bottom - top;
  if (lesser(padW, padH) <= 0) return [];
  // A pad turned 45 degrees would bloat its box: KiCad keeps the names to the pad's own size.
  if (!custom) {
    const limit = lesser(Math.abs(size[0]), Math.abs(size[1])) * 1.1;
    if (padW > limit && padH > limit) {
      padW = limit;
      padH = limit;
    }
  }
  const lod = PAD_LOD_MM * KICAD_PX_PER_MM / lesser(right - left, bottom - top);
  let textSize = padH;
  let angle = 0;
  // A pad taller than wide reads upwards: its long side is the line the names run along.
  if (padW < padH * 0.95) {
    angle = 90;
    textSize = padW;
    [padW, padH] = [padH, padW];
  }
  textSize = lesser(textSize, MAX_FONT);
  let offsetName = 0;
  let offsetNumber = 0;
  if (name && number) {
    textSize /= 2.5;
    offsetName = textSize / 1.4;
    offsetNumber = textSize / 1.7;
  }

  // The names' frame is the pad's turned a quarter turn when they read upwards: down there is +x.
  const at = (offset) => (angle ? [centre[0] + offset, centre[1]] : [centre[0], centre[1] + offset]);

  const out = [];
  if (name) {
    let height = lesser(1.5 * padW / Math.max(length(name) + 1, 5), textSize) * 0.85;
    if (roundShape) height *= 0.9;
    out.push(label(name, at(lesser(height * 1.4, offsetName)), height, height * 0.9, angle, height * 0.9 / 6, lod, "pad"));
  }
  if (number) {
    const height = lesser(lesser(1.5 * padW / Math.max(length(number), 3), textSize) * 0.85, textSize);
    out.push(label(number, at(-offsetNumber), height, height * 0.9, angle, height * 0.9 / 6, lod, "pad"));
  }
  return out;
}

// Python's int() of a layer's number: its digits, any script's, Python's whitespace about them.
function integer(text) {
  const digits = asciiDigits(strip(text));
  if (!/^[+-]?\d+$/.test(digits)) throw new RangeError(`invalid literal for int() with base 10: ${JSON.stringify(text)}`);
  return Number(digits);
}

/** A copper layer's number as KiCad's via names count them: F.Cu 1, In1.Cu 2, ..., B.Cu the last. */
export function copperNumber(layer, copper) {
  if (layer === "F.Cu") return 1;
  if (layer === "B.Cu") return copper.length;
  return integer(layer.slice(2, -3)) + 1;
}

/** A via's net name in it and, for a blind, buried or micro via, its layer pair: `2-3`. */
export function viaLabels({ net, at, width, kind, span, copper }) {
  const name = net ? shortNetName(net) : "";
  let pair = "";
  if (kind !== "through" && span.length >= 2) pair = `${copperNumber(span[0], copper)}-${copperNumber(span.at(-1), copper)}`;
  if ((!name && !pair) || width <= 0) return [];
  const size = lesser(width, MAX_FONT);
  const height = lesser(1.5 * size / Math.max(length(name), pair ? 6 : 3), size) * 0.75;
  const lod = VIA_LOD_MM * KICAD_PX_PER_MM / width;
  const out = [];
  let y = at[1] + (name && pair ? height * 1.3 / 2 : 0);
  if (name) out.push(label(name, [at[0], y], height, height, 0, height / 10, lod, "via"));
  if (pair) {
    if (name) y -= height * 1.3;
    out.push(label(pair, [at[0], y], height, height, 0, height / 10, lod, "via"));
  }
  return out;
}
