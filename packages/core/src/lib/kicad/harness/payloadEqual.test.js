import assert from "node:assert/strict";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";

import { assertPayloadEqual, payloadDifference } from "./payloadEqual.js";

test("numbers are equal as doubles, as JSON carries them: 1.0 is 1 and -0.0 is 0, and nothing is near enough", () => {
  const engine = JSON.parse('{"w":1.0,"r":-0.0,"at":[0.1,1e-05],"n":4}');
  assert.equal(payloadDifference({ w: 1, r: 0, at: [0.1, 0.00001], n: 4 }, engine), null);
  const off = payloadDifference({ w: 1, r: 0, at: [0.1 + 1e-17 + 2e-17, 0.00001], n: 4 }, engine);
  assert.equal(off.path, "$.at[0]");
  assert.match(off.why, /off by/);
});

test("the keys must stand in the engine's order, and none may be missing or extra", () => {
  const engine = { t: "poly", pts: [], w: 0.1 };
  assert.match(payloadDifference({ pts: [], t: "poly", w: 0.1 }, engine).why, /order differs/);
  assert.match(payloadDifference({ t: "poly", pts: [] }, engine).why, /missing w/);
  assert.match(payloadDifference({ t: "poly", pts: [], w: 0.1, net: "GND" }, engine).why, /extra net/);
});

test("the path names the layer and the item where two payloads part", () => {
  const engine = { sheets: [{ layers: [{ id: "F.Cu", items: [{ t: "path", w: 0.25 }] }] }] };
  const found = payloadDifference({ sheets: [{ layers: [{ id: "F.Cu", items: [{ t: "path", w: 0.2 }] }] }] }, engine);
  assert.equal(found.path, "$.sheets[0].layers[0](F.Cu).items[0](path).w");
});

test("what JSON cannot carry is refused, not skipped", () => {
  for (const bad of [undefined, Number.NaN, Infinity, new Map(), new Float64Array(2), 1n]) {
    assert.ok(payloadDifference({ a: bad }, { a: 1 }), String(bad));
  }
  assert.match(payloadDifference([1, , 3], [1, 2, 3]).why, /hole/); // eslint-disable-line no-sparse-arrays
  assert.match(payloadDifference([1, 2], [1, 2, 3]).why, /2 elements where the engine has 3/);
  assert.match(payloadDifference({ a: "1" }, { a: 1 }).why, /string where the engine has a number/);
});

test("assertPayloadEqual reads the engine's bytes and names both values where they part", () => {
  const folder = mkdtempSync(path.join(tmpdir(), "payload-equal-"));
  try {
    const file = path.join(folder, "x.plot.json");
    writeFileSync(file, '{"schemaVersion":4,"sheets":[{"width":40.0}]}\n');
    assertPayloadEqual({ schemaVersion: 4, sheets: [{ width: 40 }] }, file);
    assertPayloadEqual('{"schemaVersion":4,"sheets":[{"width":40}]}', file);
    assert.throws(() => assertPayloadEqual({ schemaVersion: 4, sheets: [{ width: 41 }] }, file),
      /\$\.sheets\[0\]\.width: 41 is not 40[^]*port: {3}41[^]*engine: 40/);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
