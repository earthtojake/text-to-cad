import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { lookEnvironment } from "./look.js";

/** A stand-in for the page's origin: what it was asked, and the answer it gives. */
function served(status, body = null) {
  const asked = [];
  const fetch = async (url, init = {}) => { asked.push({ url, ...init }); return new Response(body, { status }); };
  return { fetch, asked };
}

test("the look's environment image is the page's own file, the engine's studio, read with its origin's credentials alone and no referrer", async () => {
  const found = served(200, new Uint8Array([7, 8]));
  const controller = new AbortController();
  assert.deepEqual(new Uint8Array(await lookEnvironment({ fetch: found.fetch, signal: controller.signal })), new Uint8Array([7, 8]));
  const [asked] = found.asked;
  // The engine's own image, as the page's build takes it in: the one file, never a copy of it.
  const studio = fileURLToPath(new URL("../../../../packages/cad/src/cad/_engine/render/studio.hdr", import.meta.url));
  assert.equal(fileURLToPath(asked.url), studio);
  assert.ok(readFileSync(studio).subarray(0, 10).toString("latin1").startsWith("#?RADIANCE"));
  // An engine's page reads it as it reads its scripts, by the session cookie its origin holds, sent nowhere else.
  assert.equal(asked.credentials, "same-origin");
  assert.equal(asked.referrerPolicy, "no-referrer");
  assert.equal(asked.signal, controller.signal);
  await assert.rejects(lookEnvironment({ fetch: served(404).fetch }), error => error.status === 404);
});
