/**
 * When a payload the port makes is the engine's: the equality the parity tests hold, and the first place two
 * payloads part.
 *
 * Equal means: the same JSON structure, every object's keys in the same order, every string the same, and
 * every number the same double. That is `JSON.stringify(actual)` byte for byte against the engine's bytes once
 * each of the engine's numbers is spelt as JavaScript spells its value: Python writes a float `1.0` (and `-0.0`,
 * `1e-05`) where JavaScript, which has one number type, writes `1` (`0`, `0.00001`), and which of the payload's
 * numbers are Python's ints (`schemaVersion`, `unrouted`, a zone's `priority`, a junction's `w: 0`) is nothing
 * the viewer can see. No tolerance: the shared arithmetic is the engine's to the bit (`geometry.parity.test.js`).
 * An object's keys are compared as a JavaScript object holds them, which puts keys that read as array indices
 * (`"2"`) first, as `JSON.parse` of the engine's bytes does in the viewer too.
 *
 * Test-only (under `harness/`, which the build leaves out): it reads files with Node.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const kind = (value) => (value === null ? "null" : Array.isArray(value) ? "array" : typeof value);

// What a part of `actual` is that JSON cannot carry, or null: an object the engine's JSON could not have made.
function notJson(value) {
  if (value === undefined) return "undefined";
  if (typeof value === "number" && !Number.isFinite(value)) return String(value);
  if (typeof value === "bigint" || typeof value === "function" || typeof value === "symbol") return typeof value;
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    const prototype = Object.getPrototypeOf(value);
    if (prototype !== Object.prototype && prototype !== null) return `a ${value.constructor?.name ?? "non-plain"} object`;
  }
  return null;
}

// A path's next step, named by what the element is where it says (a layer's id, an item's type).
function step(path, index, element) {
  const label = element && typeof element === "object" && !Array.isArray(element)
    ? (typeof element.id === "string" ? element.id : typeof element.t === "string" ? element.t : null) : null;
  return `${path}[${index}]${label ? `(${label})` : ""}`;
}

const show = (value) => {
  const text = value === undefined ? "undefined" : JSON.stringify(value);
  return text.length > 160 ? `${text.slice(0, 157)}...` : text;
};

/**
 * The first place `actual` (a payload as the port made it) and `expected` (the engine's, as `JSON.parse` reads
 * its bytes) part, by the rule above: `{ path, actual, expected, why }`, or null where they are equal.
 */
export function payloadDifference(actual, expected, path = "$") {
  const bad = notJson(actual);
  if (bad) return { path, actual, expected, why: `${bad} is not JSON` };
  if (kind(actual) !== kind(expected)) return { path, actual, expected, why: `a ${kind(actual)} where the engine has a ${kind(expected)}` };
  if (typeof expected === "number") {
    return actual === expected ? null : { path, actual, expected, why: `${actual} is not ${expected} (off by ${actual - expected})` };
  }
  if (Array.isArray(expected)) {
    for (let index = 0; index < Math.min(actual.length, expected.length); index += 1) {
      if (!(index in actual)) return { path: `${path}[${index}]`, actual: undefined, expected: expected[index], why: "a hole in an array" };
      const found = payloadDifference(actual[index], expected[index], step(path, index, expected[index]));
      if (found) return found;
    }
    if (actual.length !== expected.length) {
      return { path, actual: actual.length, expected: expected.length, why: `${actual.length} elements where the engine has ${expected.length}` };
    }
    return null;
  }
  if (kind(expected) === "object") {
    const mine = Object.keys(actual);
    const theirs = Object.keys(expected);
    for (let index = 0; index < Math.max(mine.length, theirs.length); index += 1) {
      if (mine[index] !== theirs[index]) {
        const missing = theirs.filter((key) => !mine.includes(key));
        const extra = mine.filter((key) => !theirs.includes(key));
        const why = missing.length || extra.length
          ? `keys ${missing.length ? `missing ${missing.join(", ")}` : ""}${missing.length && extra.length ? "; " : ""}${extra.length ? `extra ${extra.join(", ")}` : ""}`
          : `key ${index} is ${mine[index]} where the engine has ${theirs[index]}: the keys' order differs`;
        return { path, actual: mine, expected: theirs, why };
      }
    }
    for (const key of theirs) {
      const found = payloadDifference(actual[key], expected[key], `${path}.${key}`);
      if (found) return found;
    }
    return null;
  }
  return actual === expected ? null : { path, actual, expected, why: "not the same" };
}

/**
 * Assert `actual` (a payload object, or its JSON text) is the payload in `expectedFile` (a path or a file URL
 * of the engine's bytes), by the rule above; the failure names the first JSON path where they part and both
 * values there.
 */
export function assertPayloadEqual(actual, expectedFile) {
  const expected = JSON.parse(readFileSync(expectedFile, "utf8"));
  const found = payloadDifference(typeof actual === "string" ? JSON.parse(actual) : actual, expected);
  if (found) {
    assert.fail(`${found.path}: ${found.why}\n  port:   ${show(found.actual)}\n  engine: ${show(found.expected)}\n  (${expectedFile})`);
  }
}
