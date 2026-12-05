/**
 * The fixtures as the tests and the goldens' writer read them (`scripts/generated/kicad-goldens.mjs`): each case of
 * `fixtures/index.json` with its files' text, and a tree as JSON that keeps what Python tells apart (as the engine's
 * Python recorded `sexpr.parity.json`'s, `canonical_tree`).
 *
 * Test-only (under `harness/`, which the build leaves out): it reads files with Node.
 */
import { createHash } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";

import { isFloat, parse, Sym } from "../sexpr.js";
import { floatRepr } from "../builtins.js";

export const FIXTURES = new URL("./fixtures/", import.meta.url);

/** A file of the harness as text, by its path under `harness/`. */
export function harnessText(path) {
  return readFileSync(new URL(path, new URL("./", import.meta.url)), "utf8");
}

/**
 * Every case of `fixtures/index.json`, of `kind` when given, with what the entry point takes and the file its
 * payload must equal: a board's `{ name, board, project }`, a schematic's `{ root, files, sheets, index }` (`files`
 * its folder's every KiCad file).
 */
export function parityCases(kind = null) {
  const { cases } = JSON.parse(readFileSync(new URL("index.json", FIXTURES), "utf8"));
  return cases.filter((item) => kind === null || item.kind === kind).map((item) => {
    const expected = new URL(item.expected, FIXTURES);
    if (item.kind === "board") {
      const text = (path) => (path === null ? null : readFileSync(new URL(path, FIXTURES), "utf8"));
      return { ...item, expected, input: { name: item.board.split("/").at(-1), board: text(item.board), project: text(item.project) } };
    }
    const folder = new URL(`${item.folder}/`, FIXTURES);
    const files = Object.fromEntries(readdirSync(folder).filter((name) => /\.kicad_(sch|pro)$/.test(name))
      .map((name) => [name, readFileSync(new URL(name, folder), "utf8")]));
    return { ...item, expected, input: { root: item.root, files, sheets: item.sheets, index: item.index } };
  });
}

/** The tree `parse` read, as JSON that keeps a Sym, a string, an int (its digits) and a float (Python's repr) apart. */
export function canonicalTree(node) {
  return node.map((atom, index) => {
    if (Array.isArray(atom)) return canonicalTree(atom);
    if (atom instanceof Sym) return { sym: atom.name };
    if (typeof atom === "string") return atom;
    return isFloat(node, index) ? { float: floatRepr(atom) } : { int: String(atom) };
  });
}

/** The sha256 of a text's canonical tree, as `sexpr.parity.json` records the engine's Python's. */
export function treeDigest(text) {
  return createHash("sha256").update(JSON.stringify(canonicalTree(parse(text))), "utf8").digest("hex");
}
