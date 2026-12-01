// Every URL the file-view surface builds, at both origins it is ever built for:
// "" (the standalone viewer, served BY its own backend) and an absolute origin
// (a host embedding <CadFileView> against another `cad viewer`).
//
// The "" column is the regression guard that matters most: it is the shipping
// viewer, and every one of these must stay byte-identical to the root-relative
// URL that shipped before the origin existed.
import assert from "node:assert/strict";
import test from "node:test";

import {
  isAbsoluteViewerUrl,
  normalizeViewerOrigin,
  viewerOriginUrl,
} from "./origin.js";
import { cadApiUrl } from "../client/client.js";

const REMOTE = "http://127.0.0.1:3250";

test("normalizeViewerOrigin keeps the same-origin default empty", () => {
  assert.equal(normalizeViewerOrigin(undefined), "");
  assert.equal(normalizeViewerOrigin(""), "");
  assert.equal(normalizeViewerOrigin("   "), "");
  assert.equal(normalizeViewerOrigin(REMOTE), REMOTE);
  assert.equal(normalizeViewerOrigin(`${REMOTE}/`), REMOTE);
  assert.equal(normalizeViewerOrigin(`${REMOTE}//`), REMOTE);
});

test("viewerOriginUrl leaves root-relative URLs alone at the same origin", () => {
  assert.equal(viewerOriginUrl("", "/api/v1/documents"), "/api/v1/documents");
  assert.equal(viewerOriginUrl("", "/api/v1/look"), "/api/v1/look");
});

test("viewerOriginUrl prefixes a remote origin exactly once", () => {
  assert.equal(viewerOriginUrl(REMOTE, "/api/v1/documents"), `${REMOTE}/api/v1/documents`);
  assert.equal(viewerOriginUrl(REMOTE, "api/v1/documents"), `${REMOTE}/api/v1/documents`);
  // Applying it twice is a no-op: the URL is already absolute.
  assert.equal(
    viewerOriginUrl(REMOTE, viewerOriginUrl(REMOTE, "/api/v1/documents")),
    `${REMOTE}/api/v1/documents`,
  );
  assert.equal(viewerOriginUrl(REMOTE, ""), "");
});

test("isAbsoluteViewerUrl separates the two URL shapes", () => {
  assert.equal(isAbsoluteViewerUrl("/api/v1/local/files?path=x"), false);
  assert.equal(isAbsoluteViewerUrl(`${REMOTE}/api/v1/local/files?path=x`), true);
  assert.equal(isAbsoluteViewerUrl("https://example.test/a"), true);
  assert.equal(isAbsoluteViewerUrl(""), false);
});

test("cadApiUrl builds the catalog and artifact routes for both origins", () => {
  assert.equal(cadApiUrl("/api/v1/documents"), "/api/v1/documents");
  assert.equal(cadApiUrl("/api/v1/documents", { file: "STEP/arm.step" }), "/api/v1/documents?file=STEP%2Farm.step");
  assert.equal(
    cadApiUrl("/api/v1/artifact", { params: { file: "STEP/arm.step", force: "1" } }),
    "/api/v1/artifact?file=STEP%2Farm.step&force=1",
  );
  assert.equal(cadApiUrl("/api/v1/documents", { origin: REMOTE }), `${REMOTE}/api/v1/documents`);
  assert.equal(
    cadApiUrl("/api/v1/documents", { origin: `${REMOTE}/`, file: "STEP/arm.step" }),
    `${REMOTE}/api/v1/documents?file=STEP%2Farm.step`,
  );
  assert.equal(
    cadApiUrl("/api/v1/artifact", { origin: REMOTE, params: { file: "STEP/arm.step" } }),
    `${REMOTE}/api/v1/artifact?file=STEP%2Farm.step`,
  );
  assert.equal(cadApiUrl("/api/v1/server", { origin: REMOTE }), `${REMOTE}/api/v1/server`);
});
