import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { sweep } from "../src/sweep";
import { api, Browser } from "./browser";
import { person, refresh, signedInComputer } from "./computer";
import { manifestOf, packed, type Pack } from "./hosted";

/** A personal token the browser makes, with both scopes. */
async function tokenOf(browser: Browser): Promise<string> {
  const made = await browser.fetch("/v1/tokens", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: "ci" }) });
  expect(made.status).toBe(201);
  return (await made.json<{ token: string }>()).token;
}

/** Each pack uploaded by the bearer of `token`. */
async function uploaded(token: string, packs: Pack[]): Promise<void> {
  for (const pack of packs) {
    const answer = await api(`/v1/packs/${pack.id}`, { method: "PUT", token, body: pack.bytes,
      headers: { "Content-Length": String(pack.bytes.byteLength) } });
    expect(answer.status).toBe(201);
  }
}

/** A file pushed as the command pushes one, by the bearer of `token`: its entry and its packs. */
async function pushed(token: string, name: string, content: string) {
  const { packs, files } = await packed([[name, content]]);
  await uploaded(token, packs);
  const body = JSON.stringify(manifestOf(files));
  const answer = await api(`/v1/files/${name}`, { method: "PUT", token, body,
    headers: { "Content-Type": "application/json", "Content-Length": String(new TextEncoder().encode(body).byteLength) } });
  expect(answer.status, await answer.clone().text()).toBe(201);
  return { entry: await answer.json<{ id: string }>(), packs };
}

async function usage(token: string): Promise<{ stored_bytes: number }> {
  const answer = await api("/v1/account", { token });
  expect(answer.status).toBe(200);
  return (await answer.json<{ usage: { stored_bytes: number } }>()).usage;
}

async function count(table: string, account: string): Promise<number> {
  return (await env.DB.prepare(`SELECT count(*) AS n FROM ${table} WHERE account = ?1`).bind(account).first<number>("n"))!;
}

async function objects(account: string): Promise<number> {
  return (await env.FILES.list({ prefix: `a/${account}/` })).objects.length;
}

describe("the account", () => {
  it("says the bytes its files keep, as its quota counts them: not a pack no revision names", async () => {
    const { browser } = await person();
    const token = await tokenOf(browser);
    expect((await usage(token)).stored_bytes).toBe(0);
    const { packs } = await pushed(token, "kept.xbf", "a document's bytes");
    const kept = packs.reduce((sum, pack) => sum + pack.bytes.byteLength, 0);
    expect((await usage(token)).stored_bytes).toBe(kept);
    // A pack uploaded and not yet committed is held, but not kept.
    await uploaded(token, (await packed([["loose.xbf", "never committed"]])).packs);
    expect((await usage(token)).stored_bytes).toBe(kept);
    const page = await (await browser.fetch("/v1/account")).json<{ usage: { stored_bytes: number } }>();
    expect(page.usage.stored_bytes).toBe(kept);
  });

  it("lets the browser's session read its documents and itself, and nothing else of its storage", async () => {
    const { browser } = await person();
    const token = await tokenOf(browser);
    const { entry, packs } = await pushed(token, "page.xbf", "what the page reads");
    const made = await api("/v1/shares", { method: "POST", token, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: "page.xbf" }) });
    expect(made.status).toBe(201);
    const share = await made.json<{ id: string }>();

    for (const path of [`/v1/documents/${entry.id}/manifest`, `/v1/documents/${entry.id}/packs/${packs[0].id}`,
                        `/v1/documents/${entry.id}/zip`, "/v1/account", "/v1/tokens"]) {
      expect((await browser.fetch(path)).status, path).toBe(200);
    }
    // From the service's own page, and still not the cookie's: the files, packs, uploads and the shares' list and
    // changes are a bearer token's.
    const refused: [string, string][] = [
      ["/v1/files", "GET"], ["/v1/files/page.xbf", "GET"], ["/v1/files/page.xbf/content", "GET"],
      ["/v1/files/page.xbf", "DELETE"], ["/v1/packs/missing", "POST"], [`/v1/packs/${packs[0].id}`, "PUT"],
      ["/v1/uploads", "POST"], ["/v1/shares", "GET"], ["/v1/shares", "POST"], [`/v1/shares/${share.id}`, "DELETE"],
    ];
    for (const [path, method] of refused) {
      const answer = await browser.fetch(path, { method, headers: { "Content-Type": "application/json" },
        body: method === "GET" || method === "DELETE" ? undefined : "{}" });
      expect(answer.status, `${method} ${path}`).toBe(401);
    }
    expect((await api(`/v1/files/page.xbf`, { token })).status).toBe(200);
    expect((await api(`/v1/shares/${share.id}`)).status).toBe(200);
  });

  it("is deleted by the browser signed in to it, with every file, share, token, grant and session, its objects swept", async () => {
    const { browser, account } = await person();
    const email = (await (await browser.fetch("/v1/account")).json<{ email: string }>()).email;
    const token = await tokenOf(browser);
    const computer = await signedInComputer(browser);
    const { entry } = await pushed(token, "parts/gone.xbf", "deleted with its account");
    const made = await api("/v1/shares", { method: "POST", token, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source: entry.id }) });
    const share = await made.json<{ id: string }>();
    const link = await (await api("/v1/uploads", { method: "POST", token, headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "late.step" }) })).json<{ url: string }>();
    // Another account, which nothing here touches.
    const other = await person();
    const theirs = await tokenOf(other.browser);
    await pushed(theirs, "kept.xbf", "another account's");
    expect(await objects(account)).toBeGreaterThan(0);
    const grants = async () => (await env.OAUTH_KV.list({ prefix: `grant:${account}:` })).keys.length;
    expect(await grants()).toBe(1);

    const confirm = (value: unknown) => ({ method: "DELETE", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ confirm: value }) });
    // Only the browser signed in, from the service's own page, naming the account's address.
    expect((await api("/v1/account", { ...confirm(email), token })).status).toBe(403);
    expect((await api("/v1/account", { ...confirm(email), token: computer.access_token })).status).toBe(403);
    expect((await browser.fetch("/v1/account", { ...confirm(email), origin: "https://elsewhere.example" })).status).toBe(401);
    expect((await browser.fetch("/v1/account", { ...confirm("someone@example.com") })).status).toBe(400);
    expect((await browser.fetch("/v1/account", { method: "DELETE" })).status).toBe(400);
    expect((await api("/v1/account", { token })).status).toBe(200);

    const session = browser.cookies.get("cad_session");
    expect(session).toBeTruthy();
    const deleted = await browser.fetch("/v1/account", confirm(email.toUpperCase()));
    expect(deleted.status).toBe(204);
    expect(deleted.headers.get("Set-Cookie")).toMatch(/^cad_session=;.*Max-Age=0/);

    // Every row of it, at once.
    expect(await env.DB.prepare("SELECT count(*) AS n FROM accounts WHERE id = ?1").bind(account).first("n")).toBe(0);
    for (const table of ["identities", "sessions", "tokens", "files", "packs", "shares"]) {
      expect(await count(table, account), table).toBe(0);
    }
    expect(await env.DB.prepare("SELECT count(*) AS n FROM revision_packs WHERE account = ?1").bind(account).first("n")).toBe(0);
    // No credential of it signs in any longer: its token, its computer's pair, its browser's session.
    expect((await api("/v1/account", { token })).status).toBe(401);
    expect((await api("/v1/account", { token: computer.access_token })).status).toBe(401);
    expect(await grants()).toBe(0);
    expect((await refresh(computer.refresh_token)).status).toBe(400);
    expect(browser.cookies.has("cad_session")).toBe(false);
    expect((await api("/v1/account", { headers: { Cookie: `cad_session=${session}` } })).status).toBe(401);
    // Its share and its upload link are gone.
    expect((await api(`/v1/shares/${share.id}`)).status).toBe(404);
    const late = await api(new URL(link.url).pathname, { method: "PUT", body: "late", headers: { "Content-Length": "4" } });
    expect(late.status).toBe(410);

    // Its objects are the sweep's, which takes them whatever their age, and leaves every other account's.
    const before = await objects(other.account);
    expect(await objects(account)).toBeGreaterThan(0);
    expect((await sweep(env)).accounts).toBeGreaterThanOrEqual(1);
    expect(await objects(account)).toBe(0);
    expect(await objects(other.account)).toBe(before);
    expect((await api("/v1/files/kept.xbf/content", { token: theirs })).status).toBe(200);
  });
});
