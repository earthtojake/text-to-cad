// An engine's kernel document as its client serves it: the source over the engine's routes (`<url>/source`, the
// version route), which the page reads it by and waits on.
import assert from "node:assert/strict";
import test from "node:test";

import { engineKernelDocument, readEngineXbf, waitForXbfVersion, xbfDocumentSource } from "./engineDocument.js";
import { engine } from "../lib/xbf/__fixtures__/served.js";

const STRUCTURE = { version: "1-1", prototypes: [], instances: [] };
const URL_BASE = "http://127.0.0.1:9/api/v1/documents/xbf/abc123";

test("an engine's document is read at its API URL: its bytes, then at once what the engine knows live of their version", async () => {
  const { asked, served } = engine({ structure: STRUCTURE, partOf: () => null });
  assert.deepEqual([served.doc, served.kind, served.name], ["abc123", "xbf", "abc123"]);
  const read = await served.read();
  assert.equal(read.version, "1-1");
  assert.deepEqual(read.live, { parameters: null });
  assert.deepEqual(asked, [`${URL_BASE}/source`, "http://127.0.0.1:9/api/v1/documents/abc123/version?after=&wait=0"],
    "the bytes and their version's answer: nothing else");
  asked.length = 0;
  const bare = await served.read({ live: false });
  assert.equal(bare.version, "1-1");
  assert.deepEqual(asked, [`${URL_BASE}/source`], "the bytes alone, where nothing live is wanted");
  // The engine's names for it win over the URL's spelling.
  const named = engineKernelDocument({ url: URL_BASE, fetch: async () => new Response(""), core: {}, doc: "other", kind: "step", name: "a" });
  assert.deepEqual([named.doc, named.kind, named.name], ["other", "step", "a"]);
  assert.throws(() => xbfDocumentSource("http://127.0.0.1:9/elsewhere"), /API URL/);
  assert.throws(() => xbfDocumentSource("http://127.0.0.1:9/api/doc/abc123"), /API URL/, "the engine's own vocabulary is no API URL");
  assert.throws(() => xbfDocumentSource("/api/v1/documents/xbf/abc123"), /API URL/, "a page-relative URL needs a page");
});

test("a document read under a page's origin is read under it, every read of it with the fetch it was read with", async () => {
  // A page whose client is on a path of its origin (the renderer harness's panes), every request absolute.
  const { served, asked } = engine({ structure: STRUCTURE, partOf: () => null, base: "http://cad.invalid/pane", version: { version: "9-9" } });
  await served.read();
  assert.equal((await served.next("1-1")).version, "9-9");
  assert.equal(asked.every(url => url.startsWith("http://cad.invalid/pane/api/v1/documents/")), true, asked.join(" "));
  // The viewer's own page: a page-relative URL, read against the page.
  globalThis.location = { href: "http://127.0.0.1:3245/?file=/models/a.step" };
  try {
    assert.deepEqual(xbfDocumentSource("/api/v1/documents/xbf/abc123"), { url: "http://127.0.0.1:3245/api/v1/documents/xbf/abc123",
      origin: "http://127.0.0.1:3245", base: "http://127.0.0.1:3245", doc: "abc123", kind: "xbf" });
  } finally {
    delete globalThis.location;
  }
});

test("a file written while it is read is read again: the bytes taken are the ones the engine's version names", async () => {
  const url = "http://127.0.0.1:9/api/v1/documents/xbf/live";
  // The engine's file: version 1 when the first read opens it, rewritten (version 2) while that read streams.
  let reads = 0;
  let version = "1";
  const fetch = async (address) => {
    if (address.endsWith("/source")) {
      reads += 1;
      const opened = version;
      if (reads === 1) version = "2";
      // A read the transport broke off (a tunnel part of another body) the second time.
      if (reads === 2) return { ok: true, headers: new Headers({ "x-cad-version": opened, etag: `"bytes-${opened}"` }), arrayBuffer: async () => { throw new TypeError("cad_http answered a part of another body"); } };
      return new Response(`bytes of ${opened}${reads === 1 ? " (torn)" : ""}`, { headers: { "x-cad-version": opened, etag: `"bytes-${opened}"` } });
    }
    return new Response(JSON.stringify({ version, parameters: [{ name: "w", writable: true }] }));
  };
  const read = await readEngineXbf(url, { fetch });
  assert.equal(new TextDecoder().decode(read.bytes), "bytes of 2");
  assert.equal(read.version, "2");
  assert.deepEqual(read.live, { parameters: [{ name: "w", writable: true }] }, "the facts are the bytes' version's");
  assert.equal(read.reads, 3);
  // One that never settles is taken after three reads, without facts: the next wait reads the version the engine has.
  let n = 0;
  const churning = async (address) => (address.endsWith("/source")
    ? new Response("x", { headers: { "x-cad-version": String((n += 1)), etag: `"1-2-${n}-${n}"` } })
    : new Response(JSON.stringify({ version: String(n + 1) })));
  const taken = await readEngineXbf(url, { fetch: churning });
  assert.deepEqual([taken.reads, taken.version, taken.live], [3, "3", { parameters: null, stale: true }]);
  // An engine's refusal is its answer, never read again.
  let asked = 0;
  await assert.rejects(readEngineXbf(url, { fetch: async () => { asked += 1; return new Response("{}", { status: 404 }); } }), error => error.status === 404);
  assert.equal(asked, 1);
});

test("the next version is waited on at the engine's version route, and with it the build writing the document", async () => {
  const { asked, served } = engine({ structure: STRUCTURE, partOf: () => null, version: { version: "9-9" } });
  assert.deepEqual(await served.next(STRUCTURE.version, { wait: 5 }),
    { version: "9-9", building: null, failed: null, progress: null, parameters: null });
  assert.match(asked.at(-1), /\/version\?after=1-1&wait=5$/);
  // A build of the document: its stage while it runs, its error once it fails, and the count to wait past.
  const frame = { phase: "body", label: "Building geometry", detail: "peg", done: 1, total: 2, determinate: true };
  const failed = { model: "bracket.py::bracket", error: "ValueError: no peg", progress: frame };
  for (const build of [{ building: frame, failed: null, progress: 3 }, { building: null, failed, progress: 4 }]) {
    const building = engine({ structure: STRUCTURE, partOf: () => null, version: { version: STRUCTURE.version, ...build } });
    assert.deepEqual(await building.served.next(STRUCTURE.version, { wait: 5, progress: 2 }),
      { version: STRUCTURE.version, parameters: null, ...build });
    assert.match(building.asked.at(-1), /\/version\?after=.*&wait=5&progress=2$/);
  }
});

test("a read the engine refuses carries its status: a 404 is a document the engine no longer holds", async () => {
  const gone = async () => new Response(JSON.stringify({ error: "not found" }), { status: 404, headers: { "content-type": "application/json" } });
  await assert.rejects(waitForXbfVersion(URL_BASE, "v1", { fetch: gone }), error => error.status === 404 && /answered 404 \(not found\)/.test(error.message));
});
