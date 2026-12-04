// The page's cache of what the view core derives, where the browser gives it no store (Node has no IndexedDB, as an
// opaque-origin frame has none): memory alone, by kind and id under the core that made it, oldest-used first out past
// its budget. The browser suite reads a document again through IndexedDB.
import assert from "node:assert/strict";
import test from "node:test";

import { XBF_MEMORY_BUDGET_BYTES, createXbfCache, xbfMemoryBytes } from "./xbfCache.js";

const bytes = size => new ArrayBuffer(size);

test("an entry is read back by its kind and id, and only under the core that made it", async () => {
  const cache = createXbfCache({ core: "core-1", indexedDB: null });
  assert.equal(await cache.store(), "memory");
  const mesh = bytes(8);
  cache.put("mesh", "k1@0.25-28.5", mesh);
  assert.equal(await cache.get("mesh", "k1@0.25-28.5"), mesh, "the same buffer: no copy in memory");
  assert.equal(await cache.get("fact", "k1@0.25-28.5"), undefined, "another kind is another entry");
  cache.putMany("fact", [["k1/face/1", { area: 1 }], ["k2/face/1", { area: 2 }]]);
  assert.deepEqual(await cache.getMany("fact", ["k2/face/1", "k3/face/1", "k1/face/1"]), [{ area: 2 }, undefined, { area: 1 }]);
  assert.deepEqual([cache.stats.hits, cache.stats.misses], [3, 2]);
  await cache.flush();
  // Another build of the core names its entries apart: a mesh it made is never read as this one's.
  assert.equal(await createXbfCache({ core: "core-2", indexedDB: null }).get("mesh", "k1@0.25-28.5"), undefined);
  assert.throws(() => createXbfCache({ indexedDB: null }), /named by the core/);
});

test("past its budget, the entries used longest ago go first; one larger than the budget is not kept", async () => {
  const cache = createXbfCache({ core: "c", indexedDB: null, memoryBytes: 30 });
  cache.put("mesh", "a", bytes(10));
  cache.put("mesh", "b", bytes(10));
  cache.put("mesh", "c", bytes(10));
  await cache.get("mesh", "a"); // used now: "b" is the oldest
  cache.put("mesh", "d", bytes(10));
  assert.deepEqual((await cache.getMany("mesh", ["a", "b", "c", "d"])).map(found => found?.byteLength ?? null), [10, null, 10, 10]);
  cache.put("mesh", "huge", bytes(31));
  assert.equal(await cache.get("mesh", "huge"), undefined);
  assert.equal((await cache.get("mesh", "a"))?.byteLength, 10, "and it took nothing out");
});

test("a store that refuses to open is a cache in memory, never an error", async () => {
  const refusing = { open() { throw new DOMException("The operation is insecure.", "SecurityError"); } };
  const cache = createXbfCache({ core: "c", indexedDB: refusing });
  assert.equal(await cache.store(), "memory");
  cache.put("mesh", "a", bytes(4));
  await cache.flush();
  assert.equal((await cache.get("mesh", "a"))?.byteLength, 4);
  const failing = { open() { const asked = {}; setTimeout(() => { asked.error = new Error("quota"); asked.onerror?.(); }, 0); return asked; } };
  const other = createXbfCache({ core: "c", indexedDB: failing });
  assert.equal(await other.store(), "memory");
  // The page's memory is one: the same core's answer is read by another cache of it, never by another core's.
  assert.equal((await other.get("mesh", "a"))?.byteLength, 4);
  assert.equal(await createXbfCache({ core: "d", indexedDB: failing }).get("mesh", "a"), undefined);
  cache.close();
});

test("the page's memory is one budget for every cache it makes, and a cache closed lets its own entries go alone", async () => {
  const before = xbfMemoryBytes();
  const caches = Array.from({ length: 4 }, (_, at) => createXbfCache({ core: `page-wide-${at}`, indexedDB: null }));
  // Each cache puts two thirds of the budget: together they hold the budget at most, however many there are.
  const share = Math.floor(XBF_MEMORY_BUDGET_BYTES / 3);
  for (const cache of caches) await cache.put("mesh", "big", new ArrayBuffer(share));
  assert.ok(xbfMemoryBytes() <= XBF_MEMORY_BUDGET_BYTES, `${xbfMemoryBytes()} bytes held, under the page's ${XBF_MEMORY_BUDGET_BYTES}`);
  assert.equal(await caches[0].get("mesh", "big"), undefined, "the oldest-used went first, whichever cache held it");
  assert.ok(await caches[3].get("mesh", "big") instanceof ArrayBuffer);
  const held = xbfMemoryBytes();
  caches[3].close();
  assert.equal(xbfMemoryBytes(), held - share, "its own entries alone");
  assert.ok(await caches[2].get("mesh", "big") instanceof ArrayBuffer, "another cache's stay");
  for (const cache of caches) cache.close();
  assert.ok(xbfMemoryBytes() <= before, "nothing of theirs is left");
});
