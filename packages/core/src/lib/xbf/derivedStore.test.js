// Where the core's read of a kernel document looks for a piece before it derives it (`derivedStore.js`): the
// document's own store (a stand-in here), under the module that reads it; and a store that cannot answer answers
// nothing.
import assert from "node:assert/strict";
import test from "node:test";

import { createDerivedStore } from "./derivedStore.js";

const bytes = text => new TextEncoder().encode(text).buffer;
const text = buffer => (buffer === undefined ? undefined : new TextDecoder().decode(buffer));

/** A document's store over `held` (by `producer/kind/id`): every read it was asked, in `asked`. */
function remote(held = {}, { name = "service" } = {}) {
  const asked = [];
  return {
    asked, held, name,
    async read(producer, kind, ids) {
      asked.push([producer, kind, [...ids]]);
      return ids.map(id => held[`${producer}/${kind}/${id}`]);
    },
  };
}

test("each piece is looked for in the document's store, under the module that reads it, in one read", async () => {
  const service = remote({ "m1/mesh/b@t": bytes("b"), "m1/mesh/c@t": bytes("c"), "m2/mesh/a@t": bytes("another module's") });
  const store = createDerivedStore({ producer: "m1", remote: service });
  const found = await store.find("mesh", ["a@t", "b@t", "c@t"]);
  assert.deepEqual(found.values.map(text), [undefined, "b", "c"]);
  assert.deepEqual(found.from, [undefined, "service", "service"]);
  assert.deepEqual(service.asked, [["m1", "mesh", ["a@t", "b@t", "c@t"]]]);
  assert.deepEqual(await store.find("mesh", []), { values: [], from: [] });
  assert.equal(service.asked.length, 1, "nothing asked of no names");
});

test("a store that fails, or answers what is no piece, answers nothing", async () => {
  const failing = { name: "service", read: async () => { throw new Error("offline"); } };
  assert.deepEqual((await createDerivedStore({ producer: "m1", remote: failing }).find("structure", ["s"])).values, [undefined]);
  const odd = { name: "service", read: async ids => ["text, not bytes", null] };
  assert.deepEqual((await createDerivedStore({ producer: "m1", remote: odd }).find("mesh", ["a", "b"])).values, [undefined, undefined]);
  // A module that cannot be named reads nothing there.
  const service = remote({ "/mesh/a": bytes("a") });
  assert.deepEqual((await createDerivedStore({ producer: "", remote: service }).find("mesh", ["a"])).values, [undefined]);
  assert.equal(service.asked.length, 0);
});
