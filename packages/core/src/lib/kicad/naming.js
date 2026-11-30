/**
 * Names as KiCad gives them: the order it sorts them in, a net's shown name and class. A port of the
 * engine's `cad.engine.formats.kicad.naming`, function for function; a project is its `.kicad_pro`'s text
 * (null for none) where the engine reads the file.
 *
 * Pure: no DOM, no Node.
 */
import { DIGIT, asciiDigits, pyCompare, truthy } from "./builtins.js";

const ESCAPES = {
  slash: "/", backslash: "\\", lt: "<", gt: ">", colon: ":", dblquote: '"', quote: "'",
  bar: "|", comma: ",", tab: "\t", return: "\n", space: " ", dollar: "$", brace: "{",
};
const DIGITS = new RegExp(`([${DIGIT}]+)`, "u");
const ALL_DIGITS = new RegExp(`^[${DIGIT}]+$`, "u");

/**
 * A sort key that orders `R2` before `R10` (compare two with `builtins.pyCompare`, or sort with
 * `builtins.sortedBy`); total, so any two texts compare. A run of digits is its value (a bigint past
 * 2^53), any other run its text. (Python's `isdigit` also takes `²` for a digit, and then fails to read
 * it as a number; here a run that is not decimal digits is text.)
 */
export function natural(text) {
  return String(text).split(DIGITS).filter((chunk) => chunk)
    .map((chunk) => (ALL_DIGITS.test(chunk) ? [0, readInteger(chunk), ""] : [1, 0, chunk]));
}

function readInteger(chunk) {
  const ascii = asciiDigits(chunk);
  const value = Number(ascii);
  return Number.isSafeInteger(value) ? value : BigInt(ascii);
}

/** Python's `sorted(items, key=lambda item: natural(name(item)))`. */
export function naturalSorted(items, name = (item) => item) {
  return [...items].map((item, index) => ({ item, index, key: natural(name(item)) }))
    .sort((a, b) => pyCompare(a.key, b.key) || a.index - b.index)
    .map(({ item }) => item);
}

/** A net's name as KiCad shows it: `TX{slash}RX` is `TX/RX`. */
export function unescapeNetName(name) {
  return String(name).replace(/\{([a-z]+)\}/g, (whole, key) => (Object.hasOwn(ESCAPES, key) ? ESCAPES[key] : whole));
}

// Python's `json.loads(text).get(key)`, None for text that is not JSON or not an object (what the engine catches).
function settingsOf(project, key) {
  if (project === null || project === undefined) return null;
  let found;
  try {
    found = JSON.parse(project);
  } catch {
    return null;
  }
  if (found === null || typeof found !== "object" || Array.isArray(found)) return null; // .get on a non-dict
  return Object.hasOwn(found, key) ? found[key] : null;
}

// Python's `mapping.get(key)` on what a project's JSON holds: an AttributeError (here a TypeError) on a non-dict.
function get(mapping, key) {
  if (mapping === null || typeof mapping !== "object" || Array.isArray(mapping)) {
    throw new TypeError(`a project's ${key} is read from an object, not ${JSON.stringify(mapping)}`);
  }
  return Object.hasOwn(mapping, key) ? mapping[key] : null;
}

/**
 * A project's net class assignments and patterns (`.kicad_pro`'s `net_settings`): `[assigned, patterns]`,
 * a Map of net name to class and `[pattern, class]` pairs in the file's order.
 *
 * @param {string | null} project the `.kicad_pro`'s text, null for none
 * @returns {[Map<string, string>, [string, string][]]}
 */
export function projectNetclasses(project) {
  let settings = settingsOf(project, "net_settings");
  if (!truthy(settings)) settings = {};
  const assigned = new Map();
  let assignments = get(settings, "netclass_assignments");
  if (!truthy(assignments)) assignments = {};
  if (typeof assignments !== "object" || Array.isArray(assignments)) throw new TypeError("netclass_assignments is not an object");
  for (const [net, classes] of Object.entries(assignments)) {
    const name = Array.isArray(classes) && classes.length ? classes[0] : classes;
    if (typeof name === "string" && name) assigned.set(unescapeNetName(net), name);
  }
  let entries = get(settings, "netclass_patterns");
  if (!truthy(entries)) entries = [];
  const patterns = [];
  for (const entry of iterate(entries)) {
    if (entry && typeof entry === "object" && !Array.isArray(entry) && truthy(get(entry, "pattern")) && truthy(get(entry, "netclass"))) {
      patterns.push([jsonText(get(entry, "pattern")), jsonText(get(entry, "netclass"))]);
    }
  }
  return [assigned, patterns];
}

// Python's `for item in value` over what JSON holds: an object's keys, a string's characters.
function iterate(value) {
  if (Array.isArray(value) || typeof value === "string") return value;
  if (value !== null && typeof value === "object") return Object.keys(value);
  throw new TypeError(`${JSON.stringify(value)} is not iterable`);
}

// Python's `str()` of a JSON scalar (a whole number is taken for an int: JSON.parse cannot tell `1.0`).
function jsonText(value) {
  if (typeof value === "string") return value;
  if (typeof value === "boolean") return value ? "True" : "False";
  if (typeof value === "number") return String(value);
  return JSON.stringify(value);
}

/**
 * The class of the net `name`, from `projectNetclasses`' assignments and patterns: assigned, else the first
 * pattern that is the name, matches it as a shell wildcard (`fnmatch`, either case) or as a regular
 * expression (either case), else `Default`.
 */
export function netclassOf(name, assigned, patterns) {
  if (assigned.has(name)) return assigned.get(name);
  for (const [pattern, netclass] of patterns) {
    if (pattern === name || fnmatchcase(name.toLowerCase(), pattern.toLowerCase())) return netclass;
    let expression;
    try {
      expression = new RegExp(`^(?:${pythonPattern(pattern)})$`, "i");
    } catch {
      continue; // Python's re.error: a pattern that is no expression is skipped
    }
    if (expression.test(name)) return netclass;
  }
  return "Default";
}

// The few spellings of Python's regular expressions JavaScript writes otherwise: named groups.
function pythonPattern(pattern) {
  return pattern.replace(/\(\?P</g, "(?<").replace(/\(\?P=(\w+)\)/g, "\\k<$1>");
}

const SPECIAL = /[\\^$.*+?()[\]{}|/]/u; // what `u` lets be escaped outside a class

/** Python's `fnmatch.fnmatchcase(name, pattern)`: `pattern` a shell wildcard (`*`, `?`, `[seq]`, `[!seq]`). */
export function fnmatchcase(name, pattern) {
  return new RegExp(`^${translate(pattern)}$`, "u").test(name);
}

// Python's fnmatch.translate (3.13), as a JavaScript expression of the same matches.
function translate(text) {
  const pat = Array.from(text); // Python indexes code points
  const n = pat.length;
  const out = [];
  let i = 0;
  const escape = (c) => (SPECIAL.test(c) ? `\\${c}` : c);
  while (i < n) {
    const c = pat[i];
    i += 1;
    if (c === "*") {
      if (out.at(-1) !== "[^]*") out.push("[^]*");
    } else if (c === "?") {
      out.push("[^]");
    } else if (c === "[") {
      let j = i;
      if (j < n && pat[j] === "!") j += 1;
      if (j < n && pat[j] === "]") j += 1;
      while (j < n && pat[j] !== "]") j += 1;
      if (j >= n) {
        out.push("\\[");
        continue;
      }
      let chunks;
      const stuff = pat.slice(i, j);
      if (!stuff.includes("-")) {
        chunks = [stuff];
      } else {
        chunks = [];
        let k = pat[i] === "!" ? i + 2 : i + 1;
        for (;;) {
          k = pat.indexOf("-", k);
          if (k < 0 || k >= j) break;
          chunks.push(pat.slice(i, k));
          i = k + 1;
          k += 3;
        }
        const chunk = pat.slice(i, j);
        if (chunk.length) chunks.push(chunk);
        else chunks[chunks.length - 1] = [...chunks.at(-1), "-"];
        for (let m = chunks.length - 1; m > 0; m -= 1) {
          // An empty range (z-a) matches nothing: Python joins its two ends away.
          if (chunks[m - 1].at(-1).codePointAt(0) > chunks[m][0].codePointAt(0)) {
            chunks[m - 1] = [...chunks[m - 1].slice(0, -1), ...chunks[m].slice(1)];
            chunks.splice(m, 1);
          }
        }
      }
      i = j + 1;
      // Each chunk's characters literal, the chunks joined by the ranges' hyphens.
      const body = chunks.map((chunk) => chunk.map((ch) => (ch === "\\" || ch === "-" || ch === "]" || ch === "[" || ch === "^" ? `\\${ch}` : ch)).join("")).join("-");
      const raw = chunks.map((chunk) => chunk.join("")).join("-");
      if (!raw) out.push("(?!)");
      else if (raw === "!") out.push("[^]");
      else if (raw[0] === "!") out.push(`[^${body.slice(1)}]`);
      else out.push(`[${body}]`);
    } else {
      out.push(escape(c));
    }
  }
  return out.join("");
}
