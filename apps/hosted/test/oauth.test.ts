import { createExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { OAuthResourceServer } from "@cloudflare/workers-oauth-provider";
import { describe, expect, it } from "vitest";

import { authorization, type Props } from "../src/auth/provider";
import { challenge } from "../src/auth/secrets";
import { destination } from "../src/pages/apps";
import { consentPage } from "../src/pages/consent";
import { authorizeUrl, CALLBACK, consent, MCP, register } from "./apps";
import { address, api, Browser, form, mailedCode, ORIGIN } from "./browser";
import { person } from "./computer";

/** A client registered with redirects of its own, as an MCP client registers itself. */
async function registered(name: string, ...redirects: string[]): Promise<string> {
  const answer = await api("/oauth/register", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ client_name: name, redirect_uris: redirects, token_endpoint_auth_method: "none",
      grant_types: ["authorization_code", "refresh_token"], response_types: ["code"] }) });
  expect(answer.status, await answer.clone().text()).toBe(201);
  return (await answer.json<{ client_id: string }>()).client_id;
}

/** The consent page a signed-in browser is shown for `client`'s request to `redirect`. */
async function asked(browser: Browser, client: string, redirect: string): Promise<{ path: string; text: string; handle: string }> {
  const query = new URLSearchParams({ response_type: "code", client_id: client, redirect_uri: redirect,
    scope: "cad:read", state: "s", code_challenge: await challenge("v".repeat(43)), code_challenge_method: "S256",
    resource: MCP });
  const path = `/oauth/authorize?${query}`;
  return { path, ...(await consent(browser, path)) };
}

describe("the consent page", () => {
  it("draws an app's mark by where its redirect leads, never by the name it gives itself", async () => {
    const { browser } = await person();
    // A known host: its picture, and its domain as who the app is by.
    const known = await asked(browser, await registered("Some Assistant", "https://claude.ai/api/mcp/auth_callback"),
      "https://claude.ai/api/mcp/auth_callback");
    expect(known.text).toContain('<img class="mark" src="/brand/cadfun-mark.svg"');
    expect(known.text).toContain('<img src="/agents/claude-code.svg" width="48" height="48" alt="">');
    expect(known.text).toContain('<p class="by">By <strong>claude.ai</strong></p>');
    expect(known.text).not.toContain("Unverified app");
    expect(known.text).not.toContain('class="notice');
    // The same name, and names that claim to be someone, on a host the service does not know: no one's mark.
    for (const name of ["Claude", "claude.ai", "Cursor", "ChatGPT by chatgpt.com"]) {
      const unknown = await asked(browser, await registered(name, "https://evil.example/callback"), "https://evil.example/callback");
      expect(unknown.text, name).not.toContain("/agents/");
      expect(unknown.text, name).toContain('<p class="by">Unverified app · sends access to <strong>evil.example</strong></p>');
      expect(unknown.text, name).toContain(`<h1>${name} wants to connect to your cad.fun account</h1>`);
    }
    // A host that only looks like a known one is not it.
    for (const redirect of ["https://claude.ai.evil.example/cb", "https://evil.example/claude.ai", "https://notclaude.ai/cb"]) {
      const near = await asked(browser, await registered("Claude", redirect), redirect);
      expect(near.text, redirect).not.toContain("/agents/");
      expect(near.text, redirect).toContain("Unverified app");
    }
    // Nor the known host without TLS, or with someone's name before it; its case and port change nothing.
    for (const redirect of ["http://claude.ai/cb", "https://claude.ai@evil.example/cb", "https://evil.example/#claude.ai"]) {
      expect(destination(redirect, false), redirect).toMatchObject({ kind: "web", picture: null, domain: null });
    }
    expect(destination("https://CLAUDE.ai:8443/cb", false)).toEqual({ kind: "web", scheme: "https",
      picture: "/agents/claude-code.svg", domain: "claude.ai" });
    // What listens on this computer is no one's, whatever it is called.
    expect(destination("http://localhost:1234/cb", true)).toEqual({ kind: "loopback", scheme: "http", picture: null, domain: null });
    expect(destination("constructor://x", false).picture).toBeNull();
    expect(destination("https://constructor/cb", false).picture).toBeNull();
  });

  it("warns where access goes to this computer: a program listening on it, or whichever app opens a scheme", async () => {
    const { browser } = await person();
    const loopback = await asked(browser, await registered("Claude Code", "http://127.0.0.1:33418/callback"),
      "http://127.0.0.1:33418/callback");
    expect(loopback.text).toContain('<p class="by">Unverified app</p>');
    expect(loopback.text).not.toContain("/agents/");
    expect(loopback.text).toContain('<p class="notice warn">This sends access to a program on this computer (<code>127.0.0.1</code>): '
      + "allow it only if you started connecting an app here yourself, just now.</p>");

    expect(loopback.text.match(/class="notice warn"/g)?.length).toBe(1);

    // A native app's redirect, a scheme of its own: the page as it is drawn for one. (No request reaches it with one
    // today: the authorization server takes https, and http to this computer, alone.)
    const page = async (redirectUri: string, clientName = "Cursor") => (await consentPage({ clientId: "abc", clientName,
      redirectUri, redirectHost: redirectUri, redirectIsLoopback: false, scope: ["cad:read"] }, "the-handle",
      new Headers(), { email: "ada@example.com", name: "Ada" }, "/oauth/authorize?client_id=abc")).text();
    const native = await page("cursor://anysphere.cursor-mcp/oauth/callback", "Some App");
    // A scheme the service knows has its picture, whatever the app calls itself; no domain vouches for whichever
    // app opens it.
    expect(native).toContain('<img src="/agents/cursor.svg" width="48" height="48" alt="">');
    expect(native).toContain('<p class="by">Unverified app</p>');
    expect(native).toContain('<p class="notice warn">This sends access to whichever app on this computer opens <code>cursor://</code> links: '
      + "allow it only if you started this from that app yourself, just now.</p>");
    expect(native).toContain("<span>Signed in as <strong>Ada</strong> (ada@example.com)</span><form");
    const other = await page("com.example.app:/callback");
    expect(other).not.toContain("/agents/");
    expect(other).toContain("opens <code>com.example.app://</code> links");
    expect(other.match(/class="notice warn"/g)?.length).toBe(1);
    const client = await registered("Cursor", "cursor://anysphere.cursor-mcp/oauth/callback", "https://evil.example/callback");
    const refused = await browser.fetch(`/oauth/authorize?${new URLSearchParams({ response_type: "code", client_id: client,
      redirect_uri: "cursor://anysphere.cursor-mcp/oauth/callback", scope: "cad:read", state: "s",
      code_challenge: await challenge("v".repeat(43)), code_challenge_method: "S256" })}`);
    expect(refused.status).toBe(400);
    expect(await refused.text()).toContain("<h1>This app was not connected</h1>");
  });

  it("escapes an app's name wherever it says it", async () => {
    const { browser } = await person();
    const name = '<img src=x onerror=alert(1)>"&';
    const page = await asked(browser, await registered(name, "https://evil.example/callback"), "https://evil.example/callback");
    expect(page.text).not.toContain("<img src=x");
    expect(page.text).toContain("<h1>&#60;img src=x onerror=alert(1)&#62;&#34;&#38; wants to connect to your cad.fun account</h1>");
  });

  it("switches account by signing out and coming back to the same request, to be asked as someone else", async () => {
    const first = await person();
    const client = await registered("Some App", "https://evil.example/callback");
    const page = await asked(first.browser, client, "https://evil.example/callback");
    const out = await first.browser.post("/signout", { next: page.path });
    expect(out.status).toBe(302);
    expect(out.headers.get("Location")).toBe(`/signin?next=${encodeURIComponent(page.path)}`);
    expect(first.browser.cookies.has("cad_session")).toBe(false);
    const signin = await (await first.browser.fetch(out.headers.get("Location")!)).text();
    expect(signin).toContain('<p class="notice">Signed out.</p>');
    expect(signin).toContain(`<input type="hidden" name="next" value="${page.path.replace(/&/g, "&#38;")}">`);
    // Signed in as someone else, the same request is asked of them.
    const email = address("other");
    await first.browser.post("/signin/email", { email, next: page.path });
    const signed = await first.browser.post("/signin/email/verify", { code: await mailedCode(email), next: page.path });
    expect(signed.headers.get("Location")).toBe(page.path);
    const again = await consent(first.browser, page.path);
    expect(again.text).toContain(`Signed in as <strong>${email}</strong>`);
    const allowed = await first.browser.post("/oauth/authorize", { handle: again.handle, decision: "allow", scope: "cad:read" });
    expect(allowed.status).toBe(302);
    expect(new URL(allowed.headers.get("Location")!).origin).toBe("https://evil.example");
  });
});

describe("the authorization server", () => {
  it("says where its endpoints are, for the API and the MCP server, as issuer https://cad.fun", async () => {
    const answer = await api("/.well-known/oauth-authorization-server");
    expect(answer.status).toBe(200);
    expect(await answer.json()).toMatchObject({ issuer: ORIGIN, authorization_endpoint: `${ORIGIN}/oauth/authorize`,
      token_endpoint: `${ORIGIN}/oauth/token`, registration_endpoint: `${ORIGIN}/oauth/register`,
      revocation_endpoint: `${ORIGIN}/oauth/token`, protected_resources: [`${ORIGIN}/v1`, MCP],
      scopes_supported: ["cad:read", "cad:build"], code_challenge_methods_supported: ["S256"],
      grant_types_supported: expect.arrayContaining(["authorization_code", "refresh_token",
        "urn:ietf:params:oauth:grant-type:device_code"]),
      device_authorization_endpoint: `${ORIGIN}/oauth/device` });
  });

  it("asks the person signed in whether an app may act for them, and gives it a grant for the scopes kept", async () => {
    const client = await register();
    const { path, verifier } = await authorizeUrl(client);
    const away = await new Browser().fetch(path);
    expect(away.status).toBe(302);
    expect(away.headers.get("Location")).toBe(`/signin?next=${encodeURIComponent(path)}`);
    const { browser, account } = await person();

    const { handle, text } = await consent(browser, path);
    expect(text).toContain("<h1>Some App wants to connect to your cad.fun account</h1>");
    const email = (await (await browser.fetch("/v1/account")).json<{ email: string }>()).email;
    // Under the card: the account, and Switch account, which comes back to this same request.
    expect(text).toContain(`<span>Signed in as <strong>${email}</strong></span><form method="post" action="/signout">`);
    expect(text).toContain(`<input type="hidden" name="next" value="${path.replace(/&/g, "&#38;")}"><button class="btn quiet">Switch account</button>`);
    // What it will be able to do, a line a scope, with nothing to tick; one Allow, and a quiet Deny.
    expect(text).toContain("<li>See your files: list, inspect, snapshot, export and check them</li>"
      + "<li>Change your files: build, upload, push, clone, share and delete</li>");
    expect(text).not.toContain('type="checkbox"');
    expect(text).toContain('<input type="hidden" name="scope" value="cad:read"><input type="hidden" name="scope" value="cad:build">');
    expect(text.match(/class="btn wide primary"/g)?.length).toBe(1);
    expect(text).toContain('<button class="btn wide primary" name="decision" value="allow">Allow</button>');
    expect(text).toContain('<button class="btn wide quiet" name="decision" value="deny">Deny</button>');
    expect(text).toContain('Disconnect it any time on <a href="/account#apps">your account page</a>.');
    // Only the read scope is kept.
    const allowed = await browser.post("/oauth/authorize", { handle, decision: "allow", scope: "cad:read" });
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
