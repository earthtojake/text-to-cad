import assert from "node:assert/strict";
import { after, test } from "node:test";

import { readFitClearance } from "./fitClearance.js";

// A view's frame and its canvas, as the DOM gives them to the fit: the frame's measures (`--cad-tools-bottom`, the strip's
// column and an inset under it; `--cad-quick-edit-reserve`, Quick Edit's top and an inset over it) on its root, and an
// open docked panel over the canvas's left edge, which the fit never reads.
const rect = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height });
function view({ strip = "", quickEdit = "", preview = false, height = 860 } = {}) {
  const panel = { getBoundingClientRect: () => rect(0, 40, 216, height) };
  const frame = {
    style: { "--cad-tools-bottom": strip, "--cad-quick-edit-reserve": quickEdit },
    getBoundingClientRect: () => rect(0, 40, 1400, height),
    querySelector: () => panel,
  };
  const canvas = {
    getBoundingClientRect: () => rect(0, 40, 1400, height),
    closest: selector => (selector === "[data-preview-view]" ? (preview ? {} : null) : selector === "[data-slot=cad-file-view]" ? frame : null),
  };
  return canvas;
}
const realStyle = globalThis.getComputedStyle;
globalThis.getComputedStyle = element => ({ getPropertyValue: name => element.style?.[name] ?? "" });
after(() => { globalThis.getComputedStyle = realStyle; });

test("a fit's room: under the strip and over Quick Edit, each with its inset, and nothing for an open panel", () => {
  assert.deepEqual(readFitClearance(view({ strip: "64px", quickEdit: "68px" })), { top: 64, bottom: 68 });
  // The panel open or not, the same: a fit is never pushed by it.
  assert.equal(Object.hasOwn(readFitClearance(view({ strip: "64px", quickEdit: "68px" })), "left"), false);
});

test("no strip or Quick Edit measured (a compact host, Preview, a picture outside a frame): the whole view", () => {
  assert.deepEqual(readFitClearance(view()), { top: 0, bottom: 0 });
  assert.deepEqual(readFitClearance(view({ strip: "64px", quickEdit: "68px", preview: true })), { top: 0, bottom: 0 });
  assert.deepEqual(readFitClearance({ closest: () => null, getBoundingClientRect: () => rect(0, 0, 100, 100) }), { top: 0, bottom: 0 });
  assert.deepEqual(readFitClearance(null), { top: 0, bottom: 0 });
});

test("a short view keeps at least half its height for the model, the strip's and Quick Edit's shares kept", () => {
  const { top, bottom } = readFitClearance(view({ strip: "150px", quickEdit: "150px", height: 400 }));
  assert.equal(top + bottom, 200);
  assert.equal(top, bottom);
});
