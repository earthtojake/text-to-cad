/**
 * A board in one frame, and the plot payload's `board` of it. A port of the engine's `board_index.BoardIndex`
 * (`mapped`, `as_json`) with `_stackup_json` and `_model_json`. Its records (a part, a pad, a track, a via, a zone, a
 * hole, a text, a dimension) are plain objects with the engine's dataclasses' fields; what answers references
 * (`BoardView`) is the viewer's own (`board2d/boardIndex.js`), not ported.
 *
 * Pure: no DOM, no Node.
 */
import { pyRound, pySum, truthy } from "../../builtins.js";
import { area } from "../../geometry.js";

/** A plain object of `entries` in their order, a key `__proto__` an own property like any other (as `JSON.parse` keeps it). */
export function plainObject(entries) {
  const out = {};
  for (const [key, item] of entries) Object.defineProperty(out, key, { value: item, enumerable: true, writable: true, configurable: true });
  return out;
}

/** The copper KiCad filled a zone's layer with, mm² (each fill holds its holes by slits); null while unfilled. */
export function filledArea(zone) {
  return zone.fills.length ? pySum(zone.fills.map((fill) => Math.abs(area(fill)))) : null;
}

export class BoardIndex {
  constructor({ parts, tracks, vias, zones, holes, outline, nets, origin, texts = [], dimensions = [], layers = [], ruleAreas = [],
    stackup = null }) {
    Object.assign(this, { parts, tracks, vias, zones, holes, outline, nets, origin, texts, dimensions, layers, ruleAreas, stackup });
  }

  get pads() {
    return this.parts.flatMap((part) => part.pads);
  }

  /** The same board in another frame: `move(x, y)` is where a point of this one lands. */
  mapped(move) {
    const point = (xy) => move(xy[0], xy[1]);
    const points = (items) => items.map(point);
    const pad = (item) => ({ ...item, at: point(item.at), polygon: points(item.polygon) });
    return new BoardIndex({
      ...this,
      parts: this.parts.map((part) => ({ ...part, at: point(part.at), outline: points(part.outline), pads: part.pads.map(pad) })),
      tracks: this.tracks.map((track) => ({ ...track, points: points(track.points) })),
      vias: this.vias.map((via) => ({ ...via, at: point(via.at) })),
      zones: this.zones.map((zone) => ({ ...zone, outline: points(zone.outline), fills: zone.fills.map(points) })),
      ruleAreas: this.ruleAreas.map((zone) => ({ ...zone, outline: points(zone.outline) })),
      holes: this.holes.map((hole) => ({ ...hole, at: point(hole.at) })),
      outline: this.outline.map(points),
      origin: point(this.origin),
      texts: this.texts.map((text) => ({ ...text, at: point(text.at), polygon: points(text.polygon) })),
      dimensions: this.dimensions.map((item) => ({ ...item, lines: item.lines.map(([a, b]) => [point(a), point(b)]), polygon: points(item.polygon) })),
    });
  }

  /** The index as the plot payload's `board`: every point in this frame, rounded to `digits` decimals. */
  asJson(digits = 4) {
    const num = (value) => {
      const rounded = pyRound(value, digits);
      return rounded === 0 ? 0 : rounded;
    };
    const xy = (point) => [num(point[0]), num(point[1])];
    const path = (items) => items.map(xy);
    return {
      origin: xy(this.origin),
      parts: this.parts.map((part) => ({
        ref: part.ref, value: part.value, footprint: part.footprint, side: part.side, at: xy(part.at), rotation: num(part.rotation),
        fields: plainObject(part.fields), dnp: part.dnp, outline: path(part.outline), ...(part.locked ? { locked: true } : {}),
        ...(part.sheet ? { sheet: part.sheet } : {}),
        ...(part.models.length ? { models: part.models.map((model) => modelJson(model, num)) } : {}),
      })),
      pads: this.pads.map((pad) => ({
        part: pad.part, number: pad.number, name: pad.name, net: pad.net, type: pad.type, side: pad.side, at: xy(pad.at),
        polygon: path(pad.polygon), ...(truthy(pad.drill) ? { drill: num(pad.drill) } : {}),
      })),
      tracks: this.tracks.map((track) => ({
        net: track.net, layer: track.layer, width: num(track.width), points: path(track.points), ...(track.id ? { id: track.id } : {}),
        ...(track.arc ? { arc: true } : {}), ...(track.locked ? { locked: true } : {}),
      })),
      vias: this.vias.map((via) => ({
        net: via.net, at: xy(via.at), diameter: num(via.diameter), drill: num(via.drill), ...(via.id ? { id: via.id } : {}),
        layers: [...via.layers], type: via.type, ...(via.locked ? { locked: true } : {}),
      })),
      zones: [...this.zones, ...this.ruleAreas].map((zone) => ({
        net: zone.net, layer: zone.layer, outline: path(zone.outline), ...(zone.id ? { id: zone.id } : {}),
        ...(zone.name ? { name: zone.name } : {}), ...(truthy(zone.priority) ? { priority: zone.priority } : {}),
        ...(zone.fills.length ? { filled: num(filledArea(zone)) } : {}), ...(zone.locked ? { locked: true } : {}),
        ...(zone.rule ? { rule: true } : {}),
      })),
      holes: this.holes.map((hole) => ({ at: xy(hole.at), diameter: num(hole.diameter), part: hole.part })),
      outline: this.outline.map(path),
      nets: this.nets.map(([name, netclass]) => ({ name, class: netclass })),
      // What the board is made in (its stack-up's colours and copper finish), as the file names them.
      ...(this.stackup !== null ? { stackup: stackupJson(this.stackup, num) } : {}),
      texts: this.texts.filter((text) => text.id).map((text) => ({
        id: text.id, text: text.text, layer: text.layer, at: xy(text.at), angle: num(text.angle), size: num(text.size),
        polygon: path(text.polygon), ...(text.part ? { part: text.part } : {}), ...(text.locked ? { locked: true } : {}),
      })),
      dimensions: this.dimensions.filter((item) => item.id).map((item) => ({
        id: item.id, type: item.type, layer: item.layer, value: item.value, lines: item.lines.map(path), polygon: path(item.polygon),
        ...(item.part ? { part: item.part } : {}), ...(item.locked ? { locked: true } : {}),
      })),
    };
  }
}

function stackupJson(stackup, num) {
  const layers = stackup.layers.map((layer) => ({
    name: layer.name, ...(layer.type ? { type: layer.type } : {}), ...(layer.color ? { color: layer.color } : {}),
    ...(layer.thickness !== null ? { thickness: num(layer.thickness) } : {}), ...(layer.material ? { material: layer.material } : {}),
  }));
  return { layers, ...(stackup.finish ? { finish: stackup.finish } : {}) };
}

// Python's `any(values)` of numbers: NaN is true there.
const anyNumber = (values) => values.some((value) => value !== 0);

/** A model as the plot payload's part carries it (`models`): what differs from KiCad's default, written. */
function modelJson(model, num) {
  return {
    name: model.name,
    ...(anyNumber(model.offset) ? { offset: model.offset.map(num) } : {}),
    ...(!(model.scale[0] === 1 && model.scale[1] === 1 && model.scale[2] === 1) ? { scale: model.scale.map(num) } : {}),
    ...(anyNumber(model.rotate) ? { rotate: model.rotate.map(num) } : {}),
    ...(model.hidden ? { hidden: true } : {}),
    ...(model.opacity < 1 ? { opacity: num(model.opacity) } : {}),
  };
}
