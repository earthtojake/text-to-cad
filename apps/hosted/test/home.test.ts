import { env } from "cloudflare:workers";
import { beforeAll, describe, expect, it } from "vitest";

import { HOME_MARK, pageHeaders } from "../src/pages/viewer";
import { address, Browser, mailedCode } from "./browser";
import { account, call, pushed, refusal } from "./hosted";

const ADA = "adahome0000000000000000";
const BOB = "bobhome0000000000000000";
const INDEX = "<!doctype html><html><head><script>globalThis.__cadChunkIds={}</script><meta charset=\"UTF-8\">"
  + "<script type=\"module\" src=\"./assets/index.js\"></script></head><body><div id=\"root\"></div></body></html>";
const withViewer = { ...env, ASSETS: { fetch: async () => new Response(INDEX, { headers: { "Content-Type": "text/html" } }) } } as
  unknown as typeof env;

interface Listed { documents: { id: string; name: string; kind: string; link: string; share: unknown }[]; next: string | null }

/** The list as the home reads it: the browser's session (or `as`, a bearer), from `cursor`, `limit` a page. */
async function listed(as: { session: string } | { bearer: string }, query = ""): Promise<Listed> {
  const answer = await call(`/v1/documents${query}`, "session" in as ? { headers: { "Cad-Test-Session": as.session } } : { as: as.bearer });
  expect(answer.status).toBe(200);
  return answer.json<Listed>();
}

/** Sets when the file `id` last changed, so the order the list is in is the test's. */
async function changedAt(id: string, updated: string): Promise<void> {
  await env.DB.prepare("UPDATE files SET updated = ?2 WHERE id = ?1").bind(id, updated).run();
}

beforeAll(async () => {
  await account(ADA);
  await account(BOB);
});

describe("the home", () => {
  it("is the page of the browser signed in, and sends any other to sign in and back", async () => {
    for (const headers of [{}, { "Cad-Test-Account": ADA }] as Record<string, string>[]) {
      const answer = await call("/home", { headers, bindings: withViewer });
      expect(answer.status).toBe(302);
      expect(answer.headers.get("Location")).toBe("/signin?next=%2Fhome");
    }
    const page = await call("/home", { headers: { "Cad-Test-Session": ADA }, bindings: withViewer });
    expect(page.status).toBe(200);
    const html = await page.text();
    // The viewer's own page, marked as the home, under the viewer pages' one policy.
    expect(html).toBe(INDEX.replace("<head>", `<head><base href="/">${HOME_MARK}`));
    expect(page.headers.get("Content-Security-Policy")).toBe((await pageHeaders(html, { base: true }))["Content-Security-Policy"]);
    expect(page.headers.get("Content-Security-Policy")).toContain("form-action 'none'");
    await refusal(await call("/home", { method: "POST", headers: { "Cad-Test-Session": ADA } }), 405, "method_not_allowed");
  });

  it("lists the account's documents, the last changed first, a page at a time, and no module", async () => {
    const made: Record<string, string> = {};
    for (const name of ["old.xbf", "new.step", "mid.stl", "tie-a.xbf", "tie-b.xbf", "build.py"]) {
      made[name] = (await pushed(ADA, name, [[name, `${name}'s bytes`]])).entry.id;
    }
    await changedAt(made["old.xbf"], "2026-01-01T00:00:00Z");
    await changedAt(made["mid.stl"], "2026-02-01T00:00:00Z");
    await changedAt(made["new.step"], "2026-03-01T00:00:00Z");
    for (const name of ["tie-a.xbf", "tie-b.xbf"]) await changedAt(made[name], "2026-01-15T00:00:00Z");
    await changedAt(made["build.py"], "2026-04-01T00:00:00Z");
    const ties = [made["tie-a.xbf"], made["tie-b.xbf"]].sort().reverse();
    const order = [made["new.step"], made["mid.stl"], ...ties, made["old.xbf"]];

    const all = await listed({ session: ADA });
    expect(all.documents.map((entry) => entry.id)).toEqual(order);
    expect(all.next).toBeNull();
    expect(all.documents[0]).toMatchObject({ name: "new.step", kind: "step", link: `https://cad.fun/d/${made["new.step"]}`, share: null });
    // A page at a time, each going on from the last one's `next`, ties and all.
    const seen: string[] = [];
    let query = "?limit=2";
    for (let pages = 0; pages < 5; pages += 1) {
      const page = await listed({ session: ADA }, query);
      seen.push(...page.documents.map((entry) => entry.id));
      if (!page.next) break;
      query = `?limit=2&cursor=${page.next}`;
    }
    expect(seen).toEqual(order);
    // The same for a bearer token that reads.
    expect((await listed({ bearer: `${ADA} cad:read` })).documents.map((entry) => entry.id)).toEqual(order);
    for (const bad of ["?limit=0", "?limit=201", "?limit=x", "?cursor=nope", `?cursor=${btoa("[1,2]")}`]) {
      await refusal(await call(`/v1/documents${bad}`, { headers: { "Cad-Test-Session": ADA } }), 400, "bad_request");
    }
  });

  it("lists one account's documents to that account alone", async () => {
    const theirs = (await pushed(BOB, "bobs.xbf", [["bobs.xbf", "bob's own"]])).entry.id;
    const ours = (await listed({ session: ADA })).documents.map((entry) => entry.id);
    expect(ours).not.toContain(theirs);
    expect((await listed({ session: BOB })).documents.map((entry) => entry.id)).toEqual([theirs]);
    expect((await listed({ bearer: BOB })).documents.map((entry) => entry.id)).toEqual([theirs]);
    // A cursor is a place in the order, nothing of whose: another account's goes on in the caller's own documents alone.
    const page = await listed({ session: ADA }, "?limit=1");
    for (const entry of (await listed({ session: BOB }, `?cursor=${page.next}`)).documents) expect(entry.id).toBe(theirs);
    // No one signed in reads it.
    await refusal(await call("/v1/documents"), 401, "unauthorized");
  });
});

describe("signing in and out, from the app", () => {
  it("lands on the home where no next names another page", async () => {
    const browser = new Browser();
    const email = address();
    expect((await browser.fetch("/signin")).status).toBe(200);
    expect((await browser.post("/signin/email", { email })).status).toBe(200);
    const signed = await browser.post("/signin/email/verify", { email, code: await mailedCode(email) });
    expect(signed.status).toBe(302);
    expect(signed.headers.get("Location")).toBe("/home");
    // Signed in already, the sign-in page goes straight to the home too.
    const again = await browser.fetch("/signin");
    expect(again.status).toBe(302);
    expect(again.headers.get("Location")).toBe("/home");
  });

  it("signs out from the app's page, which posts from the service's own origin; another site's post does not", async () => {
    const browser = new Browser();
    await browser.signInByEmail(address());
    // The app's account entry reads the account, as the page's reads do.
    expect((await browser.fetch("/v1/documents")).status).toBe(200);
    // A post from another site's page, or one that says no origin, ends no session, on the service or in the browser.
    const token = browser.cookies.get("cad_session")!;
    for (const origin of ["https://elsewhere.example", null]) {
      const refused = await browser.fetch("/signout", { method: "POST", origin });
      expect(refused.status).toBe(302);
      expect(refused.headers.getSetCookie()).toEqual([]);
      expect(browser.cookies.get("cad_session")).toBe(token);
      expect((await browser.fetch("/v1/account")).status, String(origin)).toBe(200);
    }
    // The app's sign-out: a script's POST of the page's own origin, with nothing in its body.
    const out = await browser.fetch("/signout", { method: "POST" });
    expect(out.status).toBe(302);
    expect(out.headers.get("Location")).toBe("/signin");
    expect(browser.cookies.has("cad_session")).toBe(false);
    expect((await browser.fetch("/v1/documents")).status).toBe(401);
  });
});
