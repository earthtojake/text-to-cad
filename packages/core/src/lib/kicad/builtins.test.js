// What the parity fixtures do not reach (geometry.parity.test.js holds round, %, repr, sum and hypot to the engine's).
import assert from "node:assert/strict";
import test from "node:test";

import { asciiDigits, compareText, digitValue, formatG, powInt, pyMax, pyMin, sortedBy, splitWords, strip, truthy } from "./builtins.js";

test("Python's strip takes Python's whitespace, or the characters given", () => {
  assert.equal(strip("\u001c\u0085 a b　\t"), "a b");
  assert.equal(strip("﻿a"), "﻿a"); // a byte order mark is no whitespace to Python
  assert.equal(strip("/ /power/ /", "/ "), "power");
  assert.deepEqual(splitWords(" SDA\u001cSCL\u00a0 RX "), ["SDA", "SCL", "RX"]);
  assert.deepEqual(splitWords(" \t"), []);
});

test("Python's truth: empty containers and zero are false", () => {
  assert.deepEqual([[], {}, "", 0, null, undefined, new Map()].map(truthy), [false, false, false, false, false, false, false]);
  assert.deepEqual([[0], { a: 1 }, " ", Number.NaN, -1].map(truthy), [true, true, true, true, true]);
});

test("Python's order: code points, tuples element by element, a stable sort that reverses stably too", () => {
  assert.equal(compareText("\u{1f600}", "￿"), 1); // UTF-16 alone would put the emoji first
  const items = [["b", 1], ["a", 2], ["c", 1]];
  assert.deepEqual(sortedBy(items, ([, n]) => n).map(([name]) => name), ["b", "c", "a"]);
  assert.deepEqual(sortedBy(items, ([, n]) => n, { reverse: true }).map(([name]) => name), ["a", "b", "c"]);
  assert.throws(() => sortedBy([1, "a"]), TypeError);
});

test("Python's min and max keep the first of equals, where Math.min takes -0 under 0", () => {
  assert.ok(Object.is(pyMin([0, -0]), 0) && Object.is(pyMax([-0, 0]), -0));
  assert.deepEqual(pyMin([[1, "x"], [0, "y"], [0, "z"]], ([n]) => n), [0, "y"]);
  assert.throws(() => pyMax([]), RangeError);
});

test("a power is rounded once from the exact value", () => {
  assert.equal(powInt(-91.28994924773346, 3), -760797.1848022292); // the exact cube, rounded (V8's ** is a bit off)
  assert.equal(powInt(0.5, 3), 0.125);
  assert.equal(powInt(3, 0), 1);
});

test("decimal digits of any script read as Python's int() reads them", () => {
  assert.equal(digitValue("٣"), 3);
  assert.equal(digitValue("²"), -1); // a superscript is no decimal digit
  assert.equal(asciiDigits("x١٠\u{1d7d9}"), "x101");
});

test("Python's .4g: half to even on the exact value, trailing zeros dropped, an exponent past the precision", () => {
  // 1.0625 is a tie, which toPrecision takes up; 1.0005 is just under its tie; 9.9995 just under too.
  const cases = [[1.0625, "1.062"], [1.0005, "1"], [9.9995, "9.999"], [9999.5, "1e+04"], [12, "12"], [8.94427191, "8.944"],
    [12345.6, "1.235e+04"], [0.0001234567, "0.0001235"], [0.00001234, "1.234e-05"], [-0, "-0"], [5e-324, "4.941e-324"]];
  for (const [value, text] of cases) assert.equal(formatG(value, 4), text);
});
