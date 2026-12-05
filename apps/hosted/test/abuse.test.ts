import { env } from "cloudflare:workers";
import { describe, expect, it, vi } from "vitest";

import { KEPT_REPORT_MS } from "../src/abuse";
import { newId } from "../src/ids";
import { FACTS } from "../src/legal/facts";
import { PER_DAY, PER_SHARE_DAY } from "../src/pages/report";
import { OWNER_FACTS } from "../src/pages/rules";
import { reportLink } from "../src/pages/viewer";
import { sweep } from "../src/sweep";
import { api, Browser, call as fetchWorker, mailedCode } from "./browser";
import { person } from "./computer";
import { account, call, ORIGIN, pushed, refusal } from "./hosted";
import { fresh } from "./machine";
import { post, tool, tokenOf } from "./mcp";

const KEY = "the-operator's-key";
/** The tests' bindings with the operator's key set, and a viewer built (`index.html`). */
const OPERATOR = { ...env, ADMIN_TOKEN: KEY, ASSETS: { fetch: async () => new Response(
  "<!doctype html><html><head></head><body><div id=\"root\"></div></body></html>",
  { headers: { "Content-Type": "text/html" } }) } } as unknown as typeof env;
const FORM = { "Content-Type": "application/x-www-form-urlencoded", Origin: ORIGIN };

/** An operator's request. */
function admin(path: string, init: { method?: string; body?: unknown; key?: string | null; bindings?: typeof env } = {}) {
  const key = init.key === undefined ? KEY : init.key;
  return call(`/v1/admin/${path}`, { method: init.method ?? "GET", body: init.body, bindings: init.bindings ?? OPERATOR,
    headers: { ...(key === null ? {} : { Authorization: `Bearer ${key}` }),
               ...(init.body === undefined ? {} : { "Content-Type": "application/json" }) } });
}

/** The report form posted with `fields`. */
function report(fields: Record<string, string>, headers: Record<string, string> = FORM) {
  return call("/report", { method: "POST", headers, body: new URLSearchParams(fields).toString(), bindings: OPERATOR });
}

/** A share of a new document of a new account's: its owner, the share's id, and the document's entry. */
async function shared(content = `a model ${newId()}`): Promise<{ owner: string; id: string; file: string }> {
  const owner = await fresh();
  const { entry } = await pushed(owner, "parts/bracket.xbf", [["parts/bracket.xbf", content]]);
  const made = await call("/v1/shares", { method: "POST", as: owner, body: { source: entry.id } });
  expect(made.status).toBe(201);
  return { owner, id: (await made.json<{ id: string }>()).id, file: entry.id };
}

/** Every public read of share `id`: its statuses, by path. */
async function reads(id: string): Promise<Record<string, number>> {
  const manifest = await call(`/v1/shares/${id}`);
  const pack = manifest.ok ? Object.values((await manifest.clone().json<{ files: Record<string, { at: [string][] }> }>())
    .files)[0].at[0][0] : "0".repeat(64);
  const paths = [`/v1/shares/${id}`, `/v1/shares/${id}/packs/${pack}`, `/v1/shares/${id}/zip`, `/s/${id}.zip`, `/s/${id}`];
  const statuses: Record<string, number> = {};
  for (const path of paths) statuses[path] = (await call(path, { bindings: OPERATOR })).status;
  return statuses;
}

const UP = (id: string, status = 200) => ({ [`/v1/shares/${id}`]: status, [`/v1/shares/${id}/packs/x`]: status,
  [`/v1/shares/${id}/zip`]: status, [`/s/${id}.zip`]: status, [`/s/${id}`]: status });
function statusesOf(id: string, got: Record<string, number>) {
  return Object.fromEntries(Object.entries(got).map(([path, status]) => [path.replace(/packs\/[0-9a-f]+$/, "packs/x"), status]));
}

describe("the report form", () => {
  it("is linked from a share's page and an earlier link's page, and opens with the share's link filled in", async () => {
    const { id } = await shared();
    const page = await (await call(`/s/${id}`, { bindings: OPERATOR })).text();
    expect(page).toContain(reportLink(`/s/${id}`));
    const earlier = "EarlierLinkId_00000000";
    expect(await (await call(`/${earlier}`, { bindings: OPERATOR })).text()).toContain(reportLink(`/${earlier}`));

    const form = await call(`/report?share=${encodeURIComponent(`/s/${id}`)}`);
    expect(form.status).toBe(200);
    expect(form.headers.get("Content-Security-Policy")).toContain("form-action 'self'");
    const html = await form.text();
    expect(html).toContain(`name="share" required maxlength="300" size="40" value="${ORIGIN}/s/${id}"`);
    for (const reason of ["illegal", "copyright", "malware", "harassment", "other"]) expect(html).toContain(`value="${reason}"`);
    expect(html).toContain("Not your IP address");
    expect(html).toContain("contact@cad.fun");
    expect(html).toContain('href="/acceptable-use"');
  });

  it("keeps a report of what it says alone, and shows its reference", async () => {
    const { id } = await shared();
    const answer = await report({ share: `${ORIGIN}/s/${id}`, reason: "copyright", details: " It copies my part. \r\n",
                                  contact: "owner@example.com" });
    expect(answer.status).toBe(200);
    const html = await answer.text();
    const reference = /<code>([A-Za-z0-9_-]{22})<\/code>/.exec(html)![1];
    expect(html).toContain("contact@cad.fun");
    expect(html).toContain('href="/acceptable-use"');
    const row = await env.DB.prepare("SELECT * FROM reports WHERE id = ?1").bind(reference).first();
    expect(row).toEqual({ id: reference, share: id, reason: "copyright", details: "It copies my part.",
                          contact: "owner@example.com", created: expect.any(String), state: "open", resolved: null,
                          resolution: null });
    // Without a contact, none is kept.
    const bare = await report({ share: `/s/${id}`, reason: "other", details: "spam" });
    const kept = /<code>([A-Za-z0-9_-]{22})<\/code>/.exec(await bare.text())![1];
    expect(await env.DB.prepare("SELECT contact FROM reports WHERE id = ?1").bind(kept).first("contact")).toBeNull();
  });

  it("refuses what is not a report of a share, saying what to change, and a form from anywhere else", async () => {
    const { id } = await shared();
    const good = { share: `${ORIGIN}/s/${id}`, reason: "malware", details: "It is a lure.", contact: "" };
    const cases: [Record<string, string>, number, string][] = [
      [{ ...good, share: "https://example.com/nothing" }, 400, "not a share"],
      [{ ...good, share: `${ORIGIN}/s/${"Z".repeat(22)}` }, 400, "No share is at that link"],
      [{ ...good, reason: "" }, 400, "Choose why"],
      [{ ...good, reason: "constructor" }, 400, "Choose why"],
      [{ ...good, details: "   " }, 400, "Say what is wrong"],
      [{ ...good, details: "x".repeat(4001) }, 400, "4000 characters"],
      [{ ...good, contact: "not an address" }, 400, "not an email address"],
    ];
    const before = await env.DB.prepare("SELECT count(*) AS n FROM reports WHERE share = ?1").bind(id).first("n");
    for (const [fields, status, said] of cases) {
      const answer = await report(fields);
      expect(answer.status, JSON.stringify(fields)).toBe(status);
      const html = await answer.text();
      expect(html).toContain(said);
      // What was given is shown again.
      expect(html).toContain(`value="${fields.share}"`);
    }
    expect((await report(good, { "Content-Type": FORM["Content-Type"], Origin: "https://example.com" })).status).toBe(403);
    expect((await report(good, { "Content-Type": FORM["Content-Type"] })).status).toBe(403);
    expect(await env.DB.prepare("SELECT count(*) AS n FROM reports WHERE share = ?1").bind(id).first("n")).toBe(before);
  });

  it("takes a share's reports up to its cap a day, all shares' up to theirs, and counts in the public limit", async () => {
    const { id } = await shared();
    const fields = { share: `/s/${id}`, reason: "other", details: "again" };
    for (let index = 0; index < PER_SHARE_DAY; index += 1) expect((await report(fields)).status).toBe(200);
    const capped = await report(fields);
    expect(capped.status).toBe(429);
    expect(await capped.text()).toContain("contact@cad.fun");
    // A day on, it takes them again.
    await env.DB.prepare("UPDATE reports SET created = ?2 WHERE share = ?1")
      .bind(id, new Date(Date.now() - 25 * 3600 * 1000).toISOString()).run();
    expect((await report(fields)).status).toBe(200);

    // Of all shares: past PER_DAY in a day, none.
    const other = await shared();
    await env.DB.prepare("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < ?1) "
      + "INSERT INTO reports (id, share, reason, details, created) SELECT 'filler' || i, 'filler', 'other', 'x', ?2 FROM n")
      .bind(PER_DAY, new Date().toISOString()).run();
    expect((await report({ ...fields, share: `/s/${other.id}` })).status).toBe(429);
    await env.DB.prepare("DELETE FROM reports WHERE share = 'filler'").run();

    const limited = { ...env, LIMIT_PUBLIC: { limit: async () => ({ success: false }) } } as unknown as typeof env;
    const refused = await call("/report", { method: "POST", headers: FORM, bindings: limited,
      body: new URLSearchParams({ ...fields, share: `/s/${other.id}` }).toString() });
    expect(refused.status).toBe(429);
  });
});

describe("the acceptable use page", () => {
  it("says what may not be shared, how to report and contest, what a copyright notice holds, and what is done with CSAM", async () => {
    const answer = await call("/acceptable-use");
    expect(answer.status).toBe(200);
    const html = await answer.text();
    for (const said of ["<title>Acceptable use and reporting · cad.fun</title>", "What may not be shared", 'href="/report"',
      "mailto:contact@cad.fun", "Contesting a removal", "512(c)(3)", "under penalty of perjury",
      "National Center for Missing &amp; Exploited Children (NCMEC)"]) {
      expect(html).toContain(said);
    }
    // Who operates the service is the Terms' and the Privacy Policy's fact, named here as there.
    expect(html).toContain(`push, build or share on it, which ${FACTS.operator} operates.</p>`);
    expect(await (await call("/terms")).text()).toContain(FACTS.operator);
    // What is not settled yet is left off until it is: nothing false or placeholder is shown.
    expect(FACTS.contact.postal).toBeNull();
    expect(OWNER_FACTS).toEqual({ dmcaAgent: null });
    expect(html).not.toMatch(/designated agent|<h2>Post<\/h2>/);
  });

  it("is linked from the sign-in page and the account page", async () => {
    expect(await (await fetchWorker("/signin")).text()).toContain('href="/acceptable-use"');
    const { browser } = await person();
    expect(await (await browser.fetch("/account")).text()).toContain('href="/acceptable-use"');
  });
});

describe("a share taken down", () => {
  it("answers gone on every public read, the machine's and the MCP server's, and stays gone after its owner shares again", async () => {
    const { owner, id, file } = await shared("the taken-down model");
    const filed = await report({ share: `/s/${id}`, reason: "illegal", details: "This is illegal." });
    const reference = /<code>([A-Za-z0-9_-]{22})<\/code>/.exec(await filed.text())![1];
    const before = statusesOf(id, await reads(id));
    expect(before).toEqual(UP(id));

    const done = await admin(`shares/${id}/takedown`, { method: "POST", body: { report: reference, note: "illegal" } });
    expect(done.status).toBe(200);
    expect(await done.json()).toMatchObject({ id, kind: "share", account: { id: owner }, taken_down: { share: id, report: reference } });
    expect(statusesOf(id, await reads(id))).toEqual(UP(id, 410));
    const gone = await call(`/v1/shares/${id}`);
    expect((await refusal(gone, 410, "gone")).hint).toBe("This share is no longer available.");
    const page = await (await call(`/s/${id}`, { bindings: OPERATOR })).text();
    expect(page).toContain("This share is no longer available");
    expect(page).not.toMatch(/illegal|suspend|taken down/i);

    // Signed in elsewhere: cloned, read on the machine, read through the MCP server.
    const bob = await fresh();
    await refusal(await call("/v1/clone", { method: "POST", as: bob, body: { link: `${ORIGIN}/s/${id}` } }), 410, "gone");
    await refusal(await call("/v1/inspect", { method: "POST", as: bob, body: { source: `${ORIGIN}/s/${id}` } }), 410, "gone");
    const token = await tokenOf(bob);
    const http = await tool(token, "cad_http", { method: "GET", url: `http://cad.invalid/v1/shares/${id}`, headers: {}, body: "" });
    expect(http.structuredContent).toMatchObject({ status: 410 });

    // Its owner shares it again: refused, by the file, and by the same bytes under another name; the link stays gone.
    for (const source of [file, "parts/bracket.xbf"]) {
      const again = await call("/v1/shares", { method: "POST", as: owner, body: { source } });
      expect((await refusal(again, 403, "forbidden")).hint).toContain("contact@cad.fun");
    }
    await pushed(owner, "parts/bracket.xbf", [["parts/bracket.xbf", "a new revision"]]);
    await refusal(await call("/v1/shares", { method: "POST", as: owner, body: { source: file } }), 403, "forbidden");
    await pushed(owner, "copy.xbf", [["copy.xbf", "the taken-down model"]]);
    await refusal(await call("/v1/shares", { method: "POST", as: owner, body: { source: "copy.xbf" } }), 403, "forbidden");
    expect(statusesOf(id, await reads(id))).toEqual(UP(id, 410));
    // Another document shares as ever.
    await pushed(owner, "other.xbf", [["other.xbf", "something else"]]);
    expect((await call("/v1/shares", { method: "POST", as: owner, body: { source: "other.xbf" } })).status).toBe(201);

    // Restored, it answers again (at the revision it pinned); and the action of each is on record.
    expect((await admin(`shares/${id}/restore`, { method: "POST", body: { note: "a mistake" } })).status).toBe(200);
    expect((await call(`/v1/shares/${id}`)).status).toBe(200);
    const actions = await env.DB.prepare("SELECT action, share, account, report, note FROM actions WHERE share = ?1 "
      + "ORDER BY rowid").bind(id).all();
    expect(actions.results).toEqual([
      { action: "takedown", share: id, account: owner, report: reference, note: "illegal" },
      { action: "restore", share: id, account: owner, report: null, note: "a mistake" },
    ]);

    // Taken down again and its file deleted: the id stays gone.
    expect((await admin(`shares/${id}/takedown`, { method: "POST" })).status).toBe(200);
    expect((await call(`/v1/files/parts/bracket.xbf`, { method: "DELETE", as: owner })).status).toBe(204);
    await refusal(await call(`/v1/shares/${id}`), 410, "gone");
  });

  it("holds for an earlier service's link: its page, its zip and its reads", async () => {
    const id = "EarlierTakenDown000000";
    await env.DB.prepare("INSERT INTO takedowns (share, created) VALUES (?1, ?2)").bind(id, new Date().toISOString()).run();
    for (const path of [`/${id}`, `/${id}.zip`, `/v1/shares/${id}`, `/v1/shares/${id}/packs/${"0".repeat(64)}`]) {
      expect((await call(path, { bindings: OPERATOR })).status, path).toBe(410);
    }
    await refusal(await admin(`shares/${"N".repeat(22)}/takedown`, { method: "POST" }), 404, "not_found");
  });
});

describe("an account suspended", () => {
  it("has its tokens, session, publishing and builds refused and its shares down, is told why, and is restored", async () => {
    const email = `suspended-${newId().toLowerCase()}@example.com`;
    const browser = new Browser();
    const owner = await browser.signInByEmail(email);
    const first = await mailedCode(email);
    const { id } = await shared();
    // A share of the suspended account's own.
    await pushed(owner, "mine.xbf", [["mine.xbf", "mine"]]);
    const share = await (await call("/v1/shares", { method: "POST", as: owner, body: { source: "mine.xbf" } })).json<{ id: string }>();
    const token = await tokenOf(owner);
    expect((await api("/v1/account", { token })).status).toBe(200);

    const done = await admin(`accounts/${owner}/suspend`, { method: "POST", body: { reason: "Spam shares." } });
    expect(done.status).toBe(200);
    expect(await done.json()).toMatchObject({ account: { id: owner, suspended: expect.any(String), suspended_reason: "Spam shares" } });
    const line = "This account is suspended: Spam shares. To contest it, write to contact@cad.fun.";

    const json = { "Content-Type": "application/json" };
    for (const [path, init] of [["/v1/account", {}], ["/v1/files", {}],
      ["/v1/shares", { method: "POST", headers: json, body: JSON.stringify({ source: "mine.xbf" }) }],
      ["/v1/builds", { method: "POST", headers: json, body: JSON.stringify({ module: "a.py" }) }]] as [string, RequestInit][]) {
      expect((await refusal(await api(path, { ...init, token }), 403, "suspended")).hint, path).toBe(line);
    }
    expect((await post(token, { jsonrpc: "2.0", id: 1, method: "tools/list" })).status).toBe(401);
    // The browser's session answers nothing; signing in again is refused, saying why.
    expect((await browser.fetch("/v1/account")).status).toBe(401);
    expect((await browser.fetch("/account")).headers.get("Location")).toBe("/signin?next=%2Faccount");
    expect((await browser.fetch("/signin?next=%2Faccount")).status).toBe(200);
    expect((await browser.post("/signin/email", { email, next: "/account" })).status).toBe(200);
    // The newest mail is the second code's, once it is written.
    let code = await mailedCode(email);
    for (let tries = 0; code === first && tries < 100; tries += 1) {
      await new Promise((resolve) => setTimeout(resolve, 20));
      code = await mailedCode(email);
    }
    const refused = await browser.post("/signin/email/verify", { email, code, next: "/account" });
    expect(refused.status).toBe(403);
    expect(await refused.text()).toContain(line.replace("'", "&#39;"));
    expect(refused.headers.getSetCookie().join()).not.toContain("cad_session=");
    // Its shares are down; another account's is not.
    expect(statusesOf(share.id, await reads(share.id))).toEqual(UP(share.id, 410));
    expect((await call(`/v1/shares/${id}`)).status).toBe(200);

    // Lifted: the token, the session it had and its shares answer again.
    expect((await admin(`accounts/${owner}/unsuspend`, { method: "POST" })).status).toBe(200);
    expect((await api("/v1/account", { token })).status).toBe(200);
    expect((await browser.fetch("/v1/account")).status).toBe(200);
    expect(statusesOf(share.id, await reads(share.id))).toEqual(UP(share.id));
    const actions = await env.DB.prepare("SELECT action FROM actions WHERE account = ?1 ORDER BY rowid").bind(owner).all();
    expect(actions.results).toEqual([{ action: "suspend" }, { action: "unsuspend" }]);
    // The reason is one line.
    await refusal(await admin(`accounts/${owner}/suspend`, { method: "POST", body: { reason: "two\nlines" } }), 400, "bad_request");
    await refusal(await admin(`accounts/${owner}/suspend`, { method: "POST", body: {} }), 400, "bad_request");
  });
});

describe("the operator's routes", () => {
  it("answer 404 where the key is unset, without it, with another, and for a method or path they do not have", async () => {
    const unset = { ...env, ADMIN_TOKEN: undefined } as unknown as typeof env;
    for (const [path, init] of [
      ["reports", { bindings: unset }], ["reports", { key: null }], ["reports", { key: "not-the-key" }],
      ["reports", { key: `${KEY}x` }], ["reports", { method: "PUT" }], ["reports", { method: "DELETE" }],
      ["nothing", {}], [`shares/${"A".repeat(22)}/delete`, { method: "POST" }],
    ] as [string, Parameters<typeof admin>[1]][]) {
      const answer = await admin(path, init);
      expect((await refusal(answer, 404, "not_found")).hint, `${path} ${JSON.stringify(init)}`).toBe(`Nothing is at /v1/admin/${path}.`);
    }
    // Whether a key is set or not, a request is counted and its bearer compared alike.
    const counted: string[] = [];
    const digests = vi.spyOn(crypto.subtle, "digest");
    const counting = { limit: async ({ key }: { key: string }) => (counted.push(key), { success: true }) };
    const work: number[] = [];
    for (const bindings of [{ ...unset, LIMIT_ADMIN: counting }, { ...OPERATOR, LIMIT_ADMIN: counting }]) {
      digests.mockClear();
      await refusal(await admin("reports", { key: "not-the-key", bindings: bindings as unknown as typeof env }), 404,
        "not_found");
      work.push(digests.mock.calls.length);
    }
    digests.mockRestore();
    expect(counted).toHaveLength(2);
    expect(work[0]).toBeGreaterThanOrEqual(2);
    expect(work[0]).toBe(work[1]);
    const limited = { ...OPERATOR, LIMIT_ADMIN: { limit: async () => ({ success: false }) } } as unknown as typeof env;
    await refusal(await admin("reports", { bindings: limited }), 404, "not_found");
    expect((await admin("reports")).status).toBe(200);
  });

  it("list open reports, show one with its share, and resolve it with what was done", async () => {
    const { id, owner } = await shared();
    const filed = await report({ share: `/s/${id}`, reason: "harassment", details: "It names me." });
    const reference = /<code>([A-Za-z0-9_-]{22})<\/code>/.exec(await filed.text())![1];
    const open = await (await admin("reports")).json<{ reports: { id: string }[] }>();
    expect(open.reports.map((each) => each.id)).toContain(reference);
    const shown = await (await admin(`reports/${reference}`)).json<Record<string, any>>();
    expect(shown).toMatchObject({ report: { id: reference, share: id, reason: "harassment", state: "open" },
      share: { id, kind: "share", account: { id: owner }, document: { name: "parts/bracket.xbf" }, taken_down: null } });
    expect((await admin(`shares/${id}/zip`)).status).toBe(200);
    await refusal(await admin(`reports/${reference}/resolve`, { method: "POST", body: {} }), 400, "bad_request");
    const resolved = await admin(`reports/${reference}/resolve`, { method: "POST", body: { resolution: "no action: not personal data" } });
    expect(await resolved.json()).toMatchObject({ report: { state: "resolved", resolution: "no action: not personal data" },
      actions: [{ action: "resolve", report: reference, share: id }] });
    const still = await (await admin("reports")).json<{ reports: { id: string }[] }>();
    expect(still.reports.map((each) => each.id)).not.toContain(reference);
    await refusal(await admin(`reports/${"Q".repeat(22)}`), 404, "not_found");
    await refusal(await admin(`shares/${id}/takedown`, { method: "POST", body: { report: "Q".repeat(22) } }), 404, "not_found");
    expect((await admin(`accounts/${owner}`)).status).toBe(200);
  });
});

describe("the sweep", () => {
  it("deletes reports a year after they were resolved, and operators' actions a year after they were made", async () => {
    const now = Date.now();
    const old = new Date(now - KEPT_REPORT_MS - 3600_000).toISOString();
    const recent = new Date(now - 3600_000).toISOString();
    const share = await account("sweptshare000000000000");
    await env.DB.batch([
      env.DB.prepare("INSERT INTO reports (id, share, reason, details, created, state, resolved) VALUES "
        + "('r-old', ?1, 'other', 'x', ?2, 'resolved', ?2), ('r-recent', ?1, 'other', 'x', ?2, 'resolved', ?3), "
        + "('r-open', ?1, 'other', 'x', ?2, 'open', NULL)").bind(share, old, recent),
      env.DB.prepare("INSERT INTO actions (id, action, share, created) VALUES ('a-old', 'takedown', ?1, ?2), "
        + "('a-recent', 'restore', ?1, ?3)").bind(share, old, recent),
      env.DB.prepare("INSERT INTO takedowns (share, created) VALUES (?1, ?2)").bind(share, old),
    ]);
    expect(await sweep(env, now)).toMatchObject({ reports: 1, actions: 1 });
    const left = await env.DB.prepare("SELECT id FROM reports WHERE share = ?1 ORDER BY id").bind(share).all();
    expect(left.results).toEqual([{ id: "r-open" }, { id: "r-recent" }]);
    expect((await env.DB.prepare("SELECT id FROM actions WHERE share = ?1").bind(share).all()).results).toEqual([{ id: "a-recent" }]);
    // A takedown holds whatever its age.
    expect(await env.DB.prepare("SELECT count(*) AS n FROM takedowns WHERE share = ?1").bind(share).first("n")).toBe(1);
  });
});
