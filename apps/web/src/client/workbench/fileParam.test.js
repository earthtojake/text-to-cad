import assert from "node:assert/strict";
import test from "node:test";

import { pageAddress, readDocumentId, readHomePlace } from "./fileParam.js";

const ID = "6f1c2a4e-1b2c-5d3e-8f4a-0123456789ab";

test("a page names its document by id in its path, /p/<id>, and every other path is the home", () => {
  assert.equal(readDocumentId(`/p/${ID}`), ID);
  assert.equal(readDocumentId(`/p/${ID}/`), ID);
  // The page's address of a release before /p/<id>, which the engine sends on to /p/<id>, is no document's here.
  assert.equal(readDocumentId(`/${ID}`), null);
  assert.equal(readDocumentId(`/d/${ID}`), null);
  assert.equal(readDocumentId(`/p/p/${ID}`), null);
  assert.equal(readDocumentId("/"), null);
  assert.equal(readDocumentId("/Users/me/a.step"), null);
  assert.equal(readDocumentId(`/p/${ID.toUpperCase()}`), null);
});

test("the home's query names its place: a project's page or Starred, and Recents for anything else", () => {
  assert.deepEqual(readHomePlace(""), { view: "recents" });
  assert.deepEqual(readHomePlace("?view=pinned&token=1.mac"), { view: "pinned" });
  assert.deepEqual(readHomePlace("?token=1.mac&project=p1"), { view: "project", project: "p1" });
  // A view the home does not have, an old link's query, and a place the home no longer has (Standalone, whose
  // documents are Recents' and the search's) are Recents.
  assert.deepEqual(readHomePlace("?view=trash&file=a.step"), { view: "recents" });
  assert.deepEqual(readHomePlace("?view=standalone&token=1.mac"), { view: "recents" });
});

test("each place and each document has its own address, beside what the page's address carries", () => {
  const carried = { search: "?view=pinned&debug=1&token=1800000000.mac", hash: "" };
  assert.equal(pageAddress({}, carried), "/?debug=1&token=1800000000.mac");
  assert.equal(pageAddress({ place: { view: "recents" } }, carried), "/?debug=1&token=1800000000.mac");
  assert.equal(pageAddress({ place: { view: "project", project: "p 1" } }, carried), "/?project=p+1&debug=1&token=1800000000.mac");
  // A document's page names no place, whatever the address it is linked from does.
  assert.equal(pageAddress({ id: ID, place: { view: "pinned" } }, { search: "?project=p1&token=1800000000.mac", hash: "" }), `/p/${ID}?token=1800000000.mac`);
  assert.equal(pageAddress({ place: { view: "pinned" } }, { search: "", hash: "" }), "/?view=pinned");
  // What it writes is what it reads.
  assert.deepEqual(readHomePlace(pageAddress({ place: { view: "project", project: "p 1" } }, carried).slice(1)), { view: "project", project: "p 1" });
});

test("a folder of a project has an address", () => {
  const carried = { search: "?project=old&path=gone&token=1800000000.mac", hash: "" };
  const deep = { view: "project", project: "p1", path: "housing/v 3" };
  const address = pageAddress({ place: deep }, carried);
  assert.equal(address, "/?project=p1&path=housing%2Fv+3&token=1800000000.mac");
  // What it writes is what it reads; the project's top names no folder.
  assert.deepEqual(readHomePlace(address.slice(1)), deep);
  assert.deepEqual(readHomePlace("?project=p1&path="), { view: "project", project: "p1" });
  assert.deepEqual(readHomePlace("?project=p1&path=/housing/"), { view: "project", project: "p1", path: "housing" });
  assert.equal(pageAddress({ place: { view: "project", project: "p1" } }, carried), "/?project=p1&token=1800000000.mac");
  // Pinned carries none, nor a document's page.
  assert.equal(pageAddress({ place: { view: "pinned" } }, carried), "/?view=pinned&token=1800000000.mac");
  assert.equal(pageAddress({ id: ID }, carried), `/p/${ID}?token=1800000000.mac`);
  assert.deepEqual(readHomePlace("?view=pinned&path=housing"), { view: "pinned" });
});
