import assert from "node:assert/strict";
import test from "node:test";

import { VIEWPORT_STACK_BOTTOM, viewCornerLayout } from "./viewportLayout.js";

test("zoom follows the host's top-right corner offsets", () => {
  assert.deepEqual(viewCornerLayout(), { pill: {
    right: "calc(var(--cad-viewport-corner-right, 2px) + 6px)",
    top: "calc(14px + var(--cad-viewport-corner-top, 0px))"
  } });
  assert.equal(VIEWPORT_STACK_BOTTOM, "84px");
});
