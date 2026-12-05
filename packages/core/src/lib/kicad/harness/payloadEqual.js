/**
 * When a payload the reader makes is its golden's: the equality the golden tests hold, and the first place two
 * payloads part.
 *
 * Equal means: the same JSON structure, every object's keys in the same order, every string the same, and
 * every number the same double. That is `JSON.stringify(actual)` byte for byte against the golden's bytes once
 * each of its numbers is spelt as JavaScript spells its value, so a golden the engine's Python wrote (until 0.12:
 * a float `1.0`, `-0.0`, `1e-05`, where JavaScript, which has one number type, writes `1`, `0`, `0.00001`) is
 * held as one the reader wrote (`scripts/generated/kicad-goldens.mjs`). No tolerance: the shared arithmetic is
 * held to the bit (`geometry.parity.test.js`). An object's keys are compared as a JavaScript object holds them,
 * which puts keys that read as array indices (`"2"`) first, as `JSON.parse` of a payload does in the viewer too.
 *
 * Test-only (under `harness/`, which the build leaves out): it reads files with Node.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const kind = (value) => (value === null ? "null" : Array.isArray(value) ? "array" : typeof value);

// What a part of `actual` is that JSON cannot carry, or null: an object no JSON could have made.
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
 * The first place `actual` (a payload as the reader made it) and `expected` (the golden, as `JSON.parse` reads
 * its bytes) part, by the rule above: `{ path, actual, expected, why }`, or null where they are equal.
 */
export function payloadDifference(actual, expected, path = "$") {
  const bad = notJson(actual);
  if (bad) return { path, actual, expected, why: `${bad} is not JSON` };
  if (kind(actual) !== kind(expected)) return { path, actual, expected, why: `a ${kind(actual)} where the golden has a ${kind(expected)}` };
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
      return { path, actual: actual.length, expected: expected.length, why: `${actual.length} elements where the golden has ${expected.length}` };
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
          : `key ${index} is ${mine[index]} where the golden has ${theirs[index]}: the keys' order differs`;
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
 * of the golden's bytes), by the rule above; the failure names the first JSON path where they part and both
 * values there.
 */
export function assertPayloadEqual(actual, expectedFile) {
  const expected = JSON.parse(readFileSync(expectedFile, "utf8"));
  const found = payloadDifference(typeof actual === "string" ? JSON.parse(actual) : actual, expected);
  if (found) {
    assert.fail(`${found.path}: ${found.why}\n  reader: ${show(found.actual)}\n  golden: ${show(found.expected)}\n  (${expectedFile})`);
  }
}
