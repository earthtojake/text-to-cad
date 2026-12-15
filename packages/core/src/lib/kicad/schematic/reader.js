/**
 * The hierarchy under one root sheet, read file by file: the engine's `schematic.root_of` and `_Reader`.
 *
 * The files are the project's folder as text, by POSIX path relative to it, where the engine reads the disk: a
 * sheet's `Sheetfile` is joined to the folder of the sheet that names it and normalised (`(file.parent /
 * child_file).resolve()`), and a file not among `files` is the engine's "not there" (a path that leaves the
 * folder is never among them). A file's text is read as Python's `read_text` reads it: `\r\n` and a lone `\r`
 * are newlines.
 *
 * Pure: no DOM, no Node.
 */
import { compareText, truthy } from "../builtins.js";
import { find, findAll, head, number, pair, parse, value } from "../sexpr.js";
import { fontSize, libSymbol, paper, placed, properties, symbolTransform, title, uuid, yes } from "./library.js";
import { nth, round4, str, valueStr } from "./model.js";

// --- POSIX paths, as pathlib names them -----------------------------------------------------------

/** A path made plain: `.` and empty steps dropped, `..` taking the step before it (kept where there is none). */
export function normalize(path) {
  const absolute = path.startsWith("/");
  const out = [];
  for (const part of path.split("/")) {
    if (part === "" || part === ".") continue;
    if (part === ".." && out.length && out.at(-1) !== "..") out.pop();
    else if (part === ".." && absolute) continue;
    else out.push(part);
  }
  return (absolute ? "/" : "") + out.join("/");
}

/** The folder a path is in (`""` the project's). */
export function parentOf(path) {
  const at = path.lastIndexOf("/");
  return at < 0 ? "" : path.slice(0, at);
}

/** `Path.name`: the last step. */
export function nameOf(path) {
  return path.slice(path.lastIndexOf("/") + 1);
}

/** `child` read from the folder `folder`: `(folder / child).resolve()`, an absolute `child` as it is. */
export function joinPath(folder, child) {
  if (child.startsWith("/")) return normalize(child);
  return normalize(folder ? `${folder}/${child}` : child);
}

// pathlib's suffix split of a name: the last dot not leading the name and not ending it.
function splitSuffix(name) {
  const at = name.lastIndexOf(".");
  return at > 0 && at < name.length - 1 ? [name.slice(0, at), name.slice(at)] : [name, ""];
}

/** `Path.suffix`. */
export function suffixOf(path) {
  return splitSuffix(nameOf(path))[1];
}

/** `Path.with_suffix(suffix)`. */
export function withSuffix(path, suffix) {
  const folder = parentOf(path);
  const [stem] = splitSuffix(nameOf(path));
  return (folder ? `${folder}/` : path.startsWith("/") ? "/" : "") + stem + suffix;
}

/**
 * The root sheet of the project `path` belongs to: the `<project>.kicad_sch` beside the `.kicad_pro` in its
 * folder when there is one (the first project by name, in code point order), else `path` itself.
 */
export function rootOf(path, files) {
  const folder = parentOf(path);
  const projects = [...files.keys()]
    .filter((file) => parentOf(file) === folder && nameOf(file).endsWith(".kicad_pro"))
    .sort(compareText);
  for (const project of projects) {
    const root = withSuffix(project, ".kicad_sch");
    if (files.has(root)) return root;
  }
  return path;
}

// --- the reader ----------------------------------------------------------------------------------

// Python's `str(sexpr.value(node, name, "") or "")`: a falsy atom (0, "") is "".
function valueOr(node, name) {
  const child = find(node, name);
  return child !== null && child.length > 1 && truthy(child[1]) ? str(child, 1) : "";
}

/** The hierarchy under one root, read file by file (each file parsed once). */
export class Reader {
  /** @param {string} root the root sheet's path in `files` @param {Map<string, string>} files */
  constructor(root, files) {
    this.root = root;
    this.files = files;
    this.trees = new Map();
    this.libraries = new Map();
    this.sheets = [];
    this.symbols = [];
    this.wires = [];
    this.junctions = [];
    this.labels = [];
    this.noConnects = [];
    this.busEntries = [];
    this.warnings = [];
    this.pageNumbers = new Map();
  }

  tree(file) {
    if (!this.trees.has(file)) {
      const tree = parse(this.files.get(file).replace(/\r\n?/g, "\n"));
      if (head(tree) !== "kicad_sch") throw new Error(`${nameOf(file)} is not a KiCad schematic: it is a ${head(tree) ?? "None"}`);
      this.trees.set(file, tree);
      const nodes = new Map();
      for (const item of (find(tree, "lib_symbols") ?? []).slice(1)) {
        if (head(item) === "symbol" && item.length > 1) nodes.set(str(item, 1), item);
      }
      const library = new Map();
      for (const [name, item] of nodes) library.set(name, libSymbol(item, nodes));
      this.libraries.set(file, library);
    }
    return this.trees.get(file);
  }

  read() {
    const tree = this.tree(this.root);
    const rootUuid = uuid(tree) || "";
    for (const instances of findAll(tree, "sheet_instances")) {
      for (const path of findAll(instances, "path")) this.pageNumbers.set(str(path, 1), valueStr(path, "page", ""));
    }
    const page = this.pageNumbers.get("/") || this.pageNumbers.get(`/${rootUuid}`) || "1";
    this.walk(this.root, "/", "/", `/${rootUuid}`, rootUuid, null, page, null, [], [this.root]);
  }

  walk(file, path, name, uuidPath, sheetUuid, parent, page, box, pins, seen) {
    const tree = this.tree(file);
    this.sheets.push({
      path, name, file, fileName: nameOf(file), page, uuidPath, uuid: sheetUuid, parent, paper: paper(tree),
      at: box ? box[0] : null, size: box ? box[1] : null, pins, title: title(tree), missing: false,
    });
    const library = this.libraries.get(file);
    const children = [];
    for (const item of tree.slice(1)) {
      const kind = head(item);
      if (kind === "symbol") {
        this.symbol(item, library, path, uuidPath);
      } else if (kind === "wire" || kind === "bus") {
        const points = findAll(find(item, "pts") ?? [], "xy").map((xy) => pair(xy));
        for (let index = 0; index + 1 < points.length; index += 1) {
          this.wires.push({ kind, sheet: path, points: [round4(points[index]), round4(points[index + 1])], uuid: uuid(item), net: null });
        }
      } else if (kind === "junction") {
        this.junctions.push({ sheet: path, at: round4(pair(find(item, "at"), [0, 0])), uuid: uuid(item), net: null });
      } else if (kind === "no_connect") {
        this.noConnects.push({ sheet: path, at: round4(pair(find(item, "at"), [0, 0])), uuid: uuid(item) });
      } else if (kind === "bus_entry") {
        const at = pair(find(item, "at"), [0, 0]);
        const size = pair(find(item, "size"), [0, 0]);
        this.busEntries.push({ sheet: path, points: [round4(at), round4([at[0] + size[0], at[1] + size[1]])], uuid: uuid(item) });
      } else if (kind === "label" || kind === "global_label" || kind === "hierarchical_label") {
        const at = find(item, "at") ?? [null, 0, 0, 0];
        this.labels.push({
          kind: { label: "local", global_label: "global", hierarchical_label: "hierarchical" }[kind], text: str(item, 1), sheet: path,
          at: round4([number(nth(at, 1)), number(nth(at, 2))]), angle: at.length > 3 ? number(at[3]) : 0,
          shape: valueStr(item, "shape"), uuid: uuid(item), net: null, size: fontSize(item)[0],
        });
      } else if (kind === "sheet") {
        children.push(item);
      }
    }
    for (const item of children) {
      const props = properties(item);
      const childName = props.get("Sheetname") || props.get("Sheet name") || "sheet";
      const childFile = props.get("Sheetfile") || props.get("Sheet file") || "";
      const child = joinPath(parentOf(file), childFile);
      const childUuid = uuid(item) || "";
      const childPath = `${path}${childName}/`;
      const childUuidPath = `${uuidPath}/${childUuid}`;
      let childPage = "";
      for (const project of findAll(find(item, "instances") ?? [], "project")) {
        for (const entry of findAll(project, "path")) {
          if (str(entry, 1) === uuidPath) childPage = valueStr(entry, "page", "");
        }
      }
      childPage = childPage || this.pageNumbers.get(childUuidPath) || String(this.sheets.length + 1);
      const at = pair(find(item, "at"), [0, 0]);
      const size = pair(find(item, "size"), [0, 0]);
      const sheetPins = findAll(item, "pin").map((pin) => {
        const pinAt = find(pin, "at") ?? [];
        return {
          name: str(pin, 1), shape: pin.length > 2 ? str(pin, 2) : "input", at: round4(pair(find(pin, "at"), [0, 0])),
          angle: pinAt.length > 3 ? number(pinAt[3]) : 0, uuid: uuid(pin), net: null,
        };
      });
      if (!this.files.has(child)) {
        this.warnings.push(`${path}: the sheet ${childName} names ${childFile}, which is not there`);
        this.sheets.push({
          path: childPath, name: childName, file: child, fileName: nameOf(child), page: childPage, uuidPath: childUuidPath,
          uuid: childUuid, parent: path, paper: [297, 210], at: round4(at), size, pins: sheetPins, title: new Map(), missing: true,
        });
        continue;
      }
      if (seen.includes(child)) throw new Error(`the sheet ${childName} (${childFile}) contains itself`);
      this.walk(child, childPath, childName, childUuidPath, childUuid, path, childPage, [round4(at), size], sheetPins, [...seen, child]);
    }
  }

  symbol(node, library, sheet, uuidPath) {
    const libId = valueOr(node, "lib_id");
    const libName = valueOr(node, "lib_name") || libId;
    const lib = library.get(libName) ?? library.get(libId) ?? null;
    const atNode = find(node, "at") ?? [null, 0, 0, 0];
    const at = [number(nth(atNode, 1)), number(nth(atNode, 2))];
    const angle = atNode.length > 3 ? number(atNode[3]) : 0;
    const mirror = valueStr(node, "mirror");
    const props = properties(node);
    let ref = props.has("Reference") ? props.get("Reference") : "?";
    let unit = Math.trunc(number(value(node, "unit"), 1));
    for (const project of findAll(find(node, "instances") ?? [], "project")) {
      for (const entry of findAll(project, "path")) {
        if (str(entry, 1) === uuidPath) {
          ref = valueStr(entry, "reference", ref);
          unit = Math.trunc(number(value(entry, "unit"), unit));
        }
      }
    }
    // A symbol KiCad's IPC API placed is saved with (body_style 0), which KiCad draws and connects as its first style, 1.
    const style = Math.trunc(number(value(node, "body_style", value(node, "convert")), 1)) || 1;
    const transform = symbolTransform(angle, mirror);
    const pins = [];
    if (lib === null) {
      this.warnings.push(`${sheet}: ${ref} names ${libName}, which the schematic does not embed`);
    } else {
      for (const pin of lib.pins) {
        if ((pin.unit !== 0 && pin.unit !== unit) || (pin.style !== 0 && pin.style !== style)) continue;
        pins.push({
          ref, number: pin.number, name: pin.name !== "~" ? pin.name : "", type: pin.type, sheet,
          at: placed(at, transform, pin.at), hidden: pin.hidden, unit, net: null,
        });
      }
    }
    const symbolUuid = uuid(node);
    this.symbols.push({
      ref, value: props.has("Value") ? props.get("Value") : "", footprint: props.has("Footprint") ? props.get("Footprint") : "",
      libId, unit, units: lib ? lib.units : 1, sheet, at: round4(at), angle, mirror, uuid: symbolUuid, fields: new Map(props),
      pins, power: Boolean(lib && lib.power), inBom: yes(node, "in_bom", true), onBoard: yes(node, "on_board", true),
      dnp: yes(node, "dnp", false), bodyStyle: style,
    });
    const powered = pins.filter((pin) => pin.type === "power_in");
    if (lib !== null && lib.power && powered.length) {
      // A power symbol's power input names its net where its pin is, by the symbol's value (a PWR_FLAG's power
      // output names nothing).
      this.labels.push({
        kind: lib.power === "global" ? "power" : "local_power", text: props.has("Value") ? props.get("Value") : "", sheet,
        at: powered[0].at, angle, shape: null, uuid: symbolUuid, net: null, size: 1.27,
      });
    }
  }
}
