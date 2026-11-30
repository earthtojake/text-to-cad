// The JavaScript naming and text variables answer as the engine's (`names.parity.json`, which the engine's
// test_kicad_plot_parity.py writes and holds current).
import assert from "node:assert/strict";
import test from "node:test";

import { naturalSorted, netclassOf, projectNetclasses, unescapeNetName } from "../naming.js";
import { parse } from "../sexpr.js";
import { titleVariables } from "../textVariables.js";
import { harnessText } from "./fixtures.js";

const parity = JSON.parse(harnessText("names.parity.json"));

test("names sort in KiCad's natural order, the engine's: digits by value in any script, text by code point", () => {
  assert.deepEqual(naturalSorted(parity.natural.names), parity.natural.sorted);
});

test("a net's escaped name reads as KiCad shows it", () => {
  for (const [name, shown] of parity.unescapeNetName) assert.equal(unescapeNetName(name), shown, name);
});

test("a project's net classes, and the class of each net, are the engine's", () => {
  for (const { project, classes, of } of parity.netclasses) {
    const [assigned, patterns] = projectNetclasses(project);
    assert.deepEqual([Object.fromEntries(assigned), patterns], classes, project);
    assert.deepEqual(parity.nets.map((name) => netclassOf(name, assigned, patterns)), of, project);
  }
});

test("a text's variables are the engine's, in its order", () => {
  for (const { tree, fileName, project, values } of parity.titleVariables) {
    assert.deepEqual([...titleVariables(parse(tree), { fileName, project })], values, `${tree.slice(0, 40)} ${project}`);
  }
});
