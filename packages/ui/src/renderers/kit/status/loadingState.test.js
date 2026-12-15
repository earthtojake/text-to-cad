import assert from "node:assert/strict";
import test from "node:test";
import { loadingProgress, viewerLoadingState } from "./loadingState.js";

test("opening counts real geometry work and an update preserves the prior view", () => {
  const progress = { phase: "geometry", label: "Loading geometry", done: 3, total: 8, determinate: true };
  const first = viewerLoadingState({ busy: true, progress });
  assert.equal(first.opening, true);
  assert.equal(first.progress.counts, "3/8");
  assert.equal(first.progress.percent, 38);
  const update = viewerLoadingState({ busy: true, previousView: true, progress });
  assert.equal(update.opening, false);
  assert.equal(update.updating, true);
  assert.equal(viewerLoadingState({ error: "failed", busy: true }).busy, false);
  assert.equal(viewerLoadingState({ error: { severity: "warning", blocking: false }, busy: true }).opening, true);
});

test("the view waits only on its own reads: nothing read is no wait, whatever builds the file", () => {
  assert.deepEqual(viewerLoadingState({ previousView: true }), viewerLoadingState({ previousView: true, editPending: true }));
  assert.equal(viewerLoadingState({ previousView: true }).busy, false);
  assert.equal("preview" in viewerLoadingState({}), false);
});

test("technical stages have a small vocabulary and uncounted waits never claim a fraction", () => {
  for (const phase of ["compile", "generate", "package", "Source ready", "finalize", "tessellating surfaces", "saving STEP", "module"]) {
    assert.ok(["Finding file", "Opening model", "Reading model", "Importing model", "Meshing parts", "Loading geometry", "Preparing view"].includes(loadingProgress({ phase }).label));
    assert.equal(loadingProgress({ phase }).percent, null);
  }
  assert.equal(loadingProgress({ phase: "geometry", total: 8, done: 8, determinate: true }, { preparing: true }).counts, "");
});

test("a loader names its STAGE in `phase`; its own label never has to be recognized", () => {
  // A description, then its meshes counted, then the scene built from them.
  assert.deepEqual(loadingProgress({ phase: "read", label: "Loading description", determinate: false }), { label: "Reading model", detail: "", counts: "", percent: null, connectionLost: null });
  assert.deepEqual(loadingProgress({ phase: "meshes", label: "Loading meshes", done: 7, total: 13, determinate: true }), { label: "Loading geometry", detail: "", counts: "7/13", percent: 54, connectionLost: null });
  assert.equal(loadingProgress({ phase: "view", label: "Building anything at all", determinate: false }).label, "Preparing view");
});

test("the engine's progress event is named by its key, for every kind, counted where its stage has units", () => {
  // One event for every job the engine runs (`cad/_engine/progress.py`): the page reads its kind and
  // stage and nothing of the engine's words, so the screen says each in the view's language.
  const event = (kind, stage, done, total, detail = "") => ({ kind, stage, job: "hand.py::hand", outputs: [], detail, done, total, elapsedMs: 42 });
  assert.deepEqual(loadingProgress(event("export", "write", 1, 2, "hand.step")),
    { label: "progress.export.write", detail: "hand.step", counts: "1/2", percent: 50, connectionLost: null });
  assert.deepEqual(loadingProgress(event("import", "read", 0, null, "tom.step (48.2 MB)")),
    { label: "progress.import.read", detail: "tom.step (48.2 MB)", counts: "", percent: null, connectionLost: null }, "a read cannot be counted ahead: no fraction");
  assert.equal(loadingProgress(event("export", "write", 0, 3, "arm.glb")).label, "progress.export.write");
  assert.equal(loadingProgress(event("snapshot", "draw", 0, null)).label, "progress.snapshot.draw");
  assert.deepEqual(loadingProgress(event("inspect-measure", "measure", 37, 256, "peg")),
    { label: "progress.inspect-measure.measure", detail: "peg", counts: "37/256", percent: 14, connectionLost: null });
  // The page's own words win while it is finding or preparing; a frame that only looks like an event is none.
  assert.equal(loadingProgress(event("import", "read", 0, null), { finding: true }).label, "Finding file");
  assert.equal(loadingProgress({ kind: "Build Model", stage: "body" }).label, "Opening model");
});

test("a file being imported reads as importing, and a cold open's meshing as meshing", () => {
  // The import's build, as cad labels its phases: reading the file, collecting its parts
  // (counted), storing them.
  assert.equal(loadingProgress({ phase: "compile" }).label, "Importing model");
  assert.equal(loadingProgress({ phase: "generate", label: "Importing STEP", detail: "Reading moonwatch.step (120.3 MB)" }).label, "Importing model");
  assert.deepEqual(
    loadingProgress({ phase: "package", label: "Importing STEP: collecting parts", done: 120, total: 256, determinate: true }),
    { label: "Importing model", detail: "", counts: "120/256", percent: 47, connectionLost: null });
  // "Reading model" is a read; a wait with nothing to say is opening.
  assert.equal(loadingProgress(null).label, "Opening model");
  assert.equal(loadingProgress({ phase: "waiting", label: "Waiting" }).label, "Opening model");
  // cad meshing what its store lacked, against reading meshes it already had.
  assert.deepEqual(loadingProgress({ phase: "meshing", label: "Meshing parts", done: 37, total: 256, determinate: true }),
    { label: "Meshing parts", detail: "", counts: "37/256", percent: 14, connectionLost: null });
  assert.equal(loadingProgress({ phase: "geometry", label: "Loading geometry", done: 37, total: 256, determinate: true }).label, "Loading geometry");
});

test("a long read in the page carries its Stop to the loading line", () => {
  const stop = () => {};
  assert.equal(loadingProgress({ phase: "read", detail: "42 s", stop }).stop, stop);
  assert.equal(loadingProgress({ kind: "import", stage: "read", detail: "42 s", stop }).stop, stop);
  assert.equal("stop" in loadingProgress({ phase: "read" }), false);
});
