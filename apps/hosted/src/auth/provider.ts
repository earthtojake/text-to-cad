/**
 * The authorization server: the Workers OAuth Provider in its authorization-server role, issuer `ORIGIN`
 * (`https://cad.fun`), for two protected resources -- the API, `<ORIGIN>/v1`, and the MCP server,
 * `<MCP_ORIGIN>/mcp`. Every grant and access token is bound to one of them (RFC 8707), and the provider's
 * `validateToken(resource, token)` checks a token's audience, expiry and record, and gives its props, scopes and
 * user: `authenticate` asks it for the API, and the MCP server's host (`OAuthResourceServer`) for `/mcp`.
 *
 * Served here: its metadata (`/.well-known/oauth-authorization-server`), the token endpoint (`/oauth/token`, which
 * also revokes, and `/oauth/revoke`, RFC 7009, the same), client registration (`/oauth/register`; clients also by
 * their metadata documents) and the authorization endpoint (`/oauth/authorize`), whose consent page is the
 * service's own, behind its session. The device grant at `/oauth/token` is the service's (device.ts); every other
 * grant is the provider's, which rotates a refresh token on each use and keeps the one before valid until the new
 * one is used. A refresh token used again after that (a copy someone kept) ends its whole grant.
 *
 * `cad` is the public client `cad-cli` (no secret, PKCE), made on first use. Grants hold `{account}` as their props.
 */

import { AuthorizationError, CimdFetchError, OAuthAuthorizationServer, type AuthRequest, type OAuthHelpers }
  from "@cloudflare/workers-oauth-provider";

import type { Env } from "../env";
import { consentPage, consentFailed } from "../pages/consent";
import { personOf } from "./accounts";
import { nextPath, redirect } from "../pages/page";
import type { Context } from "../worker";
import { SCOPES, type Scope } from "./scopes";
import { pollDevice } from "./device";
import { sha256 } from "./secrets";
import { sameOrigin, signedIn } from "./sessions";

/** What every grant's props hold: the account it acts as. */
export interface Props {
  account: string;
}

export const CLI = "cad-cli";
export const ACCESS_SECONDS = 3600;
/** A refresh token's grant lives this long from its last use. */
export const REFRESH_SECONDS = 30 * 24 * 3600;

/** The API's resource: `https://cad.fun/v1`. */
export function apiResource(env: Env): string {
  return `${env.ORIGIN}/v1`;
}

/** The MCP server's resource: `https://mcp.cad.fun/mcp`. */
export function mcpResource(env: Env): string {
  return `${env.MCP_ORIGIN}/mcp`;
}

const servers = new Map<string, OAuthAuthorizationServer<Env>>();

/** The authorization server for `env`'s origins, made once an isolate. */
export function authorization(env: Env): OAuthAuthorizationServer<Env> {
  const key = `${env.ORIGIN} ${env.MCP_ORIGIN}`;
  let server = servers.get(key);
  if (!server) {
    server = new OAuthAuthorizationServer<Env>({
      issuer: env.ORIGIN,
      resources: [apiResource(env), mcpResource(env)],
      // An MCP client of an earlier revision may name no resource: it is asking for the MCP server.
      defaultResource: mcpResource(env),
      authorizeEndpoint: "/oauth/authorize",
      tokenEndpoint: "/oauth/token",
      clientRegistrationEndpoint: "/oauth/register",
      scopesSupported: [...SCOPES],
      accessTokenTTL: ACCESS_SECONDS,
      refreshTokenTTL: REFRESH_SECONDS,
      refreshTokenIdleTTL: REFRESH_SECONDS,
      clientIdMetadataDocumentEnabled: true,
      // The service logs nothing of a request (wrangler.jsonc's observability): no warning for a refused token.
      onError: () => undefined,
    });
    servers.set(key, server);
  }
  return server;
}

/** The provider's helpers, with `cad-cli` registered. */
export async function helpers(env: Env): Promise<OAuthHelpers> {
  const api = authorization(env).getOAuthApi(env);
  await registerCli(env, api);
  return api;
}

/** Where `cad-cli`'s authorization codes are sent: nowhere a browser goes, as the service trades them itself. */
export function cliRedirect(env: Env): string {
  return `${env.ORIGIN}/device/done`;
}

let registered: string | null = null;

/** Makes the client `cad-cli` where KV holds none. The provider makes a client only under an id of its own, so it
 * is made by the provider (its checks and its record's form) and its record moved to the id `cad` sends. */
async function registerCli(env: Env, api: OAuthHelpers): Promise<void> {
  if (registered === env.ORIGIN) return;
  if (!(await api.lookupClient(CLI))) {
    const made = await api.createClient({ clientName: "cad", redirectUris: [cliRedirect(env)],
      grantTypes: ["authorization_code", "refresh_token"], responseTypes: ["code"], tokenEndpointAuthMethod: "none" });
    const record = await env.OAUTH_KV.get<Record<string, unknown>>(`client:${made.clientId}`, "json");
    if (!record) throw new Error("the provider kept no record of the client it made");
    await env.OAUTH_KV.put(`client:${CLI}`, JSON.stringify({ ...record, clientId: CLI }));
    await env.OAUTH_KV.delete(`client:${made.clientId}`);
  }
  registered = env.ORIGIN;
}

/** The scopes of `scope` (a space-separated list, or a list) the service knows; every one where it names none. */
export function scopesOf(scope: string | readonly string[] | null | undefined): Scope[] {
  const asked = typeof scope === "string" ? scope.split(/\s+/) : [...(scope ?? [])];
  const known = SCOPES.filter((name) => asked.includes(name));
  return asked.filter(Boolean).length ? known : [...SCOPES];
}

/** Hands `request` to the provider, at `path` of the service. */
async function provider(env: Env, ctx: ExecutionContext, request: Request, body?: string, path?: string): Promise<Response> {
  const url = new URL(request.url);
  if (path) url.pathname = path;
  const sent = new Request(url, { method: request.method, headers: request.headers,
    body: body ?? (request.method === "GET" || request.method === "HEAD" ? null : request.body) });
  await helpers(env);
  return authorization(env).fetch(sent, env, ctx);
}

const DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code";

/** GET /.well-known/oauth-authorization-server (RFC 8414), and OPTIONS of the provider's endpoints. The metadata is
 * the provider's, with the device grant the token endpoint also takes, and its endpoint (RFC 8628, 4). */
export async function providerRoute({ request, env, ctx, url }: Context): Promise<Response> {
  const answer = await provider(env, ctx, request);
  if (request.method !== "GET" || url.pathname !== "/.well-known/oauth-authorization-server" || !answer.ok) {
    return answer;
  }
  const metadata = await answer.json<{ grant_types_supported?: string[] }>();
  const headers = new Headers(answer.headers);
  headers.delete("Content-Length");
  return new Response(JSON.stringify({ ...metadata,
    grant_types_supported: [...(metadata.grant_types_supported ?? []), DEVICE_GRANT],
    device_authorization_endpoint: `${env.ORIGIN}/oauth/device` }), { status: answer.status, headers });
}

/** POST /oauth/revoke: RFC 7009's revocation, which the provider answers at its token endpoint. */
export function revokeRoute({ request, env, ctx }: Context): Promise<Response> {
  return provider(env, ctx, request, undefined, "/oauth/token");
}

/** POST /oauth/token: the device grant here; every other grant the provider's, a refresh watched for reuse. */
export async function tokenRoute(context: Context): Promise<Response> {
  const { request, env, ctx } = context;
  const body = await request.text();
  const form = new URLSearchParams(body);
  const grant = form.get("grant_type");
  if (grant === DEVICE_GRANT) return pollDevice(env, ctx, form);
  const answer = await provider(env, ctx, request, body);
  if (grant !== "refresh_token") return answer;
  const presented = form.get("refresh_token") ?? "";
  const used = `refresh-used:${await sha256(presented)}`;
  if (answer.ok) {
    await env.OAUTH_KV.put(used, "1", { expirationTtl: REFRESH_SECONDS });
  } else if (answer.status === 400 && (await answer.clone().json<{ error?: string }>().catch(() => null))?.error === "invalid_grant"
             && await env.OAUTH_KV.get(used)) {
    // A refresh token that worked once and is refused now was rotated away: whoever holds it is not the client
    // that rotated it, or that client lost a pair it was given. Either way the grant ends.
    const [user, grantId] = presented.split(":");
    await (await helpers(env)).revokeGrant(grantId, user);
    await env.OAUTH_KV.delete(used);
  }
  return answer;
}

/** The authorization request `request` carries, or the answer that refuses it. */
async function parsed(api: OAuthHelpers, request: Request): Promise<AuthRequest | Response> {
  try {
    return await api.parseAuthRequest(request);
  } catch (error) {
    if (error instanceof AuthorizationError && error.redirectTo) return redirect(error.redirectTo);
    if (error instanceof AuthorizationError) return consentFailed(error.description);
    if (error instanceof CimdFetchError) return consentFailed("This app could not be verified: its description could not be read.");
    throw error;
  }
}

/** GET /oauth/authorize: an app asks to act for the person; signed in, they are asked whether it may. */
export async function authorizeRoute({ request, env, url }: Context): Promise<Response> {
  const api = await helpers(env);
  const asked = await parsed(api, request);
  if (asked instanceof Response) return asked;
  const session = await signedIn(request, env);
  if (!session) return redirect(`/signin?next=${encodeURIComponent(url.pathname + url.search)}`);
  const details = await api.describeConsent(asked);
  const consent = await api.beginConsent(asked);
  return consentPage({ ...details, scope: scopesOf(details.scope) }, consent.handle, consent.headers,
    (await personOf(env, session.account)) ?? { email: "", name: "" }, url.pathname + url.search);
}

/** POST /oauth/authorize: the person's answer. Allowed, the app's grant is made for the scopes the form carries
 * (the page's: every one asked for). The service's own page posted by a browser no longer signed in goes to sign in
 * and back to the question it was answering (`asked`, an authorization request of this service, parsed again there). */
export async function consentRoute({ request, env }: Context): Promise<Response> {
  const api = await helpers(env);
  const session = await signedIn(request, env);
  const form = new URLSearchParams(await request.clone().text());
  if (!session) {
    const asked = nextPath(form.get("asked"), "");
    if (sameOrigin(request) && asked.startsWith("/oauth/authorize?")) {
      return redirect(`/signin?next=${encodeURIComponent(asked)}`);
    }
    return consentFailed("Sign in to cad.fun again, then start from the app.", 401);
  }
  const handle = form.get("handle") ?? "";
  try {
    if (form.get("decision") !== "allow") {
      const denied = await api.denyConsent(request, handle);
      return new Response(null, { status: 302, headers: denied.headers });
    }
    const kept = form.getAll("scope").length ? scopesOf(form.getAll("scope")) : [];
    if (!kept.length) return consentFailed("Allow at least one of the scopes, or deny.");
    const approved = await api.approveConsent(request, handle, { scope: kept });
    const { redirectTo } = await api.completeAuthorization({ request: approved.request, userId: session.account,
      metadata: {}, scope: approved.request.scope, props: { account: session.account } satisfies Props });
    approved.headers.set("Location", redirectTo);
    return new Response(null, { status: 302, headers: approved.headers });
  } catch (error) {
    if (error instanceof AuthorizationError) return consentFailed(error.description);
    throw error;
  }
}

/** A computer or an app that acts for an account: a grant, as the account page lists it. */
export interface Connected {
  id: string;
  /** What it is called: `cad` for a computer signed in by `cad login`; the domain of an app known by its metadata
   * document; else the name the app gave itself when it registered, which nothing vouches for. */
  name: string;
  /** Whether `name` is the app's own word for itself. */
  claimed: boolean;
  scopes: string[];
  /** When it was connected, in milliseconds. */
  since: number;
}

/** The most grants the account page lists. */
export const CONNECTED_SHOWN = 100;

/** The computers and apps that act for `account`, the newest first, `CONNECTED_SHOWN` at most (`more` where the
 * account has more). No app's metadata document is fetched to name it: its domain is in its id. */
export async function connectedTo(env: Env, account: string): Promise<{ apps: Connected[]; more: boolean }> {
  const api = await helpers(env);
  const page = await api.listUserGrants(account, { limit: CONNECTED_SHOWN });
  const apps = await Promise.all(page.items.map(async (grant): Promise<Connected> => {
    const about = { id: grant.id, scopes: grant.scope, since: grant.createdAt * 1000 };
    if (grant.clientId === CLI) return { ...about, name: "cad", claimed: false };
    if (URL.canParse(grant.clientId) && grant.clientId.startsWith("https://")) {
      return { ...about, name: new URL(grant.clientId).hostname, claimed: false };
    }
    const client = await api.lookupClient(grant.clientId).catch(() => null);
    return { ...about, name: client?.clientName || "An app with no name", claimed: true };
  }));
  return { apps: apps.sort((a, b) => b.since - a.since), more: !!page.cursor };
}

/** Ends the grant `id` of `account`, and every token of it: whether the account had it (the provider keeps a
 * grant under its account's id, so an id reaches no other account's). */
export async function disconnect(env: Env, account: string, id: string): Promise<boolean> {
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(id) || !(await env.OAUTH_KV.get(`grant:${account}:${id}`))) return false;
  await (await helpers(env)).revokeGrant(id, account);
  return true;
}
