import { createExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { OAuthResourceServer } from "@cloudflare/workers-oauth-provider";
import { describe, expect, it } from "vitest";

import { authorization, type Props } from "../src/auth/provider";
import { challenge } from "../src/auth/secrets";
import { api, Browser, form, ORIGIN } from "./browser";
import { person } from "./computer";

const CALLBACK = "http://127.0.0.1:33418/callback";
const MCP = "https://mcp.cad.fun/mcp";

/** An MCP client of an earlier revision: it registers itself (RFC 7591). */
async function register(name = "Some App"): Promise<string> {
  const answer = await api("/oauth/register", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_name: name, redirect_uris: [CALLBACK], token_endpoint_auth_method: "none",
      grant_types: ["authorization_code", "refresh_token"], response_types: ["code"] }) });
  expect(answer.status).toBe(201);
  return (await answer.json<{ client_id: string }>()).client_id;
}

/** The authorization request a client sends the browser to, and the verifier it keeps. */
async function authorizeUrl(client: string, scope = "cad:read cad:build", resource: string | null = MCP) {
  const verifier = "v".repeat(20) + crypto.randomUUID();
  const query = new URLSearchParams({ response_type: "code", client_id: client, redirect_uri: CALLBACK, scope,
    state: "the-state", code_challenge: await challenge(verifier), code_challenge_method: "S256" });
  if (resource) query.set("resource", resource);
  return { path: `/oauth/authorize?${query}`, verifier };
}

/** The consent page's handle. */
async function consent(browser: Browser, path: string): Promise<{ handle: string; text: string }> {
  const page = await browser.fetch(path);
  expect(page.status).toBe(200);
  const text = await page.text();
  return { handle: text.match(/name="handle" value="([^"]+)"/)![1], text };
}

describe("the authorization server", () => {
  it("says where its endpoints are, for the API and the MCP server, as issuer https://cad.fun", async () => {
    const answer = await api("/.well-known/oauth-authorization-server");
    expect(answer.status).toBe(200);
    expect(await answer.json()).toMatchObject({ issuer: ORIGIN, authorization_endpoint: `${ORIGIN}/oauth/authorize`,
      token_endpoint: `${ORIGIN}/oauth/token`, registration_endpoint: `${ORIGIN}/oauth/register`,
      revocation_endpoint: `${ORIGIN}/oauth/token`, protected_resources: [`${ORIGIN}/v1`, MCP],
      scopes_supported: ["cad:read", "cad:build"], code_challenge_methods_supported: ["S256"] });
  });

  it("asks the person signed in whether an app may act for them, and gives it a grant for the scopes kept", async () => {
    const client = await register();
    const { path, verifier } = await authorizeUrl(client);
    const away = await new Browser().fetch(path);
    expect(away.status).toBe(302);
    expect(away.headers.get("Location")).toBe(`/signin?next=${encodeURIComponent(path)}`);
    const { browser, account } = await person();

    const { handle, text } = await consent(browser, path);
    expect(text).toContain("Allow Some App to use your cad.fun account?");
    expect(text).toContain("<strong>127.0.0.1</strong>");
    expect(text).toContain("an app on your computer");
    expect(text).toContain('value="cad:build"');
    // Only the read scope is kept.
    const allowed = await browser.fetch("/oauth/authorize", { method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams([["handle", handle], ["decision", "allow"], ["scope", "cad:read"]]).toString() });
    expect(allowed.status).toBe(302);
    const back = new URL(allowed.headers.get("Location")!);
    expect(back.origin + back.pathname).toBe(CALLBACK);
    expect(back.searchParams.get("state")).toBe("the-state");
    expect(back.searchParams.get("iss")).toBe(ORIGIN);

    const traded = await api("/oauth/token", form({ grant_type: "authorization_code", code: back.searchParams.get("code")!,
      redirect_uri: CALLBACK, client_id: client, code_verifier: verifier, resource: MCP }));
    expect(traded.status).toBe(200);
    const pair = await traded.json<{ access_token: string; scope: string; resource: string }>();
    expect(pair).toMatchObject({ scope: "cad:read", resource: MCP });

    // The MCP server, on its own host, takes the token: cad.fun issued it for mcp.cad.fun.
    const mcp = new OAuthResourceServer<typeof env, Props>({
      resourceMetadata: { resource: MCP, authorization_servers: [ORIGIN] },
      requiredScopes: ["cad:read"],
      validateToken: (bindings) => (resource, token) => authorization(bindings).validateToken<Props>(resource, token, bindings),
      handler: { fetch: (_request, _env, ctx) => Response.json({ account: ctx.props.account, scope: ctx.auth.scope }) },
    });
    const ctx = createExecutionContext();
    const served = await mcp.fetch(new Request(MCP, { headers: { Authorization: `Bearer ${pair.access_token}` } }), env, ctx);
    expect(served.status).toBe(200);
    expect(await served.json()).toEqual({ account, scope: ["cad:read"] });
    const metadata = await mcp.fetch(new Request("https://mcp.cad.fun/.well-known/oauth-protected-resource/mcp"), env, ctx);
    expect(await metadata.json()).toMatchObject({ resource: MCP, authorization_servers: [ORIGIN] });
    const challenged = await mcp.fetch(new Request(MCP), env, ctx);
    expect(challenged.status).toBe(401);
    expect(challenged.headers.get("WWW-Authenticate")).toContain(
      'resource_metadata="https://mcp.cad.fun/.well-known/oauth-protected-resource/mcp"');

    // A token for the MCP server is not the API's.
    expect((await api("/v1/account", { token: pair.access_token })).status).toBe(401);
  });

  it("gives an app the API when it asks for it, and an app that names no resource the MCP server", async () => {
    const client = await register("Old Client");
    const signed = await person();
    for (const [resource, expected] of [[`${ORIGIN}/v1`, `${ORIGIN}/v1`], [null, MCP]] as const) {
      const { path, verifier } = await authorizeUrl(client, "cad:read cad:build", resource);
      const { handle } = await consent(signed.browser, path);
      const allowed = await signed.browser.post("/oauth/authorize", { handle, decision: "allow", scope: "cad:build" });
      const code = new URL(allowed.headers.get("Location")!).searchParams.get("code")!;
      const pair = await (await api("/oauth/token", form({ grant_type: "authorization_code", code, redirect_uri: CALLBACK,
        client_id: client, code_verifier: verifier }))).json<{ access_token: string; resource: string }>();
      expect(pair.resource).toBe(expected);
      expect((await api("/v1/account", { token: pair.access_token })).status).toBe(expected === MCP ? 401 : 200);
    }
  });

  it("sends a denial back to the app, and takes an answer only from its own page", async () => {
    const client = await register();
    const signed = await person();
    let { path } = await authorizeUrl(client);
    let { handle } = await consent(signed.browser, path);
    const forged = await signed.browser.post("/oauth/authorize", { handle, decision: "allow", scope: "cad:read" },
      { origin: "https://elsewhere.example" });
    expect(forged.status).toBe(401);
    const denied = await signed.browser.post("/oauth/authorize", { handle, decision: "deny" });
    expect(denied.status).toBe(302);
    const back = new URL(denied.headers.get("Location")!);
    expect(back.searchParams.get("error")).toBe("access_denied");
    expect(back.searchParams.get("state")).toBe("the-state");

    // A handle works once, and in the browser that opened its page.
    ({ path } = await authorizeUrl(client));
    ({ handle } = await consent(signed.browser, path));
    const other = await person();
    expect((await other.browser.post("/oauth/authorize", { handle, decision: "allow", scope: "cad:read" })).status).toBe(400);
  });

  it("renders a request it cannot trust, and sends one back that it can", async () => {
    const signed = await person();
    const unknown = await signed.browser.fetch(`/oauth/authorize?response_type=code&client_id=nobody&redirect_uri=${encodeURIComponent(CALLBACK)}`);
    expect(unknown.status).toBe(400);
    expect(unknown.headers.get("Content-Type")).toMatch(/^text\/html/);
    const client = await register();
    const { path } = await authorizeUrl(client, "cad:read", "https://elsewhere.example/api");
    const refused = await signed.browser.fetch(path);
    expect(refused.status).toBe(302);
    expect(new URL(refused.headers.get("Location")!).searchParams.get("error")).toBe("invalid_target");
  });
});
