import assert from "node:assert/strict";
import test from "node:test";

import { underBase, viewerBase } from "./basePath.js";

/** A document whose `<base href>` is `href`, served at `address`: what the server writes, and where. */
const page = (href, address = "http://cad.local/6f1c2a4e-1b2c-5d3e-8f4a-000000000001") => ({
  baseURI: address,
  querySelector: () => (href === null ? null : { getAttribute: () => href }),
});

test("a page with no <base> is served at the root, whatever its own address", () => {
  // The page's address is its document's (`/<id>`): reading it as the base would name the id.
  assert.equal(viewerBase(page(null)), "/");
  assert.equal(viewerBase(page(null, "http://cad.local/")), "/");
  assert.equal(viewerBase(page(null, "about:blank")), "/");
});

test("a <base href> is the base, with its trailing slash", () => {
  assert.equal(viewerBase(page("/")), "/");
  assert.equal(viewerBase(page("/cad-viewer/")), "/cad-viewer/");
  assert.equal(viewerBase(page("/cad-viewer")), "/cad-viewer/");
  assert.equal(viewerBase(page("/a/b/cad/")), "/a/b/cad/");
});

test("no page, or one whose <base> is unreadable, is the root", () => {
  assert.equal(viewerBase(undefined), "/");
  assert.equal(viewerBase({}), "/");
  assert.equal(viewerBase(page("")), "/");
});

test("a path is asked under the base, and an absolute URL is left as it is", () => {
  assert.equal(underBase("/api/v1/server", "/"), "/api/v1/server");
  assert.equal(underBase("/api/v1/server", "/cad-viewer/"), "/cad-viewer/api/v1/server");
  assert.equal(underBase("api/v1/server", "/cad-viewer/"), "/cad-viewer/api/v1/server");
  // An address another origin holds is never rebased, so applying the base twice is a no-op.
  assert.equal(underBase("https://other.example/x", "/cad-viewer/"), "https://other.example/x");
});

test("the home is the base itself, not a doubled slash", () => {
  assert.equal(underBase("", "/"), "/");
  assert.equal(underBase("", "/cad-viewer/"), "/cad-viewer");
  assert.equal(underBase(null, "/cad-viewer/"), "/cad-viewer");
});
