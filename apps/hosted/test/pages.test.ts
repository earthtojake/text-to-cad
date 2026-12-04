import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { pageHeaders } from "../src/pages/viewer";
import { call, refusal } from "./hosted";

const ID = "AbCdEfGhIjKlMnOpQrSt_-";
// What a build's index.html begins with: a script inline in its head, its assets relative to it.
const INDEX = "<!doctype html><html><head><script>globalThis.__cadChunkIds={}</script><meta charset=\"UTF-8\">"
  + "<script type=\"module\" src=\"./assets/index.js\"></script></head><body><div id=\"root\"></div></body></html>";
/** The bindings with a viewer built into them: `index.html` as `html` says. */
const withViewer = (html = INDEX) => ({ ...env, ASSETS: { fetch: async () => new Response(html, {
  headers: { "Content-Type": "text/html", ETag: "\"built\"", "Content-Length": String(html.length) } }) } }) as unknown as typeof env;

describe("the viewer's pages", () => {
  it("opens a document only for the browser signed in, sending any other to sign in and back", async () => {
    for (const headers of [{}, { "Cad-Test-Account": "adapages000000000000000" }] as Record<string, string>[]) {
      const answer = await call(`/d/${ID}`, { headers, bindings: withViewer() });
      expect(answer.status).toBe(302);
      expect(answer.headers.get("Location")).toBe(`/signin?next=%2Fd%2F${ID}`);
    }
    const page = await call(`/d/${ID}`, { headers: { "Cad-Test-Session": "adapages000000000000000" }, bindings: withViewer() });
    expect(page.status).toBe(200);
    // Whose the document is, the page's own read says: the page is the same for every id.
    expect(await page.text()).toContain("<head><base href=\"/\"><script>");
    await refusal(await call("/d/short", { headers: { "Cad-Test-Session": "adapages000000000000000" } }), 404, "not_found");
  });

  it("opens a share for anyone, and its zip is still its zip", async () => {
    const page = await call(`/s/${ID}`, { bindings: withViewer() });
    expect(page.status).toBe(200);
    const html = await page.text();
    expect(html).toBe(INDEX.replace("<head>", "<head><base href=\"/\">"));
    expect(page.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(page.headers.get("Cache-Control")).toBe("no-cache");
    expect(page.headers.get("ETag")).toBeNull();
    expect(page.headers.get("Content-Security-Policy")).toBe((await pageHeaders(html, { base: true }))["Content-Security-Policy"]);
    // A share no one made is no zip.
    await refusal(await call(`/s/${ID}.zip`), 404, "not_found");
  });

  it("runs under one policy: its own origin, each inline script by its hash, its base its own", async () => {
    const policy = (await pageHeaders(INDEX, { base: true }))["Content-Security-Policy"];
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode("globalThis.__cadChunkIds={}")));
    expect(policy).toContain(`script-src 'self' 'wasm-unsafe-eval' 'sha256-${btoa(String.fromCharCode(...digest))}'`);
    expect(policy).toContain("connect-src 'self' data: blob:");
    expect(policy).toContain("base-uri 'self'");
    expect(policy).toContain("frame-ancestors 'none'");
    // The earlier share service's page sets no base: none is allowed there.
    expect((await pageHeaders(INDEX))["Content-Security-Policy"]).toContain("base-uri 'none'");
  });

  it("says the viewer is not there where none is deployed, or its page has no head", async () => {
    // No viewer is built into the tests' Worker.
    await refusal(await call(`/s/${ID}`), 404, "not_found");
    await refusal(await call(`/s/${ID}`, { bindings: withViewer("<!doctype html><body></body>") }), 404, "not_found");
  });
});
