import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { cadFunLogo } from "../src/pages/logo";
import { DISCORD_URL, GITHUB_URL } from "../src/pages/page";
import { ours } from "../src/pages/site";
import { signinPage } from "../src/pages/signin";
import { Browser, address, call as browserCall } from "./browser";
import { call, refusal } from "./hosted";

const CSS = "/site/cad-fun.0123456789abcdef.css";
const SCRIPT = "/site/cad-fun.fedcba9876543210.js";
// What the build writes: the stylesheet's link and the script's, then the page, its MCP server's address and its
// sign-in command production's.
const HEAD = `<link rel="stylesheet" href="${CSS}">\n<script src="${SCRIPT}" defer></script>\n`;
const LANDING = `${HEAD}<section><h1>Landing</h1><code>https://mcp.cad.fun/mcp</code>`
  + '<a href="https://claude.ai/customize/connectors?connectorUrl=https%3A%2F%2Fmcp.cad.fun%2Fmcp">Add</a>'
  + "<code>cad login https://cad.fun</code></section>";
const INSTALL = `${HEAD}<section><h1>Connect your agent</h1></section>`;
const GUIDE = '{"service":"cad.fun","address":"https://mcp.cad.fun/mcp","agents":[{"id":"x","steps":[{"text":"cad login https://cad.fun </script>"}]}]}';

// The command that signs a computer in to the service under test: cad's own remote needs no address.
const LOGIN = new URL(env.ORIGIN).origin === "https://cad.fun" ? "cad login" : `cad login ${new URL(env.ORIGIN).origin}`;

/** The bindings with the front pages built into the assets (or none), `origin` the MCP server's; what each asked of
 * them kept in `asked`. */
function withSite(asked: string[] = [], built = true, mcp = env.MCP_ORIGIN): typeof env {
  return { ...env, MCP_ORIGIN: mcp, ASSETS: { fetch: async (request: Request) => {
    const path = new URL(request.url).pathname;
    asked.push(path);
    const page = { "/site/landing.html": LANDING, "/site/install.html": INSTALL, "/site/connect.json": GUIDE,
      "/index.html": "<!doctype html><html><head><title>Viewer</title></head><body></body></html>" }[path];
    const type = path.endsWith(".json") ? "application/json" : "text/html";
    return page && built ? new Response(page, { headers: { "Content-Type": type } }) : new Response("Not Found", { status: 404 });
  } } } as unknown as typeof env;
}

/** The links of a page's footer, by their text. */
function footer(html: string): Record<string, string> {
  const nav = /<footer class="site-footer">([\s\S]*?)<\/footer>/.exec(html)?.[1] ?? "";
  return Object.fromEntries([...nav.matchAll(/<a href="([^"]+)">([^<]+)<\/a>/g)].map(([, href, text]) => [text, href]));
}

const FOOTER = { Terms: "/terms", Privacy: "/privacy", "Acceptable use": "/acceptable-use", Install: "/install",
  GitHub: GITHUB_URL, Discord: DISCORD_URL };

describe("the landing page", () => {
  it("shows a visitor the page the deploy built, in the service's header and footer, with the one script the deploy built", async () => {
    const asked: string[] = [];
    const answer = await call("/", { bindings: withSite(asked) });
    expect(answer.status).toBe(200);
    expect(asked).toEqual(["/site/landing.html"]);
    expect(answer.headers.get("Content-Type")).toBe("text/html; charset=utf-8");
    expect(answer.headers.get("Content-Security-Policy")).toBe("default-src 'none'; script-src 'self'; "
      + "style-src 'self' 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
    expect(answer.headers.get("X-Frame-Options")).toBe("DENY");
    expect(answer.headers.get("X-Content-Type-Options")).toBe("nosniff");
    expect(answer.headers.get("Referrer-Policy")).toBe("same-origin");
    expect(answer.headers.get("Cache-Control")).toBe("private, no-cache");
    const html = await answer.text();
    // The stylesheet and the script in the head, the page in the body, not the lines the fragment began with.
    expect(html).toContain(`<link rel="stylesheet" href="${CSS}"><script src="${SCRIPT}" defer></script>\n<body>`);
    expect(html).toContain('<main class="site-main site-wide"><section><h1>Landing</h1>');
    expect(html.match(/<script/gi)?.length).toBe(1);
    // The header: the mark, the C alone, leading home; then signing in, and getting started, which is the page's own
    // agents. The project's links are the footer's.
    expect(html).toContain('<header class="site-header site-front"><div class="site-bar">\n'
      + '<a class="site-home" href="/" aria-label="cad.fun home"><img class="cadfun-mark" '
      + 'src="/brand/cadfun-mark.svg" width="32" height="32" alt="cad.fun"></a>');
    // The browser's icons, the service's own files.
    expect(html).toContain('<link rel="icon" href="/brand/favicon.svg" type="image/svg+xml">');
    expect(html).not.toContain('class="site-icon"');
    expect(html).toContain('<a class="site-link" href="/signin?next=%2Fhome">Sign in</a>');
    expect(html).toContain('<a class="site-action" href="/#connect">Get started</a>');
    expect(footer(html)).toEqual(FOOTER);
  });

  it("sends a browser signed in to its dashboard, asking nothing of the assets", async () => {
    const asked: string[] = [];
    const answer = await call("/", { headers: { "Cad-Test-Session": "adasite000000000000000" }, bindings: withSite(asked) });
    expect(answer.status).toBe(302);
    expect(answer.headers.get("Location")).toBe("/home");
    expect(asked).toEqual([]);
    // A bearer token is no browser: it gets the page.
    expect((await call("/", { as: "adasite000000000000000", bindings: withSite() })).status).toBe(200);
  });

  it("knows the browser by the session a sign-in gave it", async () => {
    const browser = new Browser(withSite());
    expect((await browser.fetch("/")).status).toBe(200);
    await browser.signInByEmail(address());
    const home = await browser.fetch("/");
    expect(home.status).toBe(302);
    expect(home.headers.get("Location")).toBe("/home");
  });

  it("gives the MCP server's address as the Worker's own, in a link's query too, and the sign-in command its own", async () => {
    const html = await (await call("/", { bindings: withSite([], true, "https://mcp.staging.cad.fun") })).text();
    expect(html).toContain("<code>https://mcp.staging.cad.fun/mcp</code>");
    expect(html).toContain("connectorUrl=https%3A%2F%2Fmcp.staging.cad.fun%2Fmcp");
    expect(html).not.toContain("https://mcp.cad.fun");
    expect(html).not.toContain("mcp.cad.fun");
    expect(html).toContain(`<code>${LOGIN}</code>`);
    expect(ours("cad login https://cad.fun", { ...env, ORIGIN: "https://cad.fun" })).toBe("cad login");
    expect(ours("cad login https://cad.fun", { ...env, ORIGIN: "https://staging.cad.fun" })).toBe("cad login https://staging.cad.fun");
  });

  it("gives the home the guide the pages show, the Worker's own, as data its policy runs none of", async () => {
    const session = { "Cad-Test-Session": "adasite000000000000000" };
    const home = await call("/home", { headers: session, bindings: withSite([], true, "https://mcp.staging.cad.fun") });
    expect(home.status).toBe(200);
    const html = await home.text();
    const guide = /<script type="application\/json" id="cad-connect">([\s\S]*?)<\/script>/.exec(html)?.[1] ?? "";
    expect(JSON.parse(guide)).toEqual({ service: "cad.fun", address: "https://mcp.staging.cad.fun/mcp",
      agents: [{ id: "x", steps: [{ text: `${LOGIN} </script>` }] }] });
    // Data is not script: the policy names no hash for it.
    expect(home.headers.get("Content-Security-Policy")).not.toMatch(/script-src[^;]*'sha256-/);
    // A deploy with no front pages has no guide, whether its assets answer 404 or the viewer's page for any path: the
    // home is the viewer's own.
    const viewer = () => new Response("<!doctype html><html><head></head><body></body></html>", { headers: { "Content-Type": "text/html" } });
    for (const missing of [() => new Response("Not Found", { status: 404 }), viewer]) {
      const bare = { ...withSite(), ASSETS: { fetch: async (request: Request) => (
        new URL(request.url).pathname === "/index.html" ? viewer() : missing()) } } as unknown as typeof env;
      expect(await (await call("/home", { headers: session, bindings: bare })).text()).not.toContain("cad-connect");
    }
  });

  it("answers 404 where the deploy built none, and serves its built files at no other path", async () => {
    await refusal(await call("/", { bindings: withSite([], false) }), 404, "not_found");
    await refusal(await call("/site/landing.html", { bindings: withSite() }), 404, "not_found");
    await refusal(await call("/site/connect.json", { bindings: withSite() }), 404, "not_found");
    await refusal(await call("/", { method: "POST", bindings: withSite() }), 405, "method_not_allowed");
  });
});

describe("the deploy's checks of the service it deployed", () => {
  it("are each answered as the deploy expects, by a Worker with its front pages built", async () => {
    const checks = env.TEST_DEPLOY_CHECKS;
    expect(checks.length).toBeGreaterThanOrEqual(8);
    for (const check of checks) {
      const url = check.url.replace("$MCP_ORIGIN", env.MCP_ORIGIN).replace("$ORIGIN", env.ORIGIN);
      const answer = await browserCall(url, { method: check.method }, withSite());
      // As curl writes it: the status, then where a redirect leads.
      const location = answer.headers.get("Location");
      expect(`${answer.status} ${location ? new URL(location, url).href : ""}`, check.label).toBe(check.expected);
    }
    // And the sign-in page offers each provider whose client id the Worker holds.
    const page = await (await browserCall(`${env.ORIGIN}/signin`, {}, withSite())).text();
    for (const provider of ["github", "google"]) expect(page).toContain(`href="/signin/${provider}?`);
  });
});

describe("the install guide", () => {
  it("is a page of its own for anyone, its header the visitor's or the dashboard's", async () => {
    const asked: string[] = [];
    const visitor = await call("/install", { bindings: withSite(asked) });
    expect(visitor.status).toBe(200);
    expect(asked).toEqual(["/site/install.html"]);
    const html = await visitor.text();
    expect(html).toContain("<title>Connect your agent · cad.fun</title>");
    expect(html).toContain("<section><h1>Connect your agent</h1></section>");
    expect(html).toContain('<a class="site-action" href="/#connect">Get started</a>');
    expect(html).toContain(`<a class="site-icon" href="${GITHUB_URL}" aria-label="GitHub">`);
    expect(html).toContain(`<a class="site-icon" href="${DISCORD_URL}" aria-label="Discord">`);
    expect(footer(html)).toEqual(FOOTER);
    expect(visitor.headers.get("Content-Security-Policy")).toContain("script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'");

    const member = await (await call("/install", { headers: { "Cad-Test-Session": "adasite000000000000000" },
      bindings: withSite() })).text();
    expect(member).toContain('<a class="site-action" href="/home">Dashboard</a>');
    expect(member).not.toContain("Get started");
    await refusal(await call("/install", { bindings: withSite([], false) }), 404, "not_found");
  });
});

describe("the service's own pages", () => {
  it("share the header and footer, and keep their policy: no script, inline styles alone, the service's pictures", async () => {
    const rules = await call("/acceptable-use");
    expect(rules.status).toBe(200);
    expect(rules.headers.get("Content-Security-Policy")).toBe("default-src 'none'; style-src 'unsafe-inline'; "
      + "img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
    const html = await rules.text();
    expect(html).not.toMatch(/<script|<link rel="stylesheet"/i);
    expect(html).toContain('<a class="site-home" href="/" aria-label="cad.fun home"><img class="cadfun-mark" src="/brand/cadfun-mark.svg"');
    // The page's own header offers no sign-in.
    expect(html).not.toContain("Get started");
    expect(html).toContain('<main class="site-main site-text"><h1>Acceptable use and reporting</h1>');
    expect(footer(html)).toEqual(FOOTER);
  });

  it("leave the header and footer off a page that is one card, which keeps the policy and the logo, leading home", async () => {
    const signin = await call("/signin");
    expect(signin.status).toBe(200);
    expect(signin.headers.get("Content-Security-Policy")).toBe("default-src 'none'; style-src 'unsafe-inline'; "
      + "img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
    const html = await signin.text();
    expect(html).not.toMatch(/<script|<link rel="stylesheet"/i);
    expect(html).not.toMatch(/<header|class="site-footer"|class="site-home"/);
    expect(html).toMatch(/<body>\s*<main class="site-main card-page"><a class="card-home" href="\/" aria-label="cad.fun home"><img class="cadfun-logo" /);
    // Sized by its height alone, whatever the drawing's width.
    expect(html).toContain(".card-home .cadfun-logo{width:auto;height:3rem}");
    // Under the card: where abuse is reported, and the service's three pages, the acceptable use once.
    expect(html).toContain('<footer class="muted">Report abuse: <a href="mailto:contact@cad.fun">contact@cad.fun</a></footer>');
    expect(html).toContain('<nav class="card-foot" aria-label="About cad.fun"><a href="/terms">Terms</a>');
    expect(html.match(/href="\/acceptable-use"/g)?.length).toBe(1);
  });

  it("draw the header's mark 2rem a side, the word 2rem high, and give a phone's row to the mark and a visitor's links", async () => {
    const html = await (await call("/signin")).text();
    expect(html).toContain(".cadfun-mark{display:block;width:2rem;height:2rem}");
    expect(html).toContain(".cadfun-logo{display:block;width:auto;height:2rem;max-width:none}");
    expect(html).toContain(".site-home{flex:none;");
    expect(html).toContain("@media (max-width:479.98px){.site-nav:has(.site-link) .site-icon{display:none}}");
    expect(cadFunLogo()).toBe('<img class="cadfun-logo" src="/brand/cadfun-word.svg" width="136" height="32" alt="cad.fun">');
  });

  it("offer the email code as the way to sign in, or as the other one after GitHub's or Google's", async () => {
    const page = async (github: boolean, google: boolean) => (await signinPage({ next: "/home", github, google }).text());
    // Alone, its button is the page's filled one; after a provider's, a plain one under a rule.
    expect(await page(false, false)).toContain('<button class="btn wide primary">Email me a code</button>');
    expect(await page(false, false)).not.toContain("<hr>");
    for (const [github, google] of [[true, false], [false, true], [true, true]]) {
      const html = await page(github, google);
      expect(html).toContain('<button class="btn wide">Email me a code</button>');
      expect(html.indexOf("<hr>")).toBeLessThan(html.indexOf('<label for="email">Email</label>'));
      expect(html.indexOf("<hr>")).toBeGreaterThan(html.indexOf("Continue with"));
    }
  });
});
