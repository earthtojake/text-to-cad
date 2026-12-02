// A project's net classes read as the engine's _NetClasses reads them, where its JSON is odd: Python's float() of text,
// a class named by a number, and a bad value that ends the reading (the classes before it stand). The answers are the
// engine's (plot._NetClasses over the same text).
import assert from "node:assert/strict";
import test from "node:test";

import { parse } from "../sexpr.js";
import { NetClasses } from "./copperRules.js";

const tree = parse('(kicad_pcb (net_class Old "" (clearance 0.25) (via_drill 0.5) (add_net A)))');
const classes = (project) => Object.fromEntries(new NetClasses(tree, JSON.stringify(project)).classes);

test("a class's numbers are Python's float() of what the project holds, until one is not a number", () => {
  const read = classes({ net_settings: { classes: [
    { name: "S", clearance: " 1_0.5 ", via_drill: "inf", microvia_drill: true }, { name: 7, clearance: "-.5e1" },
    { name: "Bad", clearance: "x" }, { name: "After", clearance: 1 }] } });
  assert.deepEqual(read, { Old: [0.25, 0.5, 0.1], S: [10.5, Infinity, 1], 7: [-5, 0.3, 0.1] });
  assert.deepEqual(classes({ net_settings: { classes: [null, { name: "" }, { name: "N", clearance: null }, { name: "L", clearance: [1] }, { name: "M" }] } }),
    { Old: [0.25, 0.5, 0.1], N: [0.2, 0.3, 0.1] });
});

test("classes that are no list, a project that is no object or no JSON: the board's own classes alone", () => {
  for (const project of [{ net_settings: { classes: { Default: 1 } } }, { net_settings: { classes: "abc" } }, { net_settings: { classes: 5 } }, [1]]) {
    assert.deepEqual(classes(project), { Old: [0.25, 0.5, 0.1] });
  }
  const unread = new NetClasses(tree, "not json");
  assert.deepEqual(Object.fromEntries(unread.classes), { Old: [0.25, 0.5, 0.1] });
  assert.equal(unread.clearance("A"), 0.25); // a KiCad 5 board's own member
  assert.equal(unread.clearance(null), 0.2);
  assert.equal(unread.viaDrill("X", true), 0.1);
});
