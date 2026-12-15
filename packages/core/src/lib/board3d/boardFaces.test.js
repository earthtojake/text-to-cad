import assert from "node:assert/strict";
import test from "node:test";

import { faceRaster, faceTransform, faceUv, faceView } from "./boardFaces.js";

test("a face's raster keeps to its budget and the GPU's largest texture, and maps the sheet onto it, mirrored from the back", () => {
  const sheet = { x: 0, y: 0, width: 300, height: 100 };
  const raster = faceRaster(sheet, { maxPixels: 3_000_000, maxSize: 16384 });
  assert.ok(raster.width * raster.height <= 3_000_000);
  assert.equal(raster.width, 3000);
  assert.equal(raster.scale, 10);
  const clamped = faceRaster(sheet, { maxPixels: 3_000_000, maxSize: 2048 });
  assert.equal(clamped.width, 2048);
  assert.ok(clamped.height <= 2048);
  assert.deepEqual(faceTransform({ x: 2, y: 3 }, 10), { scale: 10, offsetX: -20, offsetY: -30 });
  assert.deepEqual(faceUv([30, 25], sheet, "top"), [0.1, 0.75]);
  assert.deepEqual(faceUv([30, 25], sheet, "bottom"), [0.9, 0.75]);
});

test("a face draws the Display from its own side", () => {
  const sheet = { x: 0, y: 0, width: 10, height: 10, layers: [{ id: "F.Cu", kind: "copper", side: "front", items: [] }, { id: "B.Cu", kind: "copper", side: "back", items: [] }] };
  const display = { mode: "board", side: "top", poured: true, others: "shown" };
  assert.equal(faceView(display, sheet, "bottom").side, "bottom");
  assert.equal(faceView(display, sheet, "top").side, "top");
});
