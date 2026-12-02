import assert from "node:assert/strict";
import test from "node:test";
import { adoptXbf, openingProgress } from "./xbfReader.js";

test("a STEP opened as a file starts on its import's first stage, the engine's own event; any other document is a read", () => {
  for (const [file, job] of [["/work/tom.step", "tom.step"], ["/work/TOM.STP", "TOM.STP"], ["/work/tom.step?v=2", "tom.step"], ["C:\\work\\tom.step", "tom.step"]]) {
    assert.deepEqual(openingProgress(file), { kind: "import", stage: "read", job, outputs: [], detail: "", done: 0, total: null, elapsedMs: 0 });
  }
  for (const file of ["/work/juno.xbf", "8c1f5a0e-1d3b-5d6e-9a7f-2b4c6d8e0f12", ""]) {
    assert.deepEqual(openingProgress(file), { phase: "read", label: "Opening document", done: 0, total: 0, determinate: false });
  }
});

test("a kernel document drawn tells the home how many part occurrences it holds, by its own file's version, and its reader's failure; a page with no engine tells nothing", () => {
  const changed = [];
  const workspace = { count: async (...args) => { changed.push(args); } };
  const failures = [];
  const drawn = { document: { structure: { instances: [{}, {}, {}] }, source: { fileVersion: "file-v1" },
    onCoreFailure: fail => { failures.push(fail); return () => {}; } } };
  // The document read: its version is its files' together, another than its own file's.
  const cad = { id: "6f1c2a4e-1b2c-5d3e-8f4a-00000000000a", version: "doc-v1", files: [{ name: "a.xbf", size: 1, version: "file-v1" }] };
  const fail = () => {};
  const undo = adoptXbf({ workspace })(drawn, cad, { fail });
  assert.deepEqual(changed, [["6f1c2a4e-1b2c-5d3e-8f4a-00000000000a", 3, "file-v1"]]);
  assert.deepEqual([failures, typeof undo], [[fail], "function"]);
  adoptXbf({ workspace: null })(drawn, cad, { fail });
  assert.equal(changed.length, 1);
});
