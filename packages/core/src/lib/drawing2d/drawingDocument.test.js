// A DXF read in the page: its bytes from its document (any backend's), its drawing from the view core (a stand-in here, as every unit
// test's: `../xbf/__fixtures__/served.js`), the core let go once the drawing is in hand, and the drawing kept by the
// bytes it was made of.
import assert from "node:assert/strict";
import test from "node:test";

import { fakeCore, fixtureDxf } from "../xbf/__fixtures__/served.js";
import { createXbfCache } from "../xbf/xbfCache.js";
import { VIEW_CORE_UNAVAILABLE, VIEW_CORE_UNREADABLE } from "../xbf/viewCore.js";
import { DRAWING_SCHEMA_VERSION } from "./drawing.js";
import { loadDrawingDocument } from "./drawingDocument.js";

const DRAWING = { schemaVersion: DRAWING_SCHEMA_VERSION, units: null, bounds: [0, 0, 10, 5], layers: [], entities: [], fonts: [],
  primitives: [{ type: "lines", layer: "0", color: null, geometry: [[0, 0, 10, 5]] }], skipped: { "3DSOLID": 2 } };

/** A DXF as any backend gives one (`CadDocument`): its one file at its version, each read of it noted. */
function served(bytes, { version = "v1", name = "plan.dxf" } = {}) {
  const reads = [];
  return { reads, id: "d1", kind: "dxf", name, version, files: [{ name, size: bytes.byteLength, version }],
    read: async (file, { signal } = {}) => { reads.push(file); signal?.throwIfAborted(); return bytes.slice(); } };
}

test("a DXF's drawing is the core's, made as it opens the file, which is let go at once; the same bytes again are the cache's", async () => {
  const core = fakeCore({ partOf: () => { throw new Error("a drawing has no parts"); } });
  const cache = createXbfCache({ core: "drawings-1", indexedDB: null, memoryBytes: 2 ** 20 });
  const source = served(fixtureDxf(DRAWING));
  const first = await loadDrawingDocument(source, { core, cache });
  assert.deepEqual(first.payload, DRAWING);
  assert.equal(first.version, "v1");
  assert.equal(first.load.cached, false);
  assert.deepEqual(core.opened.map(({ format, stem }) => [format, stem]), [["dxf", "plan"]]);
  assert.deepEqual(core.asked, [["drawing"]]);
  assert.equal(core.held, 0, "the core's document let go once its drawing is in hand");
  const again = await loadDrawingDocument(source, { core, cache });
  assert.deepEqual(again.payload, DRAWING);
  assert.equal(again.load.cached, true);
  assert.equal(core.opened.length, 1, "the same bytes are drawn from the browser's cache, the core asked nothing");
  assert.equal(again.digest, first.digest);
});

test("an answer of the core's that is no drawing this page reads is refused as unreadable, and never kept", async () => {
  const core = fakeCore({ partOf: () => null });
  const cache = createXbfCache({ core: "drawings-2", indexedDB: null, memoryBytes: 2 ** 20 });
  for (const answer of [{ ...DRAWING, schemaVersion: 3 }, "{\"schemaVersion\": 4, \"primitives\": NaN}"]) {
    await assert.rejects(loadDrawingDocument(served(fixtureDxf(answer)), { core, cache }),
      error => error.code === VIEW_CORE_UNREADABLE && /^plan\.dxf cannot be read in this page/.test(error.message));
  }
  assert.equal(core.held, 0);
  await assert.rejects(loadDrawingDocument(served(fixtureDxf(DRAWING.primitives)), { core, cache: null }), { code: VIEW_CORE_UNREADABLE });
});

test("a page whose policy refuses the core is told so before the drawing's bytes are fetched", async () => {
  const refusal = Object.assign(new Error("This browser cannot run the viewer's CAD reader"), { code: VIEW_CORE_UNAVAILABLE, blocked: "wasm" });
  const core = { ...fakeCore({ partOf: () => null }), blocked: async () => refusal };
  const source = served(fixtureDxf(DRAWING));
  await assert.rejects(loadDrawingDocument(source, { core, cache: null }), error => error === refusal);
  assert.equal(source.reads.length, 0);
});

test("a drawing is kept before it is handed on: a page closed the moment it drew it has it; a store that fails costs nothing", async () => {
  const core = fakeCore({ partOf: () => null });
  let written = false;
  const slow = { get: async () => undefined, put: () => new Promise(resolve => setTimeout(() => { written = true; resolve(); }, 5)) };
  await loadDrawingDocument(served(fixtureDxf(DRAWING)), { core, cache: slow });
  assert.equal(written, true);
  const failing = { get: async () => undefined, put: async () => { throw new Error("QuotaExceededError"); } };
  assert.deepEqual((await loadDrawingDocument(served(fixtureDxf(DRAWING)), { core, cache: failing })).payload, DRAWING);
});
