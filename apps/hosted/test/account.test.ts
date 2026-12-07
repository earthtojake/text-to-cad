import { env } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { amount } from "../src/pages/account";
import { sweep } from "../src/sweep";
import { appToken } from "./apps";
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

/** A share of the file `source` made by the bearer of `token`: its id and link. */
async function shared(token: string, source: string): Promise<{ id: string; link: string }> {
  const made = await api("/v1/shares", { method: "POST", token, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source }) });
  expect(made.status).toBe(201);
  return made.json<{ id: string; link: string }>();
}

/** The forms of a page to `/account`: each one's method, its hidden fields and its button's label. */
function formsOf(page: string): { method: string; fields: Record<string, string>; button?: string }[] {
  return [...page.matchAll(/<form method="(get|post)" action="\/account"[^>]*>([\s\S]*?)<\/form>/g)].map(([, method, inner]) => {
    const fields = Object.fromEntries([...inner.matchAll(/<input type="hidden" name="([^"]+)" value="([^"]*)">/g)]
      .map(([, name, value]) => [name, value]));
    const button = /<button[^>]*>([^<]*)<\/button>/.exec(inner)?.[1];
    return method === "get" && button !== "Cancel" ? { method, fields } : { method, fields, button };
  });
}

describe("the account page", () => {
  it("lists the account's files, a page at a time, and its shares, and deletes each of its own", async () => {
    const { browser } = await person();
    const token = await tokenOf(browser);
    const kept = (await pushed(token, "a/kept.xbf", "a document kept")).entry;
    const gone = (await pushed(token, "b/gone.xbf", "a document deleted")).entry;
    const keptShare = await shared(token, "a/kept.xbf");
    const goneShare = await shared(token, "b/gone.xbf");
    const page = await (await browser.fetch("/account")).text();
    expect(page).toContain(`<span><a href="https://cad.fun/p/${kept.id}">a/kept.xbf</a></span><span class="muted">15 bytes · changed `);
    expect(page).toContain(`<a href="https://cad.fun/p/${gone.id}">b/gone.xbf</a>`);
    expect(page).toContain(`<span>a/kept.xbf, revision 1</span><span class="muted"><a href="${keptShare.link}">${keptShare.link}</a></span>`);
    expect(page).toContain(goneShare.link);
    // A page of files starts where the list's own next says.
    const next = (await (await api("/v1/files?limit=1", { token })).json<{ next: string }>()).next;
    const later = await (await browser.fetch(`/account?files=${next}`)).text();
    expect(later).toContain("b/gone.xbf");
    expect(later).not.toContain(`/p/${kept.id}`);
    expect(later).toContain('<a href="/account">The first files</a>');

    // Posted as the signed-in home's own dialog posts it, having asked: done at once.
    const deletedShare = await browser.post("/account", { action: "delete-share", id: keptShare.id });
    expect(deletedShare.status).toBe(200);
    expect(await deletedShare.text()).toContain("The share was deleted");
    expect((await api(`/v1/shares/${keptShare.id}`)).status).toBe(404);
    expect(await (await browser.post("/account", { action: "delete-share", id: keptShare.id })).text())
      .toContain("That share was already gone.");

    const deletedFile = await browser.post("/account", { action: "delete-file", id: gone.id, files: next });
    expect(deletedFile.status).toBe(200);
    const after = await deletedFile.text();
    expect(after).toContain("b/gone.xbf was deleted, and its share with it.");
    // Shown again from the page it was on, which holds no file now.
    expect(after).toContain("No more files.");
    expect((await api("/v1/files/b/gone.xbf", { token })).status).toBe(404);
    expect((await api(`/v1/shares/${goneShare.id}`)).status).toBe(404);
    expect((await api("/v1/files/a/kept.xbf", { token })).status).toBe(200);

    // Another account's file and share are no one's here.
    const other = await person();
    const theirs = await tokenOf(other.browser);
    const their = (await pushed(theirs, "theirs.xbf", "another account's")).entry;
    const theirShare = await shared(theirs, "theirs.xbf");
    expect(await (await browser.post("/account", { action: "delete-file", id: their.id })).text())
      .toContain("That file was already gone.");
    expect(await (await browser.post("/account", { action: "delete-share", id: theirShare.id })).text())
      .toContain("That share was already gone.");
    expect((await api("/v1/files/theirs.xbf", { token: theirs })).status).toBe(200);
    expect((await api(`/v1/shares/${theirShare.id}`)).status).toBe(200);
  });

  it("asks before a button deletes a file or a share or revokes a token: a page names it, and only its form does it",
     async () => {
    const { browser } = await person();
    const token = await tokenOf(browser);
    const { entry } = await pushed(token, "gone.xbf", "a document deleted");
    const share = await shared(token, "gone.xbf");
    await pushed(token, "kept.xbf", "a document kept");
    const keptShare = await shared(token, "kept.xbf");
    const listed = await (await browser.fetch("/v1/tokens")).json<{ tokens: { id: string; name: string }[] }>();
    const ci = listed.tokens[0];

    // The account page's buttons change nothing: each leads to its page that confirms (a GET).
    const page = await (await browser.fetch("/account")).text();
    for (const action of ["delete-file", "delete-share", "revoke"]) {
      expect(page).not.toContain(`name="action" value="${action}"`);
    }
    expect(formsOf(page)).toEqual(expect.arrayContaining([
      { method: "get", fields: { confirm: "delete-file", id: entry.id } },
      { method: "get", fields: { confirm: "delete-share", id: share.id } },
      { method: "get", fields: { confirm: "revoke", id: ci.id } },
    ]));

    // A file's: its name, every revision and its share go; "Delete" posts the change, "Cancel" leads back.
    const asked = await browser.fetch(`/account?confirm=delete-file&id=${entry.id}`);
    expect(asked.status).toBe(200);
    const text = await asked.text();
    expect(text).toContain("<h1>Delete gone.xbf?</h1>");
    expect(text).toContain("every revision of it");
    expect(text).toContain(share.link);
    expect(formsOf(text)).toEqual([{ method: "post", fields: { action: "delete-file", id: entry.id }, button: "Delete" },
                                   { method: "get", fields: {}, button: "Cancel" }]);
    expect((await api("/v1/files/gone.xbf", { token })).status).toBe(200);
    const deleted = await browser.post("/account", { action: "delete-file", id: entry.id });
    expect(await deleted.text()).toContain("gone.xbf was deleted, and its share with it.");
    expect((await api("/v1/files/gone.xbf", { token })).status).toBe(404);
    expect((await api(`/v1/shares/${share.id}`)).status).toBe(404);
    // Asked again, it is gone: the account page says so.
    expect(await (await browser.fetch(`/account?confirm=delete-file&id=${entry.id}`)).text())
      .toContain("That file was already gone.");

    // A share's: its link opens nothing after; the file is kept.
    const shareAsked = await (await browser.fetch(`/account?confirm=delete-share&id=${keptShare.id}`)).text();
    expect(shareAsked).toContain("<h1>Delete the share of kept.xbf?</h1>");
    expect(shareAsked).toContain(keptShare.link);
    expect(formsOf(shareAsked)[0]).toEqual({ method: "post", fields: { action: "delete-share", id: keptShare.id }, button: "Delete" });
    expect((await api(`/v1/shares/${keptShare.id}`)).status).toBe(200);
    expect(await (await browser.post("/account", { action: "delete-share", id: keptShare.id })).text())
      .toContain("The share was deleted");
    expect((await api("/v1/files/kept.xbf", { token })).status).toBe(200);

    // A token's, from a later page of files: that page is kept through both forms.
    const tokenAsked = await (await browser.fetch(`/account?confirm=revoke&id=${ci.id}&files=b`)).text();
    expect(tokenAsked).toContain(`<h1>Revoke the token ${ci.name}?</h1>`);
    expect(formsOf(tokenAsked)).toEqual([{ method: "post", fields: { action: "revoke", id: ci.id, files: "b" }, button: "Revoke" },
                                         { method: "get", fields: { files: "b" }, button: "Cancel" }]);
    expect((await api("/v1/account", { token })).status).toBe(200);
    await browser.post("/account", { action: "revoke", id: ci.id, files: "b" });
    expect((await api("/v1/account", { token })).status).toBe(401);
  });

  it("deletes the account for its email alone, and takes no form another site posts", async () => {
    const { browser, account } = await person();
    const email = (await (await browser.fetch("/v1/account")).json<{ email: string }>()).email;
    const token = await tokenOf(browser);
    const { entry } = await pushed(token, "kept.xbf", "kept until the account goes");
    const share = await shared(token, "kept.xbf");
    expect(await (await browser.fetch("/account")).text()).toContain(`Type its email, ${email}, to confirm`);

    // From another site's page, or a page that sends no Origin, nothing is done: the session does not answer.
    for (const origin of ["https://elsewhere.example", null]) {
      const posts: Record<string, string>[] = [{ action: "delete-file", id: entry.id },
        { action: "delete-share", id: share.id }, { action: "delete-account", confirm: email }];
      for (const fields of posts) {
        const refused = await browser.post("/account", fields, { origin });
        expect(refused.status, `${fields.action} from ${origin}`).toBe(302);
        expect(refused.headers.get("Location")).toBe("/signin?next=%2Faccount");
      }
    }
    expect((await api("/v1/files/kept.xbf", { token })).status).toBe(200);
    expect((await api(`/v1/shares/${share.id}`)).status).toBe(200);

    const wrong = await browser.post("/account", { action: "delete-account", confirm: "someone@example.com" });
    expect(wrong.status).toBe(400);
    expect(await wrong.text()).toContain("That is not this account's email: nothing was deleted.");
    expect((await api("/v1/account", { token })).status).toBe(200);

    const deleted = await browser.post("/account", { action: "delete-account", confirm: ` ${email.toUpperCase()} ` });
    expect(deleted.status).toBe(200);
    expect(deleted.headers.get("Set-Cookie")).toMatch(/^cad_session=;.*Max-Age=0/);
    expect(await deleted.text()).toContain("Your account was deleted");
    expect(browser.cookies.has("cad_session")).toBe(false);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM accounts WHERE id = ?1").bind(account).first("n")).toBe(0);
    expect((await api("/v1/account", { token })).status).toBe(401);
    expect((await api(`/v1/shares/${share.id}`)).status).toBe(404);
  });

  it("says its use in one wording, the home's account menu's: whole units of 1024, a decimal at most", async () => {
    expect([0, 1, 512, 1023].map((bytes) => amount("storage", bytes))).toEqual(["0 bytes", "1 byte", "512 bytes", "1,023 bytes"]);
    expect([1024, 1536, 34 * 1024 ** 2, 1024 ** 3, 1.26 * 1024 ** 3, 5 * 1024 ** 4].map((bytes) => amount("storage", bytes)))
      .toEqual(["1 kB", "1.5 kB", "34 MB", "1 GB", "1.3 GB", "5,120 GB"]);
    expect([0, 59, 90, 3599, 3600, 4320, 5 * 3600].map((seconds) => amount("time", seconds)))
      .toEqual(["0 min", "1 min", "2 min", "60 min", "1 hr", "1.2 hr", "5 hr"]);
    expect(amount("storage", Number.NaN)).toBe("0 bytes");

    const { browser } = await person();
    const token = await tokenOf(browser);
    const account = await (await api("/v1/account", { token })).json<{ limits: { stored_bytes: number; builder_seconds: number } }>();
    const page = await (await browser.fetch("/account")).text();
    expect(page).toContain(`<tr><td>Storage</td><td>0 bytes of ${amount("storage", account.limits.stored_bytes)}</td></tr>`);
    expect(page).toContain(`<tr><td>Machine time</td><td>0 min of ${amount("time", account.limits.builder_seconds)}</td></tr>`);
    expect(page).toContain("Storage counts every revision kept, compressed: its files and, for a model a build made, what a page");
    expect(page).not.toMatch(/\d (B|KiB|MiB|GiB)\b/);
  });

  it("lists each computer and app connected to the account, and disconnects one of its own after asking", async () => {
    const { browser } = await person();
    expect(await (await browser.fetch("/account")).text()).toMatch(/<section class="panel" id="apps"><h2>Connected apps<\/h2>[\s\S]*?<p>None yet\.<\/p>/);
    const computer = await signedInComputer(browser);
    const app = await appToken(browser, ["cad:read"]);
    const grants = (await env.OAUTH_KV.list({ prefix: `grant:${await browser.account()}:` })).keys.map((key) => key.name.split(":")[2]);
    expect(grants.length).toBe(2);

    const page = await (await browser.fetch("/account")).text();
    const listed = page.slice(page.indexOf('id="apps"'), page.indexOf("<h2>Personal tokens</h2>"));
    // A computer is cad; an app that registered itself is named by its own word, and said to be.
    expect(listed).toMatch(/<span>cad<\/span><span class="muted">cad:read cad:build · connected \d{4}-\d\d-\d\d<\/span>/);
    expect(listed).toMatch(/<span>Some App<\/span><span class="muted">its own name for itself<\/span><span class="muted">cad:read · connected /);
    expect(page).not.toContain('name="action" value="disconnect"');
    const buttons = formsOf(listed);
    expect(buttons.map((each) => each.fields.confirm)).toEqual(["disconnect", "disconnect"]);
    expect(buttons.map((each) => each.fields.id).sort()).toEqual([...grants].sort());

    // The computer's: its page names it, and only its form disconnects it.
    const mine = buttons.find((each) => !listed.slice(listed.indexOf(each.fields.id) - 400, listed.indexOf(each.fields.id)).includes("Some App"))!.fields.id;
    const asked = await (await browser.fetch(`/account?confirm=disconnect&id=${mine}`)).text();
    expect(asked).toContain("<h1>Disconnect cad?</h1>");
    expect(formsOf(asked)).toEqual([{ method: "post", fields: { action: "disconnect", id: mine }, button: "Disconnect" },
                                    { method: "get", fields: {}, button: "Cancel" }]);
    expect((await api("/v1/account", { token: computer.access_token })).status).toBe(200);
    // Another site's page disconnects nothing.
    expect((await browser.post("/account", { action: "disconnect", id: mine }, { origin: "https://elsewhere.example" })).status).toBe(302);
    expect((await api("/v1/account", { token: computer.access_token })).status).toBe(200);

    await browser.fetch(`/account?confirm=disconnect&id=${mine}`);
    const done = await browser.post("/account", { action: "disconnect", id: mine });
    expect(done.status).toBe(200);
    expect(await done.text()).toContain("It was disconnected, and is signed out.");
    expect((await api("/v1/account", { token: computer.access_token })).status).toBe(401);
    expect((await refresh(computer.refresh_token)).status).toBe(400);
    // The app is still connected, and a grant that is gone, or another account's, is no one's here.
    const mcp = await env.OAUTH_KV.list({ prefix: `grant:${await browser.account()}:` });
    expect(mcp.keys.length).toBe(1);
    expect(app).toBeTruthy();
    expect(await (await browser.post("/account", { action: "disconnect", id: mine })).text()).toContain("That app was already gone.");
    expect(await (await browser.fetch(`/account?confirm=disconnect&id=${mine}`)).text()).toContain("That app was already gone.");
    const other = await person();
    const theirs = await signedInComputer(other.browser);
    const their = (await env.OAUTH_KV.list({ prefix: `grant:${other.account}:` })).keys[0].name.split(":")[2];
    await browser.fetch("/account");
    expect(await (await browser.post("/account", { action: "disconnect", id: their })).text()).toContain("That app was already gone.");
    expect(await (await browser.post("/account", { action: "disconnect", id: `${other.account}:${their}` })).text())
      .toContain("That app was already gone.");
    expect((await api("/v1/account", { token: theirs.access_token })).status).toBe(200);
  });
});
