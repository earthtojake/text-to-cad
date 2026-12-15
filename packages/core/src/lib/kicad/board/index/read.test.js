// The readers' traps the fixtures do not reach; the answers are the engine's (board_index over the same text).
import assert from "node:assert/strict";
import test from "node:test";

import { parse } from "../../sexpr.js";
import { COPPER, canonicalCopper, itemId } from "./read.js";

test("a copper layer's name as Python's re.match reads it: any script's digits, and $ before a last newline", () => {
  assert.ok(COPPER.test("F.Cu\n") && COPPER.test("In١.Cu"));
  assert.ok(!COPPER.test("F.Cu\n\n") && !COPPER.test("X.Cu"));
});

test("KiCad 5's renamed copper under KiCad's names, an atom in the layer table kept as it is", () => {
  const tree = canonicalCopper(parse('(kicad_pcb (layers (0 top signal) junk (31 bot signal) (1 "In1.Cu" signal)) (segment (layer top)) (via (layers top bot)))'));
  const names = (node) => node.map((atom) => (Array.isArray(atom) ? names(atom) : typeof atom === "object" ? atom.name : atom));
  assert.deepEqual(names(tree), ["kicad_pcb", ["layers", [0, "F.Cu", "signal"], "junk", [31, "B.Cu", "signal"], [1, "In1.Cu", "signal"]],
    ["segment", ["layer", "F.Cu"]], ["via", ["layers", "F.Cu", "B.Cu"]]]);
});

test("an item's uuid: an all-digit tstamp padded to eight, a float or a negative number none, KiCad's nil none", () => {
  const cases = [["(a (uuid 1234))", "00001234"], ["(a (tstamp 12.5))", null], ['(a (uuid "00000000-0000-0000-0000-000000000000"))', null],
    ["(a (tstamp -5))", null], ['(a (uuid " AB-Cd "))', "ab-cd"], ['(a (uuid "x-1"))', null]];
  for (const [text, id] of cases) assert.equal(itemId(parse(text)), id, text);
});
