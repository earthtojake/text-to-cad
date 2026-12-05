/**
 * The device flow (RFC 8628), which `cad login` signs in by.
 *
 * - `POST /oauth/device` (`client_id=cad-cli`, `scope`): a flow, kept in KV for its 10 minutes under its device
 *   code's SHA-256 (the code itself only the computer holds), and its user code's record pointing at it.
 * - `GET /device[?code=...]`, behind the session: the code, the account it would sign in, how long ago cad login
 *   asked, and "Sign in cad on a computer? Allow / Deny"; `POST /device` records the answer.
 * - The device grant of `POST /oauth/token`: `authorization_pending` until the person answers, `slow_down` for an
 *   ask sooner than the interval (which grows by 5 seconds), `access_denied`, `expired_token`; once allowed, the
 *   tokens. They are made at that ask, never kept: the service completes an authorization for `cad-cli` through the
 *   provider (a PKCE pair of its own) and trades the code itself, so the answer is the provider's own token
 *   response, for the API's resource. A flow answers with tokens once.
 *
 * Each computer signed in keeps a grant of its own: completing one never ends another's.
 */

import type { Env } from "../env";
import { json, refuse } from "../http";
import { devicePage, deviceDone } from "../pages/device";
import { redirect } from "../pages/page";
import type { Context } from "../worker";
import { emailOf } from "./accounts";
import { apiResource, authorization, CLI, cliRedirect, helpers, scopesOf, type Props } from "./provider";
import { challenge, secret, sha256 } from "./secrets";
import { signedIn } from "./sessions";
import { fields, signinAllowed } from "./signin";

export const DEVICE_SECONDS = 600;
export const INTERVAL_SECONDS = 5;
/** What a `slow_down` adds to the interval (RFC 8628 3.5). */
const SLOWER_SECONDS = 5;
// The letters of a user code: consonants of no confusable shape, so a code spells no word (RFC 8628 6.1).
const LETTERS = "BCDFGHJKLMNPQRSTVWXZ";

interface Flow {
  user_code: string;
  scope: string[];
  /** When the flow expires, and when it was last asked, in milliseconds. */
  expires: number;
  asked: number;
  interval: number;
  state: "pending" | "allowed" | "denied";
  account?: string;
}

/** The OAuth error answer of the token endpoint. */
function oauthError(error: string, description: string, status = 400): Response {
  return json(status, { error, error_description: description });
}

function userCode(): string {
  const letters = [...crypto.getRandomValues(new Uint8Array(8))].map((byte) => LETTERS[byte % LETTERS.length]);
  return `${letters.slice(0, 4).join("")}-${letters.slice(4).join("")}`;
}

/** A code as a person typed it, in the form the service writes it (`WDJB-MJHT`); null for what is none. */
export function normalCode(typed: string): string | null {
  const letters = typed.toUpperCase().replace(/[^A-Z]/g, "");
  if (letters.length !== 8 || [...letters].some((letter) => !LETTERS.includes(letter))) return null;
  return `${letters.slice(0, 4)}-${letters.slice(4)}`;
}

/** Keeps a flow until a while after it expires, so an ask past its end is told so rather than that it is unknown. */
async function keep(env: Env, hash: string, flow: Flow): Promise<void> {
  await env.OAUTH_KV.put(`device:${hash}`, JSON.stringify(flow), { expiration: Math.ceil(flow.expires / 1000) + 300 });
}

/** POST /oauth/device: a new flow for `cad`. */
export async function deviceStart({ request, env }: Context): Promise<Response> {
  const form = new URLSearchParams(await request.text());
  if (form.get("client_id") !== CLI) return oauthError("invalid_client", `Only ${CLI} signs in by a device code.`, 401);
  const scope = scopesOf(form.get("scope"));
  if (!scope.length) return oauthError("invalid_scope", "The scopes are cad:read and cad:build.");
  if (!(await signinAllowed(request, env))) {
    return refuse("rate_limited", "Too many sign-ins from here: wait a minute.", {}, { "Retry-After": "60" });
  }
  const code = secret();
  const user_code = userCode();
  const hash = await sha256(code);
  const now = Date.now();
  await keep(env, hash, { user_code, scope, expires: now + DEVICE_SECONDS * 1000, asked: 0,
    interval: INTERVAL_SECONDS, state: "pending" });
  await env.OAUTH_KV.put(`device-user:${user_code}`, hash, { expirationTtl: DEVICE_SECONDS });
  return json(200, { device_code: code, user_code, verification_uri: `${env.ORIGIN}/device`,
    verification_uri_complete: `${env.ORIGIN}/device?code=${user_code}`, expires_in: DEVICE_SECONDS,
    interval: INTERVAL_SECONDS });
}

/** The device grant of POST /oauth/token. */
export async function pollDevice(env: Env, ctx: ExecutionContext, form: URLSearchParams): Promise<Response> {
  if (form.get("client_id") !== CLI) return oauthError("invalid_client", `Only ${CLI} signs in by a device code.`, 401);
  const code = form.get("device_code") ?? "";
  const hash = await sha256(code);
  const flow = code ? await env.OAUTH_KV.get<Flow>(`device:${hash}`, "json") : null;
  if (!flow) return oauthError("invalid_grant", "No sign-in has this device code.");
  const now = Date.now();
  if (flow.expires <= now) {
    await env.OAUTH_KV.delete(`device:${hash}`);
    return oauthError("expired_token", "The code expired before it was allowed: sign in again.");
  }
  if (flow.state === "denied") {
    await env.OAUTH_KV.delete(`device:${hash}`);
    return oauthError("access_denied", "The sign-in was denied.");
  }
  if (flow.state === "pending") {
    // A second of slack: two asks an interval apart may arrive a little closer.
    const soon = now - flow.asked < (flow.interval - 1) * 1000;
    await keep(env, hash, { ...flow, asked: now, interval: flow.interval + (soon ? SLOWER_SECONDS : 0) });
    return soon ? oauthError("slow_down", `Ask at most every ${flow.interval + SLOWER_SECONDS} seconds.`)
      : oauthError("authorization_pending", "The sign-in waits for its person.");
  }
  // Allowed: the flow answers once, with tokens made now.
  await env.OAUTH_KV.delete(`device:${hash}`);
  return tokens(env, ctx, flow.account!, flow.scope);
}

/** A new grant of `cad-cli` for `account`, and its first pair: the provider's token response. */
async function tokens(env: Env, ctx: ExecutionContext, account: string, scope: string[]): Promise<Response> {
  const api = await helpers(env);
  const verifier = secret();
  const asked = new URL(`${env.ORIGIN}/oauth/authorize`);
  asked.search = new URLSearchParams({ response_type: "code", client_id: CLI, redirect_uri: cliRedirect(env),
    scope: scope.join(" "), state: secret(16), code_challenge: await challenge(verifier),
    code_challenge_method: "S256", resource: apiResource(env) }).toString();
  const request = await api.parseAuthRequest(new Request(asked));
  const { redirectTo } = await api.completeAuthorization({ request, userId: account, metadata: { via: "device" },
    scope, props: { account } satisfies Props, revokeExistingGrants: false });
  const code = new URL(redirectTo).searchParams.get("code") ?? "";
  const trade = new Request(`${env.ORIGIN}/oauth/token`, { method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "authorization_code", code, redirect_uri: cliRedirect(env), client_id: CLI,
      code_verifier: verifier, resource: apiResource(env) }) });
  return authorization(env).fetch(trade, env, ctx);
}

/** The flow a user code names, still waiting for its person: its key and itself. */
async function waiting(env: Env, typed: string): Promise<{ hash: string; flow: Flow } | null> {
  const code = normalCode(typed);
  const hash = code ? await env.OAUTH_KV.get(`device-user:${code}`) : null;
  const flow = hash ? await env.OAUTH_KV.get<Flow>(`device:${hash}`, "json") : null;
  return hash && flow && flow.state === "pending" && flow.expires > Date.now() ? { hash, flow } : null;
}

/** GET /device: behind the session, the code to enter, or the one given and the question. */
export async function devicePageRoute({ request, env, url }: Context): Promise<Response> {
  const session = await signedIn(request, env);
  if (!session) return redirect(`/signin?next=${encodeURIComponent(url.pathname + url.search)}`);
  const typed = url.searchParams.get("code");
  if (typed === null) return devicePage({});
  const found = await waiting(env, typed);
  if (!found) return devicePage({ refusal: "That code is unknown or has expired: run cad login again.", status: 404 });
  return devicePage({ code: found.flow.user_code, email: (await emailOf(env, session.account)) ?? "",
    ago: Date.now() - (found.flow.expires - DEVICE_SECONDS * 1000) });
}

/** POST /device: the person's answer to a code. */
export async function deviceAnswerRoute({ request, env }: Context): Promise<Response> {
  const session = await signedIn(request, env);
  if (!session) return redirect("/signin?next=%2Fdevice");
  if (!(await signinAllowed(request, env))) return devicePage({ refusal: "Too many tries from here: wait a minute.", status: 429 });
  const given = await fields(request);
  const found = await waiting(env, given.code ?? "");
  if (!found) return devicePage({ refusal: "That code is unknown or has expired: run cad login again.", status: 404 });
  const allowed = given.decision === "allow";
  await keep(env, found.hash, { ...found.flow, state: allowed ? "allowed" : "denied",
    account: allowed ? session.account : undefined });
  await env.OAUTH_KV.delete(`device-user:${found.flow.user_code}`);
  return deviceDone(allowed);
}
