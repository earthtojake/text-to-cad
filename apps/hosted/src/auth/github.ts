/**
 * Signing in with GitHub: its OAuth app's web flow with PKCE, scope `read:user user:email`. The identity is
 * `github:<numeric id>`, and its address the account's primary one, which GitHub must have verified; an account with
 * none goes on by an email code (`emailStep`).
 */

import type { Env } from "../env";
import { nextPath, redirect } from "../pages/page";
import { signinFailed } from "../pages/signin";
import type { Context } from "../worker";
import { challenge, secret } from "./secrets";
import { beginTrip, emailStep, END_TRIP, finish, resumeTrip, SIGNED_IN, type Trip } from "./signin";

const AUTHORIZE = "https://github.com/login/oauth/authorize";
const TOKEN = "https://github.com/login/oauth/access_token";
const API = "https://api.github.com";

function callback(origin: string): string {
  return `${origin}/signin/github/callback`;
}

/** GET /signin/github: on to GitHub. */
export async function githubStart({ env, url }: Context): Promise<Response> {
  const next = nextPath(url.searchParams.get("next"), SIGNED_IN);
  if (!env.GITHUB_CLIENT_ID) return signinFailed("Signing in with GitHub is not set up here.", next, 404);
  const verifier = secret();
  const { state, cookie } = await beginTrip(env, { provider: "github", next, verifier });
  const to = new URL(AUTHORIZE);
  to.search = new URLSearchParams({ client_id: env.GITHUB_CLIENT_ID, redirect_uri: callback(env.ORIGIN),
    scope: "read:user user:email", state, code_challenge: await challenge(verifier), code_challenge_method: "S256",
    allow_signup: "true" }).toString();
  return redirect(to.toString(), { "Set-Cookie": cookie });
}

interface GithubEmail {
  email: string;
  primary: boolean;
  verified: boolean;
}

async function api<T>(path: string, token: string): Promise<T | null> {
  const answer = await fetch(`${API}${path}`, { headers: { Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json", "User-Agent": "cad.fun" } });
  return answer.ok ? answer.json<T>() : null;
}

/** GET /signin/github/callback: GitHub's answer, traded for who signed in; the round trip it ends forgotten. */
export async function githubCallback({ request, env, url }: Context): Promise<Response> {
  const trip = await resumeTrip(request, env, "github");
  if (!trip) return signinFailed("This sign-in expired or was started in another browser.", SIGNED_IN);
  const answer = await signedInWithGithub(env, url, trip);
  answer.headers.append("Set-Cookie", END_TRIP);
  return answer;
}

async function signedInWithGithub(env: Env, url: URL, trip: Trip): Promise<Response> {
  const code = url.searchParams.get("code");
  if (!code) return signinFailed("GitHub did not sign you in.", trip.next);
  const traded = await fetch(TOKEN, { method: "POST", headers: { Accept: "application/json",
    "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({
    client_id: env.GITHUB_CLIENT_ID ?? "", client_secret: env.GITHUB_CLIENT_SECRET ?? "", code,
    redirect_uri: callback(env.ORIGIN), code_verifier: trip.verifier ?? "" }) });
  const token = traded.ok ? (await traded.json<{ access_token?: string }>()).access_token : undefined;
  if (!token) return signinFailed("GitHub did not sign you in.", trip.next, 502);
  const user = await api<{ id: number; login: string; name: string | null }>("/user", token);
  const emails = await api<GithubEmail[]>("/user/emails", token);
  if (!user || typeof user.id !== "number" || !Array.isArray(emails)) {
    return signinFailed("GitHub did not say who you are.", trip.next, 502);
  }
  const primary = emails.find((entry) => entry.primary && entry.verified);
  if (!primary) return emailStep("GitHub", emails.find((entry) => entry.primary)?.email ?? "", trip.next);
  return finish(env, { provider: "github", subject: String(user.id), email: primary.email,
    name: user.name || user.login }, trip.next);
}
