// The places a kernel document's derived pieces are looked for in, nearest first (`derivedStore.js`): the page's own
// store (its memory, the browser's), then the document's (a stand-in here), a piece at a time; a piece found is kept
// in every place nearer, one the page derived in all of them; and a place that cannot answer answers nothing.
import assert from "node:assert/strict";
import test from "node:test";

import { createDerivedStore, derivedJsonBytes, derivedJsonValue } from "./derivedStore.js";
import { createXbfCache } from "./xbfCache.js";

const bytes = text => new TextEncoder().encode(text).buffer;
const text = buffer => (buffer === undefined ? undefined : new TextDecoder().decode(buffer));
let made = 0;
const pageCache = () => createXbfCache({ core: `derived-store-${(made += 1)}`, indexedDB: null });

/** A document's store over `held` (by `producer/kind/id`): every read and write it was asked, in `asked`. */
function remote(held = {}, { name = "disk", writes = true } = {}) {
  const asked = [];
  return {
    asked, held, name,
    async read(producer, kind, ids) {
      asked.push(["read", producer, kind, [...ids]]);
      return ids.map(id => held[`${producer}/${kind}/${id}`]);
    },
    ...(writes ? { async write(producer, kind, entries) {
      asked.push(["write", producer, kind, entries.map(([id]) => id)]);
      for (const [id, value] of entries) held[`${producer}/${kind}/${id}`] = value;
    } } : {}),
  };
}

test("each piece is looked for on its own, nearest place first, and the document's store is asked only for what the page's lacks", async () => {
  const cache = pageCache();
  const disk = remote({ "m1/mesh/b@t": bytes("disk b"), "m1/mesh/c@t": bytes("disk c"), "m1/mesh/a@t": bytes("disk a, never read") });
  const store = createDerivedStore({ producer: "m1", cache, remote: disk });
  await cache.put("mesh", "a@t", bytes("page a"));
  const found = await store.find("mesh", ["a@t", "b@t", "none@t", "c@t"]);
  assert.deepEqual(found.values.map(text), ["page a", "disk b", undefined, "disk c"]);
  assert.deepEqual(found.from, ["memory", "disk", undefined, "disk"]);
  assert.deepEqual(disk.asked, [["read", "m1", "mesh", ["b@t", "none@t", "c@t"]]], "one read, of the pieces the page's store lacks");
  // What the disk held is the page's from then on: asked again, it is read from there, and the disk is asked for
  // the one nothing holds alone. Nothing found is written back to the place that held it.
  disk.asked.length = 0;
  const again = await store.find("mesh", ["b@t", "none@t", "c@t"]);
  assert.deepEqual([again.values.map(text), again.from], [["disk b", undefined, "disk c"], ["memory", undefined, "memory"]]);
  assert.deepEqual(disk.asked, [["read", "m1", "mesh", ["none@t"]]]);
  assert.equal(text(await store.get("mesh", "b@t")), "disk b");
  assert.deepEqual(await store.find("mesh", []), { values: [], from: [] });
});

test("a piece the page derived is kept in every place; one a store may not be written to is kept in the page's alone", async () => {
  const cache = pageCache();
  const disk = remote();
  const store = createDerivedStore({ producer: "m1", cache, remote: disk });
  store.put("structure", "xbf:v1:arm", bytes("{}"));
  store.putMany("mesh", [["a@t", bytes("a")], ["b@t", bytes("b")]]);
  store.putMany("mesh", []);
  await cache.flush();
  assert.deepEqual(disk.asked, [["write", "m1", "structure", ["xbf:v1:arm"]], ["write", "m1", "mesh", ["a@t", "b@t"]]]);
  assert.deepEqual([text(await cache.get("structure", "xbf:v1:arm")), text(await cache.get("mesh", "b@t"))], ["{}", "b"]);
  assert.equal(text(disk.held["m1/mesh/a@t"]), "a");
  // A store with no `write` (one a page may only read) is never written to, and is read as any other.
  const readOnly = remote({ "m1/mesh/z@t": bytes("z") }, { name: "bucket", writes: false });
  const other = createDerivedStore({ producer: "m1", cache: pageCache(), remote: readOnly });
  other.put("mesh", "y@t", bytes("y"));
  assert.deepEqual((await other.find("mesh", ["y@t", "z@t"])).from, ["memory", "bucket"]);
  assert.deepEqual(readOnly.asked, [["read", "m1", "mesh", ["z@t"]]]);
});

test("a place that fails, or answers what is no piece, answers nothing: never an error of the document's", async () => {
  const failing = { name: "disk", read: async () => { throw new Error("the viewer is away"); }, write: async () => { throw new Error("away"); } };
  const store = createDerivedStore({ producer: "m1", cache: pageCache(), remote: failing });
  assert.deepEqual(await store.find("mesh", ["a@t"]), { values: [undefined], from: [undefined] });
  store.put("mesh", "a@t", bytes("a"));
  assert.equal(text(await store.get("mesh", "a@t")), "a", "kept in the page's own all the same");
  // Anything but bytes under a piece's name (an older page's value in the browser, a store's odd answer) is none.
  const cache = pageCache();
  await cache.put("fact", "k1/face/1", { kind: "face", ordinal: 1 });
  const odd = remote({ "m1/fact/k2/face/1": "text", "m1/fact/k3/face/1": new Uint8Array(2) });
  const mixed = createDerivedStore({ producer: "m1", cache, remote: odd });
  assert.deepEqual(await mixed.find("fact", ["k1/face/1", "k2/face/1", "k3/face/1"]), { values: [undefined, undefined, undefined], from: [undefined, undefined, undefined] });
  // With no place at all, nothing is held and nothing fails.
  const none = createDerivedStore({ producer: "m1" });
  none.put("mesh", "a@t", bytes("a"));
  assert.deepEqual(await none.find("mesh", ["a@t"]), { values: [undefined], from: [undefined] });
  // A document's store is asked under the module that derived a piece: with none named, it is not asked at all.
  const unnamed = remote({ "/mesh/a@t": bytes("a") });
  const without = createDerivedStore({ producer: "", cache: pageCache(), remote: unnamed });
  without.put("mesh", "b@t", bytes("b"));
  assert.deepEqual([(await without.find("mesh", ["a@t"])).values, unnamed.asked], [[undefined], []]);
});

test("a piece that is a value is its JSON's bytes, and bytes that are no value are none", () => {
  const fact = { kind: "face", ordinal: 2, area: 12.5 };
  const kept = derivedJsonBytes(fact);
  assert.ok(kept instanceof ArrayBuffer);
  assert.deepEqual(derivedJsonValue(kept), fact);
  for (const none of [undefined, bytes('{"kind":'), bytes("7"), bytes("null"), { kind: "face" }, new Uint8Array(2)]) {
    assert.equal(derivedJsonValue(none), undefined);
  }
});
