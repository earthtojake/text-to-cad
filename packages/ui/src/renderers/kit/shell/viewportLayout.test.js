import assert from "node:assert/strict";
import test from "node:test";

import { DISPLAY_COLUMN_RIGHT, VIEWPORT_STACK_BOTTOM, ZOOM_BOTTOM_PX, displayColumnTop, viewCornerLayout } from "./viewportLayout.js";

// The corner is the view's top-right (the bottom row is Quick Edit's alone), its one control the camera's own: the axis
// balls or the cube, or a flat view's zoom, right-aligned on the chrome's inset (8px) and its middle on the tool strip's
// (8px down, 40px tall: 14px for a 28px control). The display column stands under it on the same right edge.
test("the corner stands at the top-right: the zoom on the strip's middle line, on the display column's right edge", () => {
  assert.equal(DISPLAY_COLUMN_RIGHT, "calc(var(--cad-viewport-corner-right, 2px) + 6px)");
  assert.deepEqual(viewCornerLayout(), { pill: { right: DISPLAY_COLUMN_RIGHT, top: "calc(14px + var(--cad-viewport-corner-top, 0px))" } });
  // The tool column stops clear of Quick Edit's row.
  assert.equal(VIEWPORT_STACK_BOTTOM, "84px");
});

test("the display column starts a fixed gap under the corner's control", () => {
  assert.equal(ZOOM_BOTTOM_PX, 42);
  assert.equal(displayColumnTop(ZOOM_BOTTOM_PX), "calc(50px + var(--cad-viewport-corner-top, 0px))");
  assert.equal(displayColumnTop(77.7), "calc(86px + var(--cad-viewport-corner-top, 0px))");
  // No corner control (a phone): the column takes the corner on the chrome's inset.
  assert.equal(displayColumnTop(0), "calc(8px + var(--cad-viewport-corner-top, 0px))");
});
