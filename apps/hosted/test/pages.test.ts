import { createExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { pageHeaders, pageMark, reportLink } from "../src/pages/viewer";
import worker from "../src/worker";
import { account, call, pushed, refusal } from "./hosted";

const ID = "AbCdEfGhIjKlMnOpQrSt_-";
// What a build's index.html begins with: a script inline in its head, its assets relative to it.
const INDEX = "<!doctype html><html><head><script>globalThis.__cadChunkIds={}</script><meta charset=\"UTF-8\">"
  + "<script type=\"module\" src=\"./assets/index.js\"></script></head><body><div id=\"root\"></div></body></html>";
/** The bindings with a viewer built into them: `index.html` as `html` says. */
const withViewer = (html = INDEX) => ({ ...env, ASSETS: { fetch: async () => new Response(html, {
  headers: { "Content-Type": "text/html", ETag: "\"built\"", "Content-Length": String(html.length) } }) } }) as unknown as typeof env;

describe("the viewer's pages", () => {
  const ADA = "adapages000000000000000";
  const BOB = "bobpages000000000000000";
  /** Ada's document and the share of another of hers: their ids. */
  async function made() {
    await account(ADA);
    await account(BOB);
    const document = (await pushed(ADA, "pages/own.xbf", [["own.xbf", "a document of hers"]])).entry.id;
    await pushed(ADA, "pages/shared.xbf", [["shared.xbf", "a shared document"]]);
    const share = (await (await call("/v1/shares", { method: "POST", as: ADA, body: { source: "pages/shared.xbf" } }))
      .json<{ id: string }>()).id;
    return { document, share };
  }

  it("opens a document at /p/<id> for the browser signed in to its account alone, and to no other says it is there", async () => {
    const { document } = await made();
    const page = await call(`/p/${document}`, { headers: { "Cad-Test-Session": ADA }, bindings: withViewer() });
    expect(page.status).toBe(200);
    expect(await page.text()).toBe(INDEX.replace("<head>", `<head><base href="/">${pageMark("document")}`));
    // The cookie chose it: no shared cache keeps it, and a browser keeps it for that cookie alone.
    expect([page.headers.get("Cache-Control"), page.headers.get("Vary")]).toEqual(["private, no-cache", "Cookie"]);
    // Not signed in, an id that is a document's and one that is nothing's answer the same page: not found, with the
    // sign-in that comes back here. A bearer token is no browser's session.
    const anonymous = async (id: string, headers: Record<string, string> = {}) => {
      const answer = await call(`/p/${id}`, { headers, bindings: withViewer() });
      return { status: answer.status, type: answer.headers.get("Content-Type"), cache: answer.headers.get("Cache-Control"),
        vary: answer.headers.get("Vary"), body: await answer.text() };
    };
    const own = await anonymous(document);
    expect(own.status).toBe(404);
    expect(own.type).toBe("text/html; charset=utf-8");
    expect([own.cache, own.vary]).toEqual(["private, no-store", "Cookie"]);
    expect(own.body).toContain(`<a\nhref="/signin?next=%2Fp%2F${document}">sign in</a>`);
    expect(await anonymous(ID)).toEqual({ ...own, body: own.body.replaceAll(document, ID) });
    expect(await anonymous(document, { "Cad-Test-Account": ADA })).toEqual(own);
    // Signed in to another account, her document and an id that is nothing's answer alike too, with no sign-in.
    const signedIn = async (id: string) => {
      const answer = await call(`/p/${id}`, { headers: { "Cad-Test-Session": BOB }, bindings: withViewer() });
      return { status: answer.status, cache: answer.headers.get("Cache-Control"), vary: answer.headers.get("Vary"),
        body: await answer.text() };
    };
    const hers = await signedIn(document);
    expect(hers.status).toBe(404);
    expect([hers.cache, hers.vary]).toEqual(["private, no-store", "Cookie"]);
    expect(hers.body).not.toContain("/signin?next=");
    expect(await signedIn(ID)).toEqual({ ...hers, body: hers.body.replaceAll(document, ID) });
    // There is no other page of a document: /d/<id> is nothing.
    await refusal(await call(`/d/${document}`, { headers: { "Cad-Test-Session": ADA }, bindings: withViewer() }), 404, "not_found");
  });

  it("opens a share for anyone, with the link to report it, and its zip is still its zip", async () => {
    const { share } = await made();
    // Whoever asks, signed in or not, the same page: the session has no part in a share's.
    const pages = await Promise.all(([{}, { "Cad-Test-Session": BOB }, { "Cad-Test-Session": ADA }] as Record<string, string>[]).map(async (headers) => {
      const page = await call(`/p/${share}`, { headers, bindings: withViewer() });
      expect(page.status).toBe(200);
      return { headers: [...page.headers], html: await page.text() };
    }));
    expect(pages[1]).toEqual(pages[0]);
    expect(pages[2]).toEqual(pages[0]);
    const html = pages[0].html;
    const page = { headers: new Headers(pages[0].headers) };
    // Marked as a share's: an engine serves its own page of a document at /p/<id> too, and marks none.
    expect(html).toBe(INDEX.replace("<head>", `<head><base href="/">${pageMark("share")}`)
      .replace("</body>", `${reportLink(`/p/${share}`)}</body>`));
    expect(pageMark("share")).toBe('<meta name="cad-page" content="share">');
    expect(reportLink(`/p/${ID}`)).toContain(`<a class="cad-report" href="/report?share=%2Fp%2F${ID}" rel="nofollow">Report</a>`);
    // It stands where nothing of the viewer does: the view's bottom-right corner in a wide window; in a narrower one,
    // whose bottom is Quick Edit's, the view's top-right under the navbar, the viewer's corner control lowered clear of it.
    const style = /<style>([^<]*)<\/style>/.exec(reportLink(`/p/${ID}`))![1];
    expect(style).toMatch(/^\.cad-report\{position:fixed;right:8px;bottom:8px;z-index:1;/);
    expect(style).toContain("@media (max-width:719.98px){:root{--cad-viewport-corner-top:30px}.cad-report{bottom:auto;top:48px}}");
    expect(style).toContain("@media (max-width:599.98px){.cad-report{top:56px}}");
    expect(style).not.toMatch(/left:/);
    expect(page.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    // The same page whatever the cookie: not private, and varying on nothing.
    expect(page.headers.get("Cache-Control")).toBe("no-cache");
    expect(page.headers.get("Vary")).toBeNull();
    expect(page.headers.get("ETag")).toBeNull();
    expect(page.headers.get("Content-Security-Policy")).toBe((await pageHeaders(html, { base: true }))["Content-Security-Policy"]);
    expect((await call(`/p/${share}.zip`)).status).toBe(200);
    // A share no one made is no zip.
    await refusal(await call(`/p/${ID}.zip`), 404, "not_found");
    // A share's page is /p/<id> and nothing else: no other path of one segment and an id is a share's.
    await refusal(await call(`/s/${share}`, { bindings: withViewer() }), 404, "not_found");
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
    const { share } = await made();
    // No viewer is built into the tests' Worker.
    await refusal(await call(`/p/${share}`), 404, "not_found");
    await refusal(await call(`/p/${share}`, { bindings: withViewer("<!doctype html><body></body>") }), 404, "not_found");
  });
});

describe("the Terms of Use and the Privacy Policy", () => {
  /** The page's text, its style, markup and entities taken out. */
  const text = (html: string) => html.replace(/<style>[^<]*<\/style>/g, " ").replace(/<[^>]*>/g, " ").replace(/&#(\d+);/g, (_, code) => String.fromCharCode(Number(code)));
  const DOCUMENTS = [
    { path: "/terms", title: "Terms of Use", other: "/privacy",
      sections: ["accounts", "your-content", "acceptable-use", "copyright", "privacy", "disclaimers",
        "limitation-of-liability", "termination", "governing-law", "contact", "dispute-resolution"] },
    { path: "/privacy", title: "Privacy Policy", other: "/terms",
      sections: ["personal-information-we-collect", "how-we-use", "retention", "how-we-share", "your-choices",
        "international-transfer", "children", "contact", "state-privacy-rights", "european-users", "legal-bases",
        "cookies", "cookie-choices"] },
  ];

  it("serves each on the service's address and on staging's, as one of its pages, with its date and sections", async () => {
    for (const origin of ["https://cad.fun", "https://staging.cad.fun"]) {
      for (const { path, title, other, sections } of DOCUMENTS) {
        const answer = await worker.fetch(new Request(`${origin}${path}`), env, createExecutionContext());
        expect(answer.status, `${origin}${path}`).toBe(200);
        expect(answer.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
        expect(answer.headers.get("Content-Security-Policy")).toMatch(/^default-src 'none'; style-src 'unsafe-inline'/);
        expect(answer.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
        const html = await answer.text();
        expect(html).toContain(`<title>${title} · cad.fun</title>`);
        expect(html).toContain(`<h1>${title}</h1>`);
        expect(html).toMatch(/Effective as of [^.<]+\. Last revised [A-Z][a-z]+ \d{1,2}, \d{4}\./);
        expect(html).toContain(`<a href="${other}">`);
        for (const id of sections) expect(html, `${path}#${id}`).toMatch(new RegExp(`<h[23] id="${id}">`));
        // Every anchor is named once, and every link within the page lands on one.
        const ids = [...html.matchAll(/ id="([^"]+)"/g)].map((found) => found[1]);
        expect(new Set(ids).size).toBe(ids.length);
        for (const [, id] of html.matchAll(/href="#([^"]+)"/g)) expect(ids, `${path} links #${id}`).toContain(id);
        expect(html).toContain("mailto:contact@cad.fun");
      }
    }
  });

  it("leaves no blank of the templates they were written from", async () => {
    for (const { path } of DOCUMENTS) {
      const html = await (await call(path)).text();
      const words = text(html);
      expect(words, path).not.toMatch(/\[[^\]]*\]/);
      expect(words, path).not.toMatch(/\b(TODO|TBD|INSERT|ADD)\b|\[|\]|<mark>|\bCompany Name\b|company\.com|email@email|202\[/);
      expect(html, path).not.toMatch(/\*\*|\]\(|\{#/);
    }
  });

  it("links each other, and the Terms the acceptable use policy where its rules and notices are", async () => {
    const terms = await (await call("/terms")).text();
    expect(terms).toContain('<a href="/privacy">Privacy Policy</a>');
    expect(terms).toContain('<a href="/privacy#cookies">');
    // Twice in its own text, the pages' footer aside.
    const own = terms.slice(terms.indexOf("<main"), terms.indexOf("</main>"));
    expect(own.match(/<a href="\/acceptable-use">/g)?.length).toBe(2);
    expect((await (await call("/privacy")).text())).toContain('<a href="/terms">Terms of Use</a>');
  });

  it("answers no other method, and the sign-in page says what continuing agrees to", async () => {
    await refusal(await call("/privacy", { method: "POST" }), 405, "method_not_allowed");
    await refusal(await call("/terms", { method: "POST" }), 405, "method_not_allowed");
    const signin = await (await call("/signin")).text();
    expect(signin).toContain('By continuing you agree to the <a href="/terms">Terms</a> and acknowledge the '
      + '<a href="/privacy">Privacy Policy</a>.');
    expect(signin.indexOf("By continuing")).toBeGreaterThan(signin.lastIndexOf("</form>"));
  });
});
