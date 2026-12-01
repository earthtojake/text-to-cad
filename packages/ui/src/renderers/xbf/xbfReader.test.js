import assert from "node:assert/strict";
import test from "node:test";
import { openingProgress } from "./xbfReader.js";

test("a STEP opened as a file starts on its import's first stage, the engine's own event; any other document is a read", () => {
  for (const [file, job] of [["/work/tom.step", "tom.step"], ["/work/TOM.STP", "TOM.STP"], ["/work/tom.step?v=2", "tom.step"], ["C:\\work\\tom.step", "tom.step"]]) {
    assert.deepEqual(openingProgress(file), { kind: "import", stage: "read", job, outputs: [], detail: "", done: 0, total: null, elapsedMs: 0 });
  }
  for (const file of ["/work/juno.xbf", "8c1f5a0e-1d3b-5d6e-9a7f-2b4c6d8e0f12", ""]) {
    assert.deepEqual(openingProgress(file), { phase: "read", label: "Opening document", done: 0, total: 0, determinate: false });
  }
});
