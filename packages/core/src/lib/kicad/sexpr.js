/**
 * KiCad S-expressions, read: the one syntax every KiCad document is written in. A port of the engine's
 * `cad.engine.formats.kicad.sexpr` (its reader and reading helpers; the writer stays the engine's, which no
 * plot needs), the same tree from the same text (`harness/sexpr.parity.test.js` holds it to the engine's).
 *
 * The tree: a list is an array whose first element is its head, a `Sym`. An unquoted atom is a `Sym`
 * (`Sym.of("yes")`: one object per name, so `===` compares two), a quoted string a string, a number a
 * number. `(pad "1" smd rect (at 0 1.5))` reads as `[Sym(pad), "1", Sym(smd), Sym(rect), [Sym(at), 0, 1.5]]`.
 *
 * Python tells an int from a float and JavaScript does not, so each list remembers which of its numbers
 * the file wrote as floats (`1.0`, `2.`, `1e3`): `isInt` and `text` read that, where the engine asks
 * `isinstance(atom, int)` or writes `str(atom)` (`str(1.0)` is `1.0`, `str(1)` is `1`). Python's None is
 * `null` here.
 *
 * Pure: no DOM, no Node.
 */
import { DIGIT, SPACE, asciiDigits, floatRepr, strip } from "./builtins.js";

/** An unquoted atom: a keyword, never a user string. One per name (`Sym.of`). */
export class Sym {
  static #names = new Map();

  /** @param {string} name */
  static of(name) {
    let sym = Sym.#names.get(name);
    if (!sym) {
      sym = new Sym(name, Sym.#names);
      Sym.#names.set(name, sym);
    }
    return sym;
  }

  constructor(name, names) {
    if (names !== Sym.#names) throw new TypeError("a Sym is made by Sym.of(name)");
    this.name = name;
    Object.freeze(this);
  }

  toString() {
    return this.name;
  }
}

/** Text that is not one well-formed S-expression. */
export class SexprError extends Error {
  constructor(message) {
    super(message);
    this.name = "SexprError";
  }
}

// The numbers each list holds as floats, by index: what Python's int and float tell apart.
const FLOATS = Symbol("floats");

const TOKEN = new RegExp(`[${SPACE}]*(?:(\\()|(\\))|"((?:[^"\\\\]|\\\\[^])*)"|([^${SPACE}()"]+))`, "y");
const NUMBER = new RegExp(`^[-+]?(?:[${DIGIT}]+\\.?[${DIGIT}]*|\\.[${DIGIT}]+)(?:[eE][-+]?[${DIGIT}]+)?$`, "u");
const INTEGER = new RegExp(`^[-+]?[${DIGIT}]+$`, "u");
const ESCAPE = /\\(?:x([0-9A-Fa-f]{1,2})|([0-7]{1,3})|([^]))/gu;
const UNESCAPE = { '"': '"', "\\": "\\", a: "\x07", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t", v: "\v", x: "x" };
const encoder = new TextEncoder();
// Python's bytes.decode("utf-8", errors="replace"): a byte order mark kept as a character.
const decoder = new TextDecoder("utf-8", { ignoreBOM: true });

/**
 * A quoted atom's text (between its quotes, as the file writes it) as `parse` reads it: KiCad's own
 * reader's rules (`DSNLEXER`): `\"` and `\\` the character, `\a \b \f \n \r \t \v` the control characters,
 * `\x` with one or two hex digits and `\` with one to three octal digits a byte (bytes in a row are UTF-8),
 * `\x` with no digit an `x`, and any other backslash itself: `C:\Users` reads as written.
 */
export function unescape(text) {
  if (!text.includes("\\")) return text;
  const bytes = [];
  const put = (piece) => {
    for (const byte of encoder.encode(piece)) bytes.push(byte);
  };
  let position = 0;
  for (const match of text.matchAll(ESCAPE)) {
    put(text.slice(position, match.index));
    const [, hexadecimal, octal, character] = match;
    if (hexadecimal !== undefined) bytes.push(parseInt(hexadecimal, 16));
    else if (octal !== undefined) bytes.push(parseInt(octal, 8) & 0xff);
    else put(Object.hasOwn(UNESCAPE, character) ? UNESCAPE[character] : `\\${character}`);
    position = match.index + match[0].length;
  }
  put(text.slice(position));
  return decoder.decode(new Uint8Array(bytes));
}

/** Whether `parse` reads the bare atom `text` as a number rather than a `Sym`. */
export function isNumber(text) {
  return NUMBER.test(text);
}

function atom(text, list) {
  if (!NUMBER.test(text)) return Sym.of(text);
  const ascii = asciiDigits(text);
  if (INTEGER.test(text)) {
    const value = Number(ascii);
    return value === 0 ? 0 : value; // Python's int has no -0
  }
  if (!list[FLOATS]) Object.defineProperty(list, FLOATS, { value: new Set() }); // not enumerable: a tree compares as its atoms
  list[FLOATS].add(list.length);
  return Number(ascii);
}

/** The one S-expression `text` holds, as a tree (the module doc). */
export function parse(text) {
  const stack = [];
  let root = null;
  let position = 0;
  TOKEN.lastIndex = 0;
  for (let match; position < text.length && (match = TOKEN.exec(text)) !== null;) {
    position = TOKEN.lastIndex;
    const [, opened, closed, quoted, bare] = match;
    if (opened) {
      const node = [];
      if (stack.length) stack.at(-1).push(node);
      else if (root !== null) throw new SexprError("more than one expression at the top level");
      else root = node;
      stack.push(node);
    } else if (closed) {
      if (!stack.length) throw new SexprError("a ')' closes nothing");
      stack.pop();
    } else if (!stack.length) {
      throw new SexprError("an atom outside any list");
    } else if (quoted !== undefined) {
      stack.at(-1).push(unescape(quoted));
    } else {
      const list = stack.at(-1);
      list.push(atom(bare, list));
    }
  }
  if (strip(text.slice(position))) {
    throw new SexprError(`unreadable text at offset ${position}: ${JSON.stringify(text.slice(position, position + 40))}`);
  }
  if (stack.length) throw new SexprError(`${stack.length} list(s) never closed`);
  if (root === null) throw new SexprError("no expression");
  if (root.length && !(root[0] instanceof Sym)) throw new SexprError("the top-level list has no keyword head");
  return root;
}

// --- reading helpers ------------------------------------------------------------------------------

/** A list's keyword, or null for an atom or an empty list. */
export function head(node) {
  return Array.isArray(node) && node.length && node[0] instanceof Sym ? node[0].name : null;
}

// Python's `child[0] == name`: a Sym or a quoted string of that text (Sym is a str there).
function named(child, name) {
  const first = child[0];
  return first instanceof Sym ? first.name === name : first === name;
}

/** Every direct child list of `node` whose head is `name` (a quoted head of that text too, as Python's). */
export function findAll(node, name) {
  const out = [];
  for (let index = 1; index < node.length; index += 1) {
    const child = node[index];
    if (Array.isArray(child) && child.length && named(child, name)) out.push(child);
  }
  return out;
}

/** The first direct child list of `node` whose head is `name`, else null. */
export function find(node, name) {
  for (let index = 1; index < node.length; index += 1) {
    const child = node[index];
    if (Array.isArray(child) && child.length && named(child, name)) return child;
  }
  return null;
}

/** The first atom of the child `(name atom ...)`, else `fallback`. */
export function value(node, name, fallback = null) {
  const child = find(node, name);
  if (child === null || child.length < 2) return fallback;
  return child[1];
}

/** `atom` as a number when it is one, else `fallback`. */
export function number(atom, fallback = 0) {
  return typeof atom === "number" ? atom : fallback;
}

/** The point `(at x y ...)` or `(xy x y)` holds, `[x, y]`, else `fallback`. */
export function pair(node, fallback = null) {
  if (node === null || node === undefined || node.length < 3) return fallback;
  return [number(node[1]), number(node[2])];
}

// --- what Python tells apart ----------------------------------------------------------------------

/** Whether `atom` is a `Sym`, and with `name`, that one: Python's `isinstance(atom, Sym) and atom == name`. */
export function isSym(atom, name = undefined) {
  return atom instanceof Sym && (name === undefined || atom.name === name);
}

/** Whether `node[index]` is text, quoted or not: Python's `isinstance(node[index], str)`. */
export function isText(node, index) {
  const atom = node[index];
  return typeof atom === "string" || atom instanceof Sym;
}

/** Whether `node[index]` is a number the file wrote as a whole number: Python's `isinstance(..., int)`. */
export function isInt(node, index) {
  return typeof node[index] === "number" && !node[FLOATS]?.has(index);
}

/** Whether `node[index]` is a number the file wrote as a float (`1.0`, `2.`, `1e3`). */
export function isFloat(node, index) {
  return typeof node[index] === "number" && Boolean(node[FLOATS]?.has(index));
}

/** Python's `str(node[index])` of an atom: a float as Python writes one (`1.0`), a Sym its name. */
export function text(node, index) {
  const atom = node[index];
  if (typeof atom === "number") return isFloat(node, index) ? floatRepr(atom) : String(atom);
  if (atom instanceof Sym) return atom.name;
  if (typeof atom === "string") return atom;
  throw new TypeError(`not an atom: ${Array.isArray(atom) ? "a list" : String(atom)}`);
}

/** Python's `str(value(node, name, fallback))` where the value may be a number: `text` of the child's atom. */
export function valueText(node, name, fallback = null) {
  const child = find(node, name);
  if (child === null || child.length < 2) return fallback;
  return text(child, 1);
}

/**
 * A new list of `fn(atom, index)` for each of `node`'s, keeping which numbers were floats: what the engine's
 * `[f(atom) for atom in node]` keeps for free (a copy by spread or `map` forgets it).
 */
export function mapList(node, fn) {
  const out = node.map(fn);
  if (node[FLOATS]) Object.defineProperty(out, FLOATS, { value: new Set(node[FLOATS]) });
  return out;
}
