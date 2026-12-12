/**
 * What the board port asks of an atom the way the engine's Python asks it, in one place: `str(node[i])` of
 * whatever is there (a list included), `atom == "name"` (a Sym or a quoted string of that text), and
 * `isinstance(atom, (int, float))`.
 *
 * Pure: no DOM, no Node.
 */
import { Sym, find, text } from "../sexpr.js";

/** Python's `str(node[index])`: an atom's text (`sexpr.text`), a list as a list's repr would never match a name. */
export function str(node, index) {
  const atom = node[index];
  if (Array.isArray(atom)) return `[${atom.map((_item, at) => (Array.isArray(atom[at]) ? "[...]" : str(atom, at))).join(", ")}]`;
  if (atom === null || atom === undefined) return "None";
  return text(node, index);
}

/** Python's `str(sexpr.value(node, name, fallback))`: the text of the child's first atom, else `fallback`. */
export function valueStr(node, name, fallback = null) {
  const child = find(node, name);
  if (child === null || child.length < 2) return fallback;
  return str(child, 1);
}

/** Python's `atom == name` for a text `name`: a Sym or a quoted string of that text (a Sym is a str there). */
export function eqText(atom, name) {
  return atom instanceof Sym ? atom.name === name : atom === name;
}

/** Python's `isinstance(atom, (int, float))` of a tree's atom. */
export function isNum(atom) {
  return typeof atom === "number";
}

/** A Sym or a quoted string as the string it is (Python's Sym is a str): its text. */
export function asString(atom) {
  return atom instanceof Sym ? atom.name : atom;
}

/** Python's `min(a, b)` and `max(a, b)` of two numbers: the first unless the second is beyond it. */
export const lesser = (a, b) => (b < a ? b : a);
export const greater = (a, b) => (b > a ? b : a);

/** Python's `list(dict.fromkeys(items))`: the items, each once, in their first order. */
export function unique(items) {
  return [...new Set(items)];
}

/** Python's tuple `==` of two points: element by element (or the one object). */
export function samePoint(a, b) {
  return a === b || (a[0] === b[0] && a[1] === b[1]);
}
