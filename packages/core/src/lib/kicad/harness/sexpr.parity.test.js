// The JavaScript reader reads every fixture into the engine's tree (`sexpr.parity.json`, which the engine's
// test_kicad_plot_parity.py writes and holds current): the same lists, Syms, strings, ints and floats.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { parse, SexprError, unescape } from "../sexpr.js";
import { FIXTURES, canonicalTree, harnessText, treeDigest } from "./fixtures.js";

const parity = JSON.parse(harnessText("sexpr.parity.json"));

test("every fixture file reads into the engine's tree", () => {
  assert.ok(Object.keys(parity.trees).length >= 8);
  for (const [file, digest] of Object.entries(parity.trees)) {
    assert.equal(treeDigest(readFileSync(new URL(file, FIXTURES), "utf8")), digest, file);
  }
});

test("atoms read as the engine reads them: ints, floats, Syms, strings, Python's whitespace and digits", () => {
  for (const { text, tree } of parity.atomCases) assert.deepEqual(canonicalTree(parse(text)), tree, JSON.stringify(text));
});

test("a quoted atom's escapes read as KiCad's reader reads them", () => {
  for (const { text, value } of parity.unescapeCases) assert.equal(unescape(text), value, JSON.stringify(text));
});

test("what the engine refuses is refused", () => {
  for (const text of parity.invalid) assert.throws(() => parse(text), SexprError, JSON.stringify(text));
});
