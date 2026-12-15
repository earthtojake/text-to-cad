/**
 * The nets of a schematic's hierarchy, resolved as KiCad's connection graph resolves them: the engine's
 * `schematic._Union`, `_on_segment`, `_driver_name`, `_pin_name`, `resolve_nets` and `_best_name`.
 *
 * 1. On each sheet instance, the items that touch are one subgraph: a wire's ends and every point item (a pin's
 *    tip, a label's anchor, a junction, a no-connect, a sheet pin) at one point (to 100 nm), a point item on a
 *    wire's run, and the wires a junction or a shared end joins. Wires and buses are apart.
 * 2. A subgraph's drivers name it, in KiCad's priority; the best names it, ties to the lowest name.
 * 3. Subgraphs join by name across a sheet and across the hierarchy; a bus's members join by their slot.
 * 4. A net joined from several subgraphs takes the best driver over them.
 *
 * The engine keys its union by `id(item)` and tuples; here each item is numbered as first met and every key is
 * the JSON of the engine's tuple. Every dict is a Map, iterated in the engine's insertion order.
 *
 * Pure: no DOM, no Node.
 */
import { compareText, hypot, pyCompare, pyFloorDiv, pyMin, sortedBy, truthy } from "../builtins.js";
import { natural } from "../naming.js";
import { isBusName, slots } from "./buses.js";
import { GLOBAL, PRIORITY, STRONG, UNIT, key, keyPair } from "./model.js";

/** A union-find over string keys (`_Union`): `find` adds a key it has not met; `join` puts `b`'s root under `a`'s. */
export class Union {
  constructor() {
    this.parent = new Map();
  }

  find(item) {
    let root = item;
    for (;;) {
      const parent = this.parent.get(root);
      if (parent === undefined) {
        this.parent.set(root, root);
        break;
      }
      if (parent === root) break;
      root = parent;
    }
    // Every key on the way points at the root, as the engine's recursion leaves them.
    for (let node = item; node !== root;) {
      const parent = this.parent.get(node);
      this.parent.set(node, root);
      node = parent;
    }
    return root;
  }

  join(a, b) {
    a = this.find(a);
    b = this.find(b);
    if (a !== b) this.parent.set(b, a);
  }
}

/** Whether `point` lies on the run of the segment `a`-`b`, its ends excluded (whole units). */
export function onSegment(point, a, b) {
  const [px, py] = point;
  const [ax, ay] = a;
  const [bx, by] = b;
  if ((px === ax && py === ay) || (px === bx && py === by)) return false;
  if (!(Math.min(ax, bx) <= px && px <= Math.max(ax, bx) && Math.min(ay, by) <= py && py <= Math.max(ay, by))) return false;
  const cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax);
  const length = hypot(bx - ax, by - ay);
  return length > 0 && Math.abs(cross) / length <= 1;
}

/** The name a driver gives a net: a global one its text, a local one its text after its sheet's path. */
export function driverName(kind, text, sheet) {
  if (kind === "global" || kind === "power") return text;
  return `${sheet}${text}`;
}

/** KiCad's name for a net only pins drive (`SCH_PIN::GetDefaultNetName`). */
export function pinName(pin, alone) {
  const fn = pin.name && pin.name !== "~" && pin.name !== pin.number ? pin.name : "";
  if (alone) return `unconnected-(${pin.ref}-${fn ? `${fn}-` : ""}Pad${pin.number})`;
  return `Net-(${pin.ref}-${fn || `Pad${pin.number}`})`;
}

const CELL = 25.4 / UNIT;
const tuple = (...parts) => JSON.stringify(parts);

function cellOf(value) {
  return Math.trunc(pyFloorDiv(value, CELL));
}

const newGroup = () => ({ drivers: [], pins: [], noConnect: false, sheet: null, bus: false });

/**
 * The nets of the hierarchy `reader` read (the module doc's steps): the net of every wire, label, junction, pin
 * and sheet pin (a Map by the item); the nets (`{ name, pins, sheets }`); and what could not be resolved.
 */
export function resolveNets(reader) {
  const warnings = [];
  const union = new Union();
  const ids = new Map();
  const id = (item) => {
    let found = ids.get(item);
    if (found === undefined) {
      found = ids.size;
      ids.set(item, found);
    }
    return found;
  };
  const busLabel = new Map(reader.labels.map((label) => [label, isBusName(label.text)]));
  const bySheet = new Map();
  const add = (sheet, kind, item) => {
    let items = bySheet.get(sheet);
    if (items === undefined) bySheet.set(sheet, (items = new Map()));
    if (!items.has(kind)) items.set(kind, []);
    items.get(kind).push(item);
  };
  for (const wire of reader.wires) add(wire.sheet, wire.kind, wire);
  const allPins = reader.symbols.flatMap((symbol) => symbol.pins);
  for (const [kind, items] of [["pin", allPins], ["label", reader.labels], ["junction", reader.junctions], ["no_connect", reader.noConnects]]) {
    for (const item of items) add(item.sheet, kind, item);
  }
  const paths = new Set(reader.sheets.map((sheet) => sheet.path));
  for (const sheet of reader.sheets) {
    if (sheet.parent !== null && paths.has(sheet.parent)) {
      for (const pin of sheet.pins) add(sheet.parent, "sheet_pin", [sheet, pin]);
    }
  }

  const segNode = (wire) => `seg:${id(wire)}`;
  const itemNode = (item) => `item:${id(item)}`;
  const junctionNode = (layer, junction) => `junction:${layer}:${id(junction)}`;

  // 1. The subgraphs of each sheet, on its wires and on its buses.
  for (const items of bySheet.values()) {
    for (const layer of ["wire", "bus"]) {
      const segments = items.get(layer) ?? [];
      const at = new Map(); // a point's key to its two whole numbers
      const keyed = (point) => {
        const text = key(point);
        if (!at.has(text)) at.set(text, keyPair(point));
        return text;
      };
      const ends = new Map();
      for (const wire of segments) {
        for (const point of wire.points) {
          const text = keyed(point);
          if (!ends.has(text)) ends.set(text, []);
          ends.get(text).push(segNode(wire));
        }
      }
      const points = [];
      if (layer === "wire") for (const pin of items.get("pin") ?? []) points.push([keyed(pin.at), itemNode(pin)]);
      for (const label of items.get("label") ?? []) {
        if ((layer === "bus") === busLabel.get(label)) points.push([keyed(label.at), itemNode(label)]);
      }
      for (const junction of items.get("junction") ?? []) points.push([keyed(junction.at), junctionNode(layer, junction)]);
      if (layer === "wire") for (const item of items.get("no_connect") ?? []) points.push([keyed(item.at), itemNode(item)]);
      for (const [, pin] of items.get("sheet_pin") ?? []) {
        if ((layer === "bus") === isBusName(pin.name)) points.push([keyed(pin.at), itemNode(pin)]);
      }
      // Items at one point are one; an item on a segment's end or its run is on it.
      const atPoint = new Map();
      for (const [point, node] of points) {
        if (!atPoint.has(point)) atPoint.set(point, []);
        atPoint.get(point).push(node);
      }
      for (const [point, nodes] of atPoint) {
        for (const node of nodes.slice(1)) union.join(nodes[0], node);
        for (const seg of ends.get(point) ?? []) union.join(nodes[0], seg);
      }
      for (const segs of ends.values()) {
        for (const seg of segs.slice(1)) union.join(segs[0], seg);
      }
      // A point on a segment's run: a grid of the segments keeps this from being quadratic.
      const grid = new Map();
      for (const wire of segments) {
        const a = keyPair(wire.points[0]);
        const b = keyPair(wire.points[1]);
        const seg = segNode(wire);
        for (let gx = cellOf(Math.min(a[0], b[0])); gx < cellOf(Math.max(a[0], b[0])) + 1; gx += 1) {
          for (let gy = cellOf(Math.min(a[1], b[1])); gy < cellOf(Math.max(a[1], b[1])) + 1; gy += 1) {
            const cell = `${gx},${gy}`;
            if (!grid.has(cell)) grid.set(cell, []);
            grid.get(cell).push([a, b, seg]);
          }
        }
      }
      for (const point of [...atPoint.keys(), ...ends.keys()]) {
        const xy = at.get(point);
        for (const [a, b, seg] of grid.get(`${cellOf(xy[0])},${cellOf(xy[1])}`) ?? []) {
          if (onSegment(xy, a, b)) union.join(atPoint.has(point) ? atPoint.get(point)[0] : ends.get(point)[0], seg);
        }
      }
    }
  }
  // The subgraph an item is in. A junction is a point of a sheet's wires and of its buses, two nodes, so it never
  // bridges a wire and a bus; its wire node stands for it.
  const ofItem = (item) => union.find(itemNode(item));
  const ofWire = (wire) => union.find(segNode(wire));
  const ofJunction = (junction) => union.find(junctionNode("wire", junction));

  // 2. The drivers of every subgraph, and the names that join subgraphs.
  const groups = new Map();
  const group = (node) => {
    let found = groups.get(node);
    if (found === undefined) groups.set(node, (found = newGroup()));
    return found;
  };
  for (const label of reader.labels) {
    const found = group(ofItem(label));
    found.sheet = label.sheet;
    found.bus = found.bus || busLabel.get(label);
    const kind = label.kind;
    const priority = kind === "global" ? PRIORITY.global : kind === "power" ? PRIORITY.power : kind === "local_power"
      ? PRIORITY.local_power : kind === "local" ? PRIORITY.local : PRIORITY.hierarchical;
    found.drivers.push([priority, driverName(kind, label.text, label.sheet), label.sheet]);
  }
  for (const symbol of reader.symbols) {
    for (const pin of symbol.pins) {
      const found = group(ofItem(pin));
      found.sheet = pin.sheet;
      found.pins.push(pin);
      if (pin.type === "power_in" && pin.hidden && !symbol.power) {
        // An ordinary symbol's hidden power input is a global net of its pin's name (legacy parts).
        found.drivers.push([PRIORITY.power, pin.name, pin.sheet]);
      } else if (!symbol.power) {
        found.drivers.push([PRIORITY.pin, null, pin.sheet, pin]);
      }
    }
  }
  for (const item of reader.noConnects) group(ofItem(item)).noConnect = true;
  for (const sheet of reader.sheets) {
    for (const pin of sheet.pins) {
      if (sheet.parent === null) continue;
      const found = group(ofItem(pin));
      found.sheet = sheet.parent;
      found.bus = found.bus || isBusName(pin.name);
      found.drivers.push([PRIORITY.sheet_pin, `${sheet.parent}${pin.name}`, sheet.parent]);
    }
  }
  for (const wire of reader.wires) {
    group(ofWire(wire)).sheet = wire.sheet;
    if (wire.kind === "bus") group(ofWire(wire)).bus = true;
  }

  const nets = new Union(); // the subgraphs joined: by name on a sheet and across it, and through the hierarchy
  for (const node of groups.keys()) nets.find(tuple("sub", node));
  for (const label of reader.labels) {
    if (busLabel.get(label)) continue;
    const sub = tuple("sub", ofItem(label));
    nets.join(sub, label.kind === "global" || label.kind === "power" ? tuple("G", label.text) : tuple("L", label.sheet, label.text));
    if (label.kind === "hierarchical") nets.join(sub, tuple("H", label.sheet, label.text));
  }
  for (const symbol of reader.symbols) {
    for (const pin of symbol.pins) {
      if (pin.type === "power_in" && pin.hidden && !symbol.power) nets.join(tuple("sub", ofItem(pin)), tuple("G", pin.name));
    }
  }
  // A bus: each of its names' members is joined by its slot (a vector's index, a group's member name) to the
  // members of the bus's other names, the member in each name's own namespace, and the bus's best name names its
  // members as its driver would (`/D3` for a local `D[0..7]`).
  const buses = new Map();
  const bus = (node) => {
    let found = buses.get(node);
    if (found === undefined) buses.set(node, (found = []));
    return found;
  };
  for (const label of reader.labels) {
    if (busLabel.get(label)) {
      const namespace = label.kind === "global" ? ["G"] : ["L", label.sheet];
      const priority = label.kind === "global" ? PRIORITY.global : PRIORITY[label.kind];
      bus(ofItem(label)).push([priority, label.kind, label.text, label.sheet, namespace]);
    }
  }
  for (const sheet of reader.sheets) {
    if (sheet.parent === null) continue;
    for (const pin of sheet.pins) {
      if (isBusName(pin.name)) bus(ofItem(pin)).push([PRIORITY.sheet_pin, "sheet_pin", pin.name, sheet.parent, ["L", sheet.path]]);
      else nets.join(tuple("sub", ofItem(pin)), tuple("H", sheet.path, pin.name));
    }
  }
  const extra = [];
  for (const [node, drivers] of buses) {
    const best = pyMin(drivers, (driver) => [-driver[0], driverName(driver[1], driver[2], driver[3])]);
    for (const [priority, kind, text, sheet, namespace] of drivers) {
      for (const [slot, member] of slots(text)) {
        const slotKey = tuple("bus", node, ...slot);
        nets.join(slotKey, namespace.length === 1 ? tuple("G", member) : tuple(...namespace, member));
        if (priority === best[0] && kind === best[1] && text === best[2] && sheet === best[3]) {
          extra.push([slotKey, { drivers: [[priority, driverName(kind, member, sheet), sheet]], pins: [], noConnect: false, sheet, bus: false }]);
        }
      }
    }
  }

  // 3. The nets: every subgraph on wires with its joined neighbours, named by the best driver.
  const joined = new Map();
  for (const [node, found] of groups) {
    if (found.bus) continue;
    const root = nets.find(tuple("sub", node));
    if (!joined.has(root)) joined.set(root, []);
    joined.get(root).push(found);
  }
  for (const [slotKey, found] of extra) {
    const root = nets.find(slotKey);
    if (joined.has(root)) joined.get(root).push(found); // a bus member no wire carries makes no net
  }
  const names = new Map();
  const built = [];
  const netOfNode = new Map();
  for (const [root, members] of joined) {
    const name = bestName(members);
    if (name === null) continue;
    names.set(root, name);
    const pins = sortedBy(members.flatMap((found) => found.pins).filter((pin) => !pin.ref.startsWith("#")),
      (pin) => [natural(pin.ref), natural(pin.number)]);
    const sheets = [...new Set(members.map((found) => found.sheet).filter((sheet) => truthy(sheet)))].sort(compareText);
    built.push({ name, pins, sheets });
  }
  for (const [node, found] of groups) {
    if (found.bus) {
      const busNames = sortedBy(found.drivers, (driver) => [-driver[0], driver[1] || ""]).map((driver) => driver[1])
        .filter((name) => truthy(name));
      netOfNode.set(node, busNames.length ? busNames[0] : null);
    } else {
      netOfNode.set(node, names.get(nets.find(tuple("sub", node))) ?? null);
    }
  }
  const itemNet = new Map();
  const named = (item, node) => itemNet.set(item, netOfNode.get(node) ?? null);
  for (const wire of reader.wires) named(wire, ofWire(wire));
  for (const label of reader.labels) named(label, ofItem(label));
  for (const junction of reader.junctions) named(junction, ofJunction(junction));
  for (const pin of allPins) named(pin, ofItem(pin));
  for (const sheet of reader.sheets) for (const pin of sheet.pins) named(pin, ofItem(pin));
  // A junction on a bus names the bus.
  for (const junction of reader.junctions) {
    if ((itemNet.get(junction) ?? null) === null) itemNet.set(junction, netOfNode.get(union.find(junctionNode("bus", junction))) ?? null);
  }
  return [itemNet, built, warnings];
}

/** The best driver over a net's subgraphs (the module doc's step 4), or null for one with nothing. */
export function bestName(members) {
  let best = null;
  for (const found of members) {
    const { drivers } = found;
    if (!drivers.length) continue;
    let top = drivers[0][0];
    for (const driver of drivers) if (driver[0] > top) top = driver[0];
    const candidates = drivers.filter((driver) => driver[0] === top);
    let name;
    if (top === PRIORITY.pin) {
      const pins = candidates.map((driver) => driver[3]);
      const alone = found.pins.length === 1 && (found.noConnect || pins[0].type === "no_connect");
      // KiCad's choice among pins: a name with the pin's function over one with its pad number.
      name = pyMin(pins.map((pin) => pinName(pin, alone)), (text) => [text.includes("-Pad"), text]);
      if (found.pins.length === 1 && members.length === 1 && !alone) name = pinName(pins[0], true);
    } else {
      name = pyMin(candidates.map((driver) => driver[1]));
    }
    const depth = found.sheet ? found.sheet.split("/").length - 1 : 0;
    const rank = [top >= GLOBAL, top >= STRONG, top, -depth];
    if (best === null || pyCompare(rank, best[0]) > 0 || (pyCompare(rank, best[0]) === 0 && compareText(name, best[1]) < 0)) {
      best = [rank, name];
    }
  }
  return best ? best[1] : null;
}
