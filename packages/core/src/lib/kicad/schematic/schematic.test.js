// What the schematic parity fixtures do not reach: the errors, the project file's oddities, and the traps of the
// port's helpers. Each expected answer is the engine's (`cad.engine.formats.kicad.schematic`, `schematic_plot`,
// `drawing_sheet`, `schematic_refs`, `refs`), as it answered them when this port was made.
import assert from "node:assert/strict";
import test from "node:test";

import { customDrawingSheet, plotSchematic } from "../schematic.js";
import { busMembers, isBusName, slots } from "./buses.js";
import { substitute } from "./drawingSheet.js";
import { colorOf } from "./items.js";
import { selectorOrNone, sheetSelector, str } from "./model.js";
import { Union } from "./nets.js";
import { joinPath, normalize, rootOf, withSuffix } from "./reader.js";
import { formatSheetSelector } from "../../schematicRefs.js";
import { parse } from "../sexpr.js";

const ONE = '(kicad_sch (version 1) (generator "g") (uuid "11"))';

test("a bus name's members and slots: vectors either way, groups holding vectors, Python's \\d, \\s and $", () => {
  assert.deepEqual(busMembers("X{D[1..0] CLK}"), ["X.D1", "X.D0", "X.CLK"]);
  assert.deepEqual(slots("X{D[1..0] CLK}"), [[["g", "D1"], "X.D1"], [["g", "D0"], "X.D0"], [["g", "CLK"], "X.CLK"]]);
  assert.deepEqual(busMembers("{SDA, SCL}"), ["SDA", "SCL"]);
  assert.deepEqual(busMembers("D[2..-1]x"), ["D2x", "D1x", "D0x", "D-1x"]);
  assert.deepEqual(slots("D[2..-1]x").map(([slot]) => slot), [["v", "2"], ["v", "1"], ["v", "0"], ["v", "-1"]]);
  assert.deepEqual(busMembers("N[0..1]\n"), ["N0", "N1"]); // Python's $ matches before a last newline
  assert.deepEqual(busMembers("{}"), []);
  assert.deepEqual(slots("plain"), [[["g", "plain"], "plain"]]); // a net name is its own one member
  assert.deepEqual(busMembers("A{B{C}}"), ["A{B{C}}"]);
  assert.deepEqual(busMembers("D[007..8]"), ["D7", "D8"]);
  assert.deepEqual(busMembers("E٣[1..2]"), ["E٣1", "E٣2"]);
  assert.deepEqual(busMembers("D[١..2]"), ["D1", "D2"]); // any script's digits are Python's ints
  assert.deepEqual(busMembers("W[99999999999999999999..99999999999999999999]"), ["W99999999999999999999"]);
  assert.deepEqual(["D[0..1]", "D[0..1]\n", "D[0..1]\n\n", "a b{c}", "{x}\x1c"].map(isBusName), [true, true, false, false, false]);
});

test("the project's drawing sheet, read as the engine reads the .kicad_pro", () => {
  const cases = [
    [null, ""], ["[]", ""], ["{}", ""], ['{"schematic": []}', ""], ['{"schematic": 5}', ""],
    ['{"schematic": {"page_layout_descr_file": 5}}', "5"], ['{"schematic": {"page_layout_descr_file": 1.5}}', "1.5"],
    ['{"schematic": {"page_layout_descr_file": true}}', "True"],
    ['{"schematic": {"page_layout_descr_file": "  a.kicad_wks\\u001c"}}', "a.kicad_wks"], ['{"schematic": null}', ""],
    ["nope", ""], ['{"schematic": {"page_layout_descr_file": ["a", {"b": null, "c": [false, 2.5]}]}}', "['a', {'b': None, 'c': [False, 2.5]}]"],
  ];
  for (const [project, expected] of cases) assert.equal(customDrawingSheet(project), expected, project);
  // Where the two differ: Python's json reads NaN (the engine says "nan"), JSON.parse refuses the file.
  assert.equal(customDrawingSheet('{"schematic": {"page_layout_descr_file": NaN}}'), "");
});

test("the drawing sheet's variables: an unknown one stays as written", () => {
  assert.equal(substitute("a ${X} ${Y} ${} ${", new Map([["X", "1"], ["", "e"]])), "a 1 ${Y} e ${");
});

test("a colour as Python formats it: truncated, upper case, a sign kept; a clear one is none", () => {
  assert.deepEqual(colorOf([null, -5, 300, 17.9, 0.5]), ["#-512C11", 0.5]);
  assert.deepEqual(colorOf([null, -0.5, 0, 255, 1]), ["#0000FF", 1]);
  assert.deepEqual(colorOf([null, 1, 2, 3, 0]), [null, 1]);
});

test("references as the engine's selector_or_none and format_sheet_selector write them", () => {
  const cases = [["R1", "2", "#R1.2", "#R1"], ["R1", "1.5", null, "#R1"], ["#PWR1", "1", null, null], ["1P", "1", null, null],
    ["R1", "", null, "#R1"], ["R-1", "A+", "#R-1.A+", "#R-1"]];
  for (const [ref, pad, pin, part] of cases) {
    assert.equal(selectorOrNone("pad", { ref, pad }), pin);
    assert.equal(selectorOrNone("part", { ref }), part);
  }
  assert.equal(sheetSelector("/A\x1cB/"), '#sheet:"/A\\u001cB/"'); // Python's whitespace
  assert.equal(sheetSelector("/A﻿B/"), "#sheet:/A﻿B/");
  assert.equal(sheetSelector("Power"), "#sheet:/Power/");
  assert.equal(sheetSelector("/a,b/"), '#sheet:"/a,b/"');
  // schematicRefs' twin reads JavaScript's \s: where it parts from the engine's.
  assert.equal(formatSheetSelector("/A\x1cB/"), "#sheet:/A\x1cB/");
});

test("str() of an atom: a float as Python writes it, a list where an atom should be as its repr", () => {
  const node = parse('(x 1 1.0 2e3 "q" sym (at 1.5 "it\'s" -0))');
  assert.deepEqual([1, 2, 3, 4, 5, 6].map((index) => str(node, index)),
    ["1", "1.0", "2000.0", "q", "sym", `[Sym('at'), 1.5, "it's", 0]`]);
  assert.throws(() => str(node, 7), RangeError);
});

test("paths as pathlib joins and names them", () => {
  assert.equal(normalize("./a//b/../c.kicad_sch"), "a/c.kicad_sch");
  assert.equal(normalize("../../x"), "../../x");
  assert.equal(normalize("/../x"), "/x");
  assert.equal(joinPath("sub", "../child.kicad_sch"), "child.kicad_sch");
  assert.equal(joinPath("sub", "/abs/child.kicad_sch"), "/abs/child.kicad_sch");
  assert.equal(joinPath("", "c.kicad_sch"), "c.kicad_sch");
  assert.equal(withSuffix("p/.kicad_pro", ".kicad_sch"), "p/.kicad_pro.kicad_sch"); // a dotfile has no suffix
  assert.equal(withSuffix("a.b.kicad_pro", ".kicad_sch"), "a.b.kicad_sch");
  assert.equal(withSuffix("/x.", ".kicad_sch"), "/x..kicad_sch");
  const files = new Map([["b.kicad_pro", ""], ["a.kicad_pro", ""], ["b.kicad_sch", ""], ["s/c.kicad_sch", ""], ["s/c.kicad_pro", ""]]);
  assert.equal(rootOf("x.kicad_sch", files), "b.kicad_sch"); // the first project with a root sheet
  assert.equal(rootOf("s/x.kicad_sch", files), "s/c.kicad_sch");
  assert.equal(rootOf("t/x.kicad_sch", files), "t/x.kicad_sch");
});

test("the union keeps the engine's roots: a joined key goes under the first's root", () => {
  const union = new Union();
  union.join("a", "b");
  union.join("c", "a");
  assert.equal(union.find("b"), "c");
  assert.equal(union.parent.get("b"), "c"); // compressed, as the engine's recursion leaves it
});

test("a file's text is read as Python's read_text reads it: \\r\\n and \\r are newlines", () => {
  const text = '(kicad_sch (version 20250114) (generator "eeschema") (paper "A4")\n  (text "two\nlines" (at 10 10 0) (effects (font (size 1 1))) (uuid "a1"))\n)\n';
  const lf = plotSchematic({ root: "a.kicad_sch", files: { "a.kicad_sch": text } });
  const crlf = plotSchematic({ root: "a.kicad_sch", files: { "a.kicad_sch": text.replaceAll("\n", "\r\n") } });
  const cr = plotSchematic({ root: "./a.kicad_sch", files: { "a.kicad_sch": text.replaceAll("\n", "\r") } });
  assert.deepEqual(crlf, lf);
  assert.deepEqual(cr, lf);
  assert.equal(lf.sheets[0].layers.find((layer) => layer.id === "notes").items[0].text, "two\nlines");
});

test("what the engine refuses, refused with its words", () => {
  const plot = (files, root, options = {}) => () => plotSchematic({ root, files, ...options });
  assert.throws(plot({ "a.txt": ONE }, "a.txt"), { message: "a.txt is not a KiCad schematic (.kicad_sch)" });
  assert.throws(plot({ "a.kicad_sch": ONE }, "b.kicad_sch"), { message: "b.kicad_sch does not exist" });
  assert.throws(plot({ "a.kicad_sch": "(kicad_sch (x" }, "a.kicad_sch"),
    { message: "a.kicad_sch is not a readable KiCad schematic: 2 list(s) never closed" });
  assert.throws(plot({ "a.kicad_sch": "(kicad_pcb)" }, "a.kicad_sch"), { message: "a.kicad_sch is not a KiCad schematic: it is a kicad_pcb" });
  const self = '(kicad_sch (sheet (at 0 0) (size 1 1) (property "Sheetname" "Me") (property "Sheetfile" "a.kicad_sch")))';
  assert.throws(plot({ "a.kicad_sch": self }, "a.kicad_sch"), { message: "the sheet Me (a.kicad_sch) contains itself" });
  assert.throws(plot({ "a.kicad_sch": ONE }, "a.kicad_sch", { sheets: ["/Nope/", "/", "Zed"] }),
    { message: "a.kicad_sch has no sheet /Nope/, /Zed/; its sheets are /" });
  const twice = '(kicad_sch (sheet (at 0 0) (size 1 1) (property "Sheetname" "S") (property "Sheetfile" "b.kicad_sch")) '
    + '(sheet (at 0 0) (size 1 1) (property "Sheetname" "S") (property "Sheetfile" "b.kicad_sch")))';
  assert.throws(plot({ "a.kicad_sch": twice, "b.kicad_sch": ONE }, "a.kicad_sch", { sheets: ["/S/"] }),
    { message: "a.kicad_sch has no sheet ; its sheets are /, /S/, /S/" });
});
