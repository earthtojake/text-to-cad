/**
 * Signing in: the page that offers the ways (`GET /signin`), how each ends (a session and its cookie, then the page
 * the person came from), signing out, and what GitHub's and Google's round trips keep between their two halves.
 *
 * A round trip through another provider is bound to the browser that started it: its `state` is random, the browser
 * holds it in the cookie `cad_signin` (10 minutes, sent only under /signin), and KV keeps what the second half needs
 * under its SHA-256, read once.
 *
 * Signing out says so on the sign-in page: ending a session sets the cookie `cad_signed_out` (30 seconds, sent only
 * under /signin, holding nothing), and the page shows "Signed out." while the browser carries it. Only a sign-out
 * that ended a session sets it, so no link can make the page say so; it is left to run out rather than cleared when
 * read, since the home signs out by a script's request, which follows the redirect before the browser itself does.
 */

import type { Env } from "../env";
import { nextPath, redirect } from "../pages/page";
import { signinFailed, signinPage } from "../pages/signin";
import { suspensionOf } from "../abuse";
import { clientAddress } from "../http";
import type { Context } from "../worker";
import { normalEmail, plausibleEmail, signIn, type Identity } from "./accounts";
import { cookie, endSession, sameOrigin, sessionCookie, signedIn, startSession } from "./sessions";
import { secret, sha256 } from "./secrets";

/** Where a sign-in goes where it names nowhere (no `next`, or one that is no path of the service): the home. */
export const SIGNED_IN = "/home";

/** How long a provider's round trip may take. */
const TRIP_SECONDS = 600;
const TRIP_COOKIE = "cad_signin";
const OUT_COOKIE = "cad_signed_out";
const OUT_SECONDS = 30;

/** The fields of a form, or of a JSON object, a page posts. */
export async function fields(request: Request): Promise<Record<string, string>> {
  const type = request.headers.get("Content-Type") ?? "";
  if (type.startsWith("application/json")) {
    const body = await request.json().catch(() => null);
    if (!body || typeof body !== "object") return {};
    return Object.fromEntries(Object.entries(body).filter(([, value]) => typeof value === "string")) as Record<string, string>;
  }
  const form = new URLSearchParams(await request.text());
  return Object.fromEntries(form);
}

/** Whether `request`'s client (its address, an IPv6 one by its /64: `clientAddress`) may make another sign-in request
 * this minute (`LIMIT_SIGNIN`). */
export async function signinAllowed(request: Request, env: Env): Promise<boolean> {
  return (await env.LIMIT_SIGNIN.limit({ key: clientAddress(request) })).success;
}

/** Ends a sign-in as `identity`: a session and its cookie, and on to `next`; for an account an operator suspended, no
 * session, and the page that says why in one line. */
export async function finish(env: Env, identity: Identity, next: string, headers: HeadersInit = {}): Promise<Response> {
  const account = await signIn(env, identity);
  const suspended = await suspensionOf(env, account);
  if (suspended !== null) return signinFailed(suspended, next, 403, headers);
  const token = await startSession(env, account);
  const answer = new Headers(headers);
  answer.append("Set-Cookie", sessionCookie(token));
  return redirect(next, answer);
}

/** Where a provider signed someone in but vouches for no address of theirs: the sign-in page's email step alone,
 * saying why, with the address the provider named (unverified) filled in where it named one, and on to `next` once a
 * code confirms it. The sign-in is then the email code's: nothing of the provider's answer is kept. */
export function emailStep(provider: string, named: string, next: string): Response {
  const email = normalEmail(named);
  return signinPage({ next, github: false, google: false, emailOnly: true, email: plausibleEmail(email) ? email : "",
    note: `${provider} has no verified email address for this account. Enter yours and confirm it with a code.` });
}

/** GET /signin: the ways to sign in, or straight on where a session is already signed in. */
export async function signinRoute({ request, env, url }: Context): Promise<Response> {
  const next = nextPath(url.searchParams.get("next"), SIGNED_IN);
  if (await signedIn(request, env)) return redirect(next);
  return signinPage({ next, github: !!env.GITHUB_CLIENT_ID, google: !!env.GOOGLE_CLIENT_ID,
    note: cookie(request, OUT_COOKIE) ? "Signed out." : undefined });
}

/** POST /signout, from the service's own page: the session ends, here and in the browser, and on to the sign-in page
 * (with the form's `next`, where it names one, for a page that offers to sign in as someone else), which says
 * "Signed out." where a session was ended. Posted from anywhere else, it changes nothing, in the browser either. */
export async function signoutRoute({ request, env }: Context): Promise<Response> {
  if (!sameOrigin(request)) return redirect("/signin");
  const session = await signedIn(request, env);
  if (session) await endSession(env, session.token);
  const next = nextPath((await fields(request)).next, "");
  const headers = new Headers({ "Set-Cookie": sessionCookie(null) });
  if (session) {
    headers.append("Set-Cookie", `${OUT_COOKIE}=1; Path=/signin; HttpOnly; Secure; SameSite=Lax; Max-Age=${OUT_SECONDS}`);
  }
  return redirect(next ? `/signin?next=${encodeURIComponent(next)}` : "/signin", headers);
}

/** What a provider's round trip keeps between its halves. */
export interface Trip {
  provider: string;
  next: string;
  verifier?: string;
  nonce?: string;
}

/** Starts a round trip: its `state`, kept with `trip`, and the cookie that binds it to this browser. */
export async function beginTrip(env: Env, trip: Trip): Promise<{ state: string; cookie: string }> {
  const state = secret();
  await env.OAUTH_KV.put(`signin:${await sha256(state)}`, JSON.stringify(trip), { expirationTtl: TRIP_SECONDS });
  return { state, cookie: `${TRIP_COOKIE}=${state}; Path=/signin; HttpOnly; Secure; SameSite=Lax; Max-Age=${TRIP_SECONDS}` };
}

/** The cookie that forgets a round trip. */
export const END_TRIP = `${TRIP_COOKIE}=; Path=/signin; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;

/** The round trip a provider's answer ends, once: its `state` must be the one this browser started; null for
 * none. */
export async function resumeTrip(request: Request, env: Env, provider: string): Promise<Trip | null> {
  const state = new URL(request.url).searchParams.get("state");
  if (!state || cookie(request, TRIP_COOKIE) !== state) return null;
  const key = `signin:${await sha256(state)}`;
  const trip = await env.OAUTH_KV.get<Trip>(key, "json");
  if (!trip || trip.provider !== provider) return null;
  await env.OAUTH_KV.delete(key);
  return trip;
}
