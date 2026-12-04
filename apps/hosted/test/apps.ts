/** An app that acts for a person, for the tests: it registers itself, sends the browser to be asked, and trades the
 * code it is given for its tokens, as an MCP client does. */

import { expect } from "vitest";

import { challenge } from "../src/auth/secrets";
import { api, type Browser, form } from "./browser";

export const CALLBACK = "http://127.0.0.1:33418/callback";
export const MCP = "https://mcp.cad.fun/mcp";

/** An MCP client of an earlier revision: it registers itself (RFC 7591). */
export async function register(name = "Some App"): Promise<string> {
  const answer = await api("/oauth/register", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_name: name, redirect_uris: [CALLBACK], token_endpoint_auth_method: "none",
      grant_types: ["authorization_code", "refresh_token"], response_types: ["code"] }) });
  expect(answer.status).toBe(201);
  return (await answer.json<{ client_id: string }>()).client_id;
}

/** The authorization request a client sends the browser to, and the verifier it keeps. */
export async function authorizeUrl(client: string, scope = "cad:read cad:build", resource: string | null = MCP) {
  const verifier = "v".repeat(20) + crypto.randomUUID();
  const query = new URLSearchParams({ response_type: "code", client_id: client, redirect_uri: CALLBACK, scope,
    state: "the-state", code_challenge: await challenge(verifier), code_challenge_method: "S256" });
  if (resource) query.set("resource", resource);
  return { path: `/oauth/authorize?${query}`, verifier };
}

/** The consent page's handle. */
export async function consent(browser: Browser, path: string): Promise<{ handle: string; text: string }> {
  const page = await browser.fetch(path);
  expect(page.status).toBe(200);
  const text = await page.text();
  return { handle: text.match(/name="handle" value="([^"]+)"/)![1], text };
}

/** An access token for `resource`, of the scopes the person signed in to `browser` keeps. */
export async function appToken(browser: Browser, scopes: string[], resource = MCP): Promise<string> {
  const client = await register();
  const { path, verifier } = await authorizeUrl(client, "cad:read cad:build", resource);
  const { handle } = await consent(browser, path);
  const allowed = await browser.fetch("/oauth/authorize", { method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams([["handle", handle], ["decision", "allow"], ...scopes.map((scope) => ["scope", scope])]).toString() });
  expect(allowed.status).toBe(302);
  const code = new URL(allowed.headers.get("Location")!).searchParams.get("code")!;
  const traded = await api("/oauth/token", form({ grant_type: "authorization_code", code, redirect_uri: CALLBACK,
    client_id: client, code_verifier: verifier, resource }));
  expect(traded.status).toBe(200);
  return (await traded.json<{ access_token: string }>()).access_token;
}
