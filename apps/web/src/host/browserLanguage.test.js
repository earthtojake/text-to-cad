import assert from "node:assert/strict";
import test from "node:test";

import { browserLanguage, LANGUAGE_KEY } from "./browserLanguage.js";

function storage() {
  const held = new Map();
  return { held, getItem: key => (held.has(key) ? held.get(key) : null), setItem: (key, value) => held.set(key, String(value)), removeItem: key => held.delete(key) };
}

test("the person's language, where no server keeps it, is kept in the browser: read, chosen and cleared", () => {
  const kept = storage();
  const language = browserLanguage(kept);
  assert.equal(language.read(), null);
  language.write("ja");
  assert.equal(kept.held.get(LANGUAGE_KEY), "ja");
  // Another page of this viewer in the same browser reads the same choice.
  assert.equal(browserLanguage(kept).read(), "ja");
  language.write(null);
  assert.equal(kept.held.has(LANGUAGE_KEY), false);
  // A browser that refuses its storage keeps nothing, and the page goes on.
  const refused = () => { throw new DOMException("denied", "SecurityError"); };
  const blocked = browserLanguage({ getItem: refused, setItem: refused, removeItem: refused });
  blocked.write("ja");
  assert.equal(blocked.read(), null);
});
