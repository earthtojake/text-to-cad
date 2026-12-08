// A DXF read in the page: its drawing, read from the backend that makes it, its file never read.
import assert from "node:assert/strict";
import test from "node:test";

import { DOCUMENT_UNREADABLE } from "../xbf/unreadable.js";
import { DRAWING_SCHEMA_VERSION } from "./drawing.js";
import { loadDrawingDocument } from "./drawingDocument.js";

const DRAWING = { schemaVersion: DRAWING_SCHEMA_VERSION, units: null, bounds: [0, 0, 10, 5], layers: [], entities: [], fonts: [],
  primitives: [{ type: "lines", layer: "0", color: null, geometry: [[0, 0, 10, 5]] }], skipped: { "3DSOLID": 2 } };

/** A DXF as a backend gives one (`CadDocument`): its one file at its version, each read of it noted. */
function served({ version = "v1", name = "plan.dxf", derived = undefined } = {}) {
  const reads = [];
  return { reads, id: "d1", kind: "dxf", name, version, files: [{ name, size: 10, version }],
    read: async (file) => { reads.push(file); return new Uint8Array(10); }, ...(derived ? { derived } : {}) };
}

test("a DXF is read from what its backend makes of it alone: its file is not read", async () => {
  const asked = [];
  const answers = new Map([["dxf:v1:plan", new TextEncoder().encode(JSON.stringify(DRAWING)).buffer]]);
  const derived = { name: "disk", makes: true, async read(producer, kind, ids) {
    asked.push([producer, kind, [...ids]]);
    return ids.map(id => answers.get(id));
  } };
  const source = served({ derived });
  const read = await loadDrawingDocument(source);
  assert.deepEqual([read.payload, read.version], [DRAWING, "v1"]);
  assert.deepEqual(asked, [["", "drawing", ["dxf:v1:plan"]]], "by its file's version and stem");
  assert.deepEqual([source.reads, read.load.cached], [[], true]);
  // None of the version the page holds: it moved, and is opened again; one that is no drawing is unreadable.
  await assert.rejects(loadDrawingDocument(served({ version: "v2", derived })), { code: "cad-document-moved" });
  for (const answer of [{ ...DRAWING, schemaVersion: 3 }, "{\"schemaVersion\": 4, \"primitives\": NaN}", DRAWING.primitives]) {
    answers.set("dxf:v1:plan", new TextEncoder().encode(typeof answer === "string" ? answer : JSON.stringify(answer)).buffer);
    await assert.rejects(loadDrawingDocument(source),
      error => error.code === DOCUMENT_UNREADABLE && /^plan\.dxf cannot be read in this page/.test(error.message));
  }
  // A refusal of its backend's is the read's own.
  const refusal = Object.assign(new Error("plan.dxf is no drawing"), { code: DOCUMENT_UNREADABLE });
  await assert.rejects(loadDrawingDocument(served({ derived: { ...derived, read: async () => { throw refusal; } } })),
    error => error === refusal);
});

test("a DXF whose backend makes none of it is not read in the page", async () => {
  const source = served();
  await assert.rejects(loadDrawingDocument(source), /plan\.dxf is read from what its backend makes of it/);
  await assert.rejects(loadDrawingDocument(served({ version: "", derived: { name: "disk", makes: true, read: async () => [] } })),
    /backend makes none of it/, "nor one its backend gives no version");
  assert.deepEqual(source.reads, []);
});
