import assert from "node:assert/strict";
import test from "node:test";

import { find, findAll, head, isFloat, isInt, isSym, isText, mapList, number, pair, parse, SexprError, Sym, text, value, valueText } from "./sexpr.js";

const tree = parse('(kicad_pcb (version 20240108) (at 1.5 -2 90.0) (layer "F.Cu" knockout) ("at" 9 9) (pad "1" smd) (pad 2 thru_hole) (gen 9.0))');

test("a Sym is one object per name, and nothing else makes one", () => {
  assert.equal(Sym.of("smd"), find(tree, "pad")[2]);
  assert.equal(`${Sym.of("smd")}`, "smd");
  assert.throws(() => new Sym("smd", new Map()), TypeError);
});

test("the reading helpers answer as the engine's: a quoted head counts for find, not for head", () => {
  assert.equal(head(tree), "kicad_pcb");
  assert.deepEqual(pair(find(tree, "at")), [1.5, -2]); // the first (at ...): a quoted "at" matches find too, as in Python
  assert.equal(findAll(tree, "at").length, 2);
  assert.equal(head(findAll(tree, "at")[1]), null);
  assert.equal(value(tree, "version"), 20240108);
  assert.equal(value(tree, "missing", "none"), "none");
  assert.equal(pair(null, [0, 0])[0], 0);
  assert.equal(number(Sym.of("x"), 7), 7);
});

test("Python's int and float stay apart where the engine tells them apart", () => {
  const at = find(tree, "at");
  assert.ok(isFloat(at, 1) && isInt(at, 2) && isFloat(at, 3));
  assert.deepEqual([text(at, 1), text(at, 2), text(at, 3)], ["1.5", "-2", "90.0"]);
  assert.equal(valueText(tree, "gen"), "9.0");
  const [first, second] = findAll(tree, "pad");
  assert.ok(isText(first, 1) && !isInt(first, 1) && isInt(second, 1) && text(second, 1) === "2");
  assert.ok(isSym(find(tree, "layer")[2], "knockout") && !isSym(find(tree, "layer")[1]));
  // A copy by mapList keeps them; a copy by spread does not.
  assert.ok(isFloat(mapList(at, (atom) => atom), 3));
  assert.ok(!isFloat([...at], 3));
  assert.throws(() => text(tree, 1), TypeError);
});

test("what is not one S-expression is refused, saying where", () => {
  assert.throws(() => parse('(a) (b)'), /more than one expression/);
  assert.throws(() => parse('(a "open)'), (error) => error instanceof SexprError && /offset 2/.test(error.message));
  assert.throws(() => parse("(a (b)"), /1 list\(s\) never closed/);
});
