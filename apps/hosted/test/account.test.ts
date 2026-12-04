import { describe, expect, it } from "vitest";

import { api, Browser } from "./browser";
import { person } from "./computer";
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
});
