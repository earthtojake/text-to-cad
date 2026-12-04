import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { authenticate } from "../src/auth/authenticate";
import { sha256 } from "../src/auth/secrets";
import { router, type Route } from "../src/worker";
import { address, api, Browser } from "./browser";
import { person, signedInComputer } from "./computer";

const open = { ...env, SIGNUP: "open" };

interface Shown {
  id: string;
  name: string;
  scopes: string[];
  created: string;
  expires: string | null;
  used: string | null;
  token?: string;
}

function make(browser: Browser, body: unknown) {
  return browser.fetch("/v1/tokens", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) });
}

describe("personal tokens", () => {
  it("are made by the browser signed in, shown once, and sign in a computer through CAD_TOKEN", async () => {
    const { browser, account } = await person();
    const made = await make(browser, { name: " ci ", days: 30 });
    expect(made.status).toBe(201);
    const token = await made.json<Shown>();
    expect(token.token).toMatch(/^cad_pat_[A-Za-z0-9_-]{43}$/);
    expect(token).toMatchObject({ name: "ci", scopes: ["cad:read", "cad:build"], used: null });
    expect(Date.parse(token.expires!) - Date.parse(token.created)).toBe(30 * 86_400_000);
    // D1 keeps its digest alone.
    const row = await env.DB.prepare("SELECT hash FROM tokens WHERE id = ?").bind(token.id).first<{ hash: string }>();
    expect(row!.hash).toBe(await sha256(token.token!));

    const me = await api("/v1/account", { token: token.token });
    expect(me.status).toBe(200);
    expect(await me.json()).toMatchObject({ id: account });
    const listed = await (await browser.fetch("/v1/tokens")).json<{ tokens: Shown[] }>();
    expect(listed.tokens).toHaveLength(1);
    expect(listed.tokens[0]).not.toHaveProperty("token");
    expect(listed.tokens[0].used).not.toBeNull();
    expect(JSON.stringify(listed)).not.toContain(token.token);
  });

  it("never expire, or expire after 30, 90 or 365 days, and are refused once expired", async () => {
    const { browser } = await person();
    const forever = await (await make(browser, { name: "forever", days: null })).json<Shown>();
    expect(forever.expires).toBeNull();
    for (const days of [7, 0, "30", -1]) {
      const refused = await make(browser, { name: "x", days });
      expect(refused.status, String(days)).toBe(400);
      expect(await refused.json()).toMatchObject({ error: "bad_request" });
    }
    for (const name of ["", "   ", "x".repeat(101), 5]) {
      expect((await make(browser, { name })).status).toBe(400);
    }
    const yearly = await (await make(browser, { name: "yearly", days: 365 })).json<Shown>();
    await env.DB.prepare("UPDATE tokens SET expires = '2026-01-01T00:00:00Z' WHERE id = ?").bind(yearly.id).run();
    expect((await api("/v1/account", { token: yearly.token })).status).toBe(401);
    expect((await api("/v1/account", { token: forever.token })).status).toBe(200);
  });

  it("are revoked by the browser signed in, and refused after", async () => {
    const { browser } = await person();
    const token = await (await make(browser, { name: "ci" })).json<Shown>();
    const revoked = await browser.fetch(`/v1/tokens/${token.id}`, { method: "DELETE" });
    expect(revoked.status).toBe(204);
    expect((await api("/v1/account", { token: token.token })).status).toBe(401);
    expect((await browser.fetch(`/v1/tokens/${token.id}`, { method: "DELETE" })).status).toBe(404);
    // Another account's token is not this one's to revoke.
    const other = await person();
    const theirs = await (await make(other.browser, { name: "theirs" })).json<Shown>();
    expect((await browser.fetch(`/v1/tokens/${theirs.id}`, { method: "DELETE" })).status).toBe(404);
    expect((await api("/v1/account", { token: theirs.token })).status).toBe(200);
  });

  it("are made, listed and revoked only by a browser: a token, even a personal one, never makes another", async () => {
    const { browser } = await person();
    const token = await (await make(browser, { name: "ci" })).json<Shown>();
    const computer = await signedInComputer(browser);
    for (const bearer of [token.token!, computer.access_token]) {
      for (const [path, method] of [["/v1/tokens", "GET"], ["/v1/tokens", "POST"], [`/v1/tokens/${token.id}`, "DELETE"]]) {
        const answer = await api(path, { method, token: bearer, headers: { "Content-Type": "application/json" },
          body: method === "POST" ? JSON.stringify({ name: "more" }) : undefined });
        expect(answer.status, `${method} ${path}`).toBe(403);
        expect(await answer.json()).toMatchObject({ error: "forbidden" });
      }
    }
    expect((await api("/v1/tokens")).status).toBe(401);
  });

  it("are made and revoked on the account page too", async () => {
    const browser = new Browser(open);
    await browser.signInByEmail(address());
    const page = await browser.fetch("/account");
    expect(page.status).toBe(200);
    expect(await page.text()).toContain("Personal tokens");
    const made = await browser.post("/account", { action: "make", name: "laptop ci", days: "90" });
    expect(made.status).toBe(200);
    const token = (await made.text()).match(/cad_pat_[A-Za-z0-9_-]{43}/)![0];
    expect((await api("/v1/account", { token })).status).toBe(200);
    const listed = await (await browser.fetch("/v1/tokens")).json<{ tokens: Shown[] }>();
    expect(listed.tokens[0]).toMatchObject({ name: "laptop ci", scopes: ["cad:read"] });
    // Shown once: the page after holds no token.
    expect(await (await browser.fetch("/account")).text()).not.toContain(token);
    await browser.post("/account", { action: "revoke", id: listed.tokens[0].id });
    expect((await api("/v1/account", { token })).status).toBe(401);
  });
});

describe("scopes", () => {
  // Routes of the real router and the real authenticator: one that reads, also by the browser's session, one that
  // reads by a bearer token alone, and one that changes.
  const routes: Route[] = [
    { path: "/v1/read", methods: { GET: { access: "cad:read", cookie: true, handler: () => new Response("read") } } },
    { path: "/v1/list", methods: { GET: { access: "cad:read", handler: () => new Response("listed") } } },
    { path: "/v1/build", methods: { POST: { access: "cad:build", handler: () => new Response("built") } } },
  ];
  const handle = router(routes, authenticate);
  async function status(path: string, method: string, headers: HeadersInit) {
    return (await handle(new Request(`https://cad.fun${path}`, { method, headers }), env, {} as ExecutionContext)).status;
  }

  it("hold each credential to the scopes it carries: a personal token's, a computer's, a session's", async () => {
    const { browser } = await person();
    const reader = await (await make(browser, { name: "reader", scopes: ["cad:read"] })).json<Shown>();
    const builder = await (await make(browser, { name: "builder", scopes: ["cad:build"] })).json<Shown>();
    const both = await (await make(browser, { name: "both" })).json<Shown>();
    expect((await make(browser, { name: "none", scopes: [] })).status).toBe(400);
    expect((await make(browser, { name: "odd", scopes: ["cad:admin"] })).status).toBe(400);
    const readingComputer = await signedInComputer(browser, "cad:read");
    expect(readingComputer.scope).toBe("cad:read");
    const fullComputer = await signedInComputer(browser);

    const cases: [string, number, number][] = [
      [reader.token!, 200, 403],
      [builder.token!, 403, 200],
      [both.token!, 200, 200],
      [readingComputer.access_token, 200, 403],
      [fullComputer.access_token, 200, 200],
    ];
    for (const [token, read, build] of cases) {
      const bearer = { Authorization: `Bearer ${token}` };
      expect(await status("/v1/read", "GET", bearer), token.slice(0, 12)).toBe(read);
      expect(await status("/v1/build", "POST", bearer), token.slice(0, 12)).toBe(build);
    }
    // The browser's session reads a route that takes the cookie, no other, and changes none but its own.
    const cookie = { Cookie: `cad_session=${browser.cookies.get("cad_session")}`, Origin: "https://cad.fun" };
    expect(await status("/v1/read", "GET", cookie)).toBe(200);
    expect(await status("/v1/list", "GET", cookie)).toBe(401);
    expect(await status("/v1/list", "GET", { Authorization: `Bearer ${both.token}` })).toBe(200);
    expect(await status("/v1/build", "POST", cookie)).toBe(401);
    // A credential not taken is no caller, and never falls back to the cookie.
    expect(await status("/v1/read", "GET", { ...cookie, Authorization: "Bearer nope" })).toBe(401);
    expect(await status("/v1/read", "GET", { Authorization: "Basic YTpi" })).toBe(401);
  });
});
