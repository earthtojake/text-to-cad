// The apps the consent page knows (src/pages/apps.json): each is named by where its redirect leads, and each
// picture it names is one the service serves, a file the build copies into its assets at /agents/.
// Run by `npm --prefix apps/hosted test`, after the Worker's tests.

import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { PICTURES } from "./site.mjs";

const known = JSON.parse(readFileSync(join(import.meta.dirname, "src", "pages", "apps.json"), "utf8"));

test("each known app's picture is a file the service serves", () => {
  const named = [...Object.values(known.hosts), ...Object.values(known.schemes)];
  assert.ok(named.length > 0);
  for (const name of named) {
    assert.match(name, /^[a-z0-9-]+$/);
    assert.ok(existsSync(join(PICTURES, `${name}.svg`)), `no picture ${name}.svg`);
  }
});

test("a known app is a host or a scheme as a redirect writes it, and nothing else", () => {
  assert.deepEqual(Object.keys(known).sort(), ["hosts", "schemes"]);
  for (const host of Object.keys(known.hosts)) {
    assert.equal(new URL(`https://${host}/`).hostname, host, host);
    assert.ok(host.includes("."), host);
  }
  for (const scheme of Object.keys(known.schemes)) {
    assert.match(scheme, /^[a-z][a-z0-9+.-]*$/);
    assert.ok(!["http", "https"].includes(scheme), scheme);
  }
});
