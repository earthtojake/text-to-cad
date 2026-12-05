/**
 * Signing in with Google: OpenID Connect's code flow, scope `openid email profile`, with PKCE and a nonce. The
 * identity is `google:<sub>`, and its address the ID token's `email`, which `email_verified` must vouch for; an
 * account whose address it does not goes on by an email code (`emailStep`).
 *
 * The ID token comes straight from Google's token endpoint over TLS, so its claims are read without checking its
 * signature (OpenID Connect Core 3.1.3.7); its issuer, audience, expiry and nonce are checked.
 */

import type { Env } from "../env";
import { nextPath, redirect } from "../pages/page";
import { signinFailed } from "../pages/signin";
import type { Context } from "../worker";
import { challenge, secret } from "./secrets";
import { beginTrip, emailStep, END_TRIP, finish, resumeTrip, SIGNED_IN, type Trip } from "./signin";

const AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth";
const TOKEN = "https://oauth2.googleapis.com/token";
const ISSUERS = new Set(["https://accounts.google.com", "accounts.google.com"]);

function callback(origin: string): string {
  return `${origin}/signin/google/callback`;
}

/** GET /signin/google: on to Google. */
export async function googleStart({ env, url }: Context): Promise<Response> {
  const next = nextPath(url.searchParams.get("next"), SIGNED_IN);
  if (!env.GOOGLE_CLIENT_ID) return signinFailed("Signing in with Google is not set up here.", next, 404);
  const verifier = secret();
  const nonce = secret();
  const { state, cookie } = await beginTrip(env, { provider: "google", next, verifier, nonce });
  const to = new URL(AUTHORIZE);
  to.search = new URLSearchParams({ client_id: env.GOOGLE_CLIENT_ID, redirect_uri: callback(env.ORIGIN),
    response_type: "code", scope: "openid email profile", state, nonce, code_challenge: await challenge(verifier),
    code_challenge_method: "S256", prompt: "select_account" }).toString();
  return redirect(to.toString(), { "Set-Cookie": cookie });
}

interface Claims {
  iss?: string;
  aud?: string | string[];
  exp?: number;
  nonce?: string;
  sub?: string;
  email?: string;
  email_verified?: boolean | string;
  name?: string;
}

/** An ID token's claims, or null for what is no JWT. */
function claims(token: string): Claims | null {
  const part = token.split(".")[1];
  if (!part) return null;
  try {
    const text = atob(part.replace(/-/g, "+").replace(/_/g, "/"));
    const json = new TextDecoder().decode(Uint8Array.from(text, (char) => char.charCodeAt(0)));
    const found = JSON.parse(json);
    return found && typeof found === "object" ? found : null;
  } catch {
    return null;
  }
}

/** GET /signin/google/callback: Google's answer, traded for who signed in; the round trip it ends forgotten. */
export async function googleCallback({ request, env, url }: Context): Promise<Response> {
  const trip = await resumeTrip(request, env, "google");
  if (!trip) return signinFailed("This sign-in expired or was started in another browser.", SIGNED_IN);
  const answer = await signedInWithGoogle(env, url, trip);
  answer.headers.append("Set-Cookie", END_TRIP);
  return answer;
}

async function signedInWithGoogle(env: Env, url: URL, trip: Trip): Promise<Response> {
  const code = url.searchParams.get("code");
  if (!code) return signinFailed("Google did not sign you in.", trip.next);
  const traded = await fetch(TOKEN, { method: "POST", headers: { Accept: "application/json",
    "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ grant_type: "authorization_code",
    code, client_id: env.GOOGLE_CLIENT_ID ?? "", client_secret: env.GOOGLE_CLIENT_SECRET ?? "",
    redirect_uri: callback(env.ORIGIN), code_verifier: trip.verifier ?? "" }) });
  const idToken = traded.ok ? (await traded.json<{ id_token?: string }>()).id_token : undefined;
  const said = idToken ? claims(idToken) : null;
  const audience = Array.isArray(said?.aud) ? said.aud : [said?.aud];
  if (!said || !ISSUERS.has(said.iss ?? "") || !audience.includes(env.GOOGLE_CLIENT_ID)
      || typeof said.exp !== "number" || said.exp * 1000 < Date.now() || said.nonce !== trip.nonce
      || typeof said.sub !== "string" || typeof said.email !== "string") {
    return signinFailed("Google did not say who you are.", trip.next, 502);
  }
  if (said.email_verified !== true && said.email_verified !== "true") return emailStep("Google", said.email, trip.next);
  return finish(env, { provider: "google", subject: said.sub, email: said.email, name: said.name ?? "" }, trip.next);
}
