/**
 * A schematic hierarchy read into its index, its nets resolved: the engine's `schematic.read_schematic_index` and
 * `_with_net`, over the project's files as text (`reader.js`).
 *
 * Pure: no DOM, no Node.
 */
import { sortedBy, strip, truthy } from "../builtins.js";
import { natural } from "../naming.js";
import { SexprError, find, number, value } from "../sexpr.js";
import { str } from "./model.js";
import { Reader, nameOf, normalize, rootOf, suffixOf } from "./reader.js";
import { resolveNets } from "./nets.js";

/** A record with its net (`_with_net`): a copy, as the engine's dataclasses are frozen. */
export function withNet(item, net) {
  return { ...item, net };
}

// Python's `str(sexpr.value(tree, name, "") or "")`.
function valueOr(node, name) {
  const child = find(node, name);
  return child !== null && child.length > 1 && truthy(child[1]) ? str(child, 1) : "";
}

/**
 * The index of the schematic hierarchy `path` belongs to, and what could not be read (a sheet file not there, a
 * symbol the file does not embed). `files` is the project's folder as text, a Map by POSIX relative path.
 *
 * @returns {[object, string[]]}
 */
export function readSchematicIndex(path, files) {
  const sheet = normalize(path);
  if (suffixOf(sheet).toLowerCase() !== ".kicad_sch") throw new Error(`${nameOf(sheet)} is not a KiCad schematic (.kicad_sch)`);
  if (!files.has(sheet)) throw new Error(`${sheet} does not exist`);
  const root = rootOf(sheet, files);
  let reader = new Reader(root, files);
  try {
    reader.read();
  } catch (error) {
    if (error instanceof SexprError) throw new Error(`${nameOf(root)} is not a readable KiCad schematic: ${error.message}`);
    throw error;
  }
  if (!reader.sheets.some((item) => item.file === sheet)) {
    // A file outside its project's hierarchy is a root of its own.
    reader = new Reader(sheet, files);
    reader.read();
  }
  const [itemNet, nets, warnings] = resolveNets(reader);
  const named = (items) => items.map((item) => withNet(item, itemNet.get(item) ?? null));
  const symbols = reader.symbols.map((symbol) => ({ ...symbol, pins: named(symbol.pins) }));
  const pinsByNet = new Map();
  for (const symbol of symbols) {
    for (const pin of symbol.pins) {
      if (pin.net && !pin.ref.startsWith("#")) {
        if (!pinsByNet.has(pin.net)) pinsByNet.set(pin.net, []);
        pinsByNet.get(pin.net).push(pin);
      }
    }
  }
  const byPin = (pin) => [natural(pin.ref), natural(pin.number)];
  const sortedNets = sortedBy(nets.map((net) => ({ name: net.name, pins: sortedBy(pinsByNet.get(net.name) ?? [], byPin), sheets: net.sheets })),
    (net) => natural(net.name));
  const ordered = sortedBy(reader.sheets, (item) => [item.parent !== null, natural(item.page), item.path]);
  const sheets = ordered.map((item) => ({ ...item, pins: named(item.pins) }));
  const tree = reader.trees.get(reader.root);
  const index = {
    root: reader.root, rootName: nameOf(reader.root), version: Math.trunc(number(value(tree, "version"), 0)) || null,
    generator: strip(["generator", "generator_version"].map((name) => valueOr(tree, name)).join(" ")),
    sheets, symbols, wires: named(reader.wires), junctions: named(reader.junctions), labels: named(reader.labels),
    noConnects: reader.noConnects, busEntries: reader.busEntries, nets: sortedNets, trees: reader.trees, libSymbols: reader.libraries,
  };
  return [index, [...reader.warnings, ...warnings]];
}
