// The page's store of bytes by name, where the browser gives it no database (Node has no IndexedDB, as an
// opaque-origin frame has none): memory alone, by kind and id under the store's name, oldest-used first out past its
// budget; and a database an earlier page kept what it derived of documents in, emptied as it opens.
import assert from "node:assert/strict";
import test from "node:test";

import { BROWSER_MEMORY_BUDGET_BYTES, browserMemoryBytes, createBrowserStore } from "./browserStore.js";

const bytes = size => new ArrayBuffer(size);

test("an entry is read back by its kind and id, and only under the store's name", async () => {
  const cache = createBrowserStore({ name: "core-1", indexedDB: null });
  assert.equal(await cache.store(), "memory");
  const mesh = bytes(8);
  cache.put("mesh", "k1@0.25-28.5", mesh);
  assert.equal(await cache.get("mesh", "k1@0.25-28.5"), mesh, "the same buffer: no copy in memory");
  assert.equal(await cache.get("fact", "k1@0.25-28.5"), undefined, "another kind is another entry");
  cache.putMany("fact", [["k1/face/1", { area: 1 }], ["k2/face/1", { area: 2 }]]);
  assert.deepEqual(await cache.getMany("fact", ["k2/face/1", "k3/face/1", "k1/face/1"]), [{ area: 2 }, undefined, { area: 1 }]);
  assert.deepEqual([cache.stats.hits, cache.stats.misses], [3, 2]);
  await cache.flush();
  // Another store names its entries apart: one it keeps is never read as this one's.
  assert.equal(await createBrowserStore({ name: "core-2", indexedDB: null }).get("mesh", "k1@0.25-28.5"), undefined);
  assert.throws(() => createBrowserStore({ indexedDB: null }), /is named/);
});

test("past its budget, the entries used longest ago go first; one larger than the budget is not kept", async () => {
  const cache = createBrowserStore({ name: "c", indexedDB: null, memoryBytes: 30 });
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

test("a database that refuses to open is a store in memory, never an error", async () => {
  const refusing = { open() { throw new DOMException("The operation is insecure.", "SecurityError"); } };
  const cache = createBrowserStore({ name: "c", indexedDB: refusing });
  assert.equal(await cache.store(), "memory");
  cache.put("mesh", "a", bytes(4));
  await cache.flush();
  assert.equal((await cache.get("mesh", "a"))?.byteLength, 4);
  const failing = { open() { const asked = {}; setTimeout(() => { asked.error = new Error("quota"); asked.onerror?.(); }, 0); return asked; } };
  const other = createBrowserStore({ name: "c", indexedDB: failing });
  assert.equal(await other.store(), "memory");
  // The page's memory is one: an entry is read by another store of the same name, never by another name's.
  assert.equal((await other.get("mesh", "a"))?.byteLength, 4);
  assert.equal(await createBrowserStore({ name: "d", indexedDB: failing }).get("mesh", "a"), undefined);
  cache.close();
});

test("the page's memory is one budget for every store it makes, and a store closed lets its own entries go alone", async () => {
  const before = browserMemoryBytes();
  const caches = Array.from({ length: 4 }, (_, at) => createBrowserStore({ name: `page-wide-${at}`, indexedDB: null }));
  // Each cache puts two thirds of the budget: together they hold the budget at most, however many there are.
  const share = Math.floor(BROWSER_MEMORY_BUDGET_BYTES / 3);
  for (const cache of caches) await cache.put("mesh", "big", new ArrayBuffer(share));
  assert.ok(browserMemoryBytes() <= BROWSER_MEMORY_BUDGET_BYTES, `${browserMemoryBytes()} bytes held, under the page's ${BROWSER_MEMORY_BUDGET_BYTES}`);
  assert.equal(await caches[0].get("mesh", "big"), undefined, "the oldest-used went first, whichever cache held it");
  assert.ok(await caches[3].get("mesh", "big") instanceof ArrayBuffer);
  const held = browserMemoryBytes();
  caches[3].close();
  assert.equal(browserMemoryBytes(), held - share, "its own entries alone");
  assert.ok(await caches[2].get("mesh", "big") instanceof ArrayBuffer, "another cache's stay");
  for (const cache of caches) cache.close();
  assert.ok(browserMemoryBytes() <= before, "nothing of theirs is left");
});

test("the database an earlier page kept what it derived in is emptied as it opens", async () => {
  const did = [];
  const database = {
    objectStoreNames: { contains: name => name === "entries" },
    deleteObjectStore(name) { did.push(`delete ${name}`); },
    createObjectStore(name) { did.push(`create ${name}`); return { createIndex(index) { did.push(`index ${index}`); } }; },
  };
  const indexedDB = {
    open(name, version) {
      did.push(`open ${name} ${version}`);
      const asked = { result: database };
      setTimeout(() => { asked.onupgradeneeded?.(); asked.onsuccess?.(); }, 0);
      return asked;
    },
  };
  const store = createBrowserStore({ name: "upgraded", indexedDB });
  assert.equal(await store.store(), "indexeddb");
  assert.deepEqual(did, ["open cad-view-cache 2", "delete entries", "create entries", "index used"]);
});
