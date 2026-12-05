/**
 * The browser's session: the cookie `cad_session` (HttpOnly, Secure, SameSite=Lax), 32 random bytes whose SHA-256
 * D1's `sessions` keeps. It lives 30 days from its last use: a use renews it, at most once an hour.
 *
 * A session answers for a request that reads (GET, HEAD) from anywhere, and for one that changes something only
 * where the request comes from the service's own pages: its `Origin` is the request's own. SameSite=Lax already keeps
 * the cookie off another site's form; the origin keeps it off another page of the same site.
 */

import type { Env } from "../env";
import { secret, sha256, stamp } from "./secrets";

export const COOKIE = "cad_session";
/** How long a session lives after its last use. */
export const SESSION_SECONDS = 30 * 24 * 3600;
/** A use renews a session only where its last renewal is older than this. */
const RENEW_SECONDS = 3600;

const SAFE = new Set(["GET", "HEAD"]);

/** A request's cookie of `name`, or null. */
export function cookie(request: Request, name: string): string | null {
  for (const part of (request.headers.get("Cookie") ?? "").split(";")) {
    const at = part.indexOf("=");
    if (at > 0 && part.slice(0, at).trim() === name) return part.slice(at + 1).trim();
  }
  return null;
}

/** The `Set-Cookie` of a session's token, or of none (which ends it in the browser). */
export function sessionCookie(token: string | null): string {
  return token === null
    ? `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`
    : `${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${SESSION_SECONDS}`;
}

/** A new session for `account`: its token, which only the cookie holds. */
export async function startSession(env: Env, account: string): Promise<string> {
  const token = secret();
  const now = Date.now();
  await env.DB.prepare("INSERT INTO sessions (hash, account, created, expires, used) VALUES (?1, ?2, ?3, ?4, ?3)")
    .bind(await sha256(token), account, stamp(now), stamp(now + SESSION_SECONDS * 1000)).run();
  return token;
}

/** The account a session's token signs in, renewing the session; null for one that is unknown or has expired, or
 * whose account is suspended (kept, it signs in again once the suspension is lifted). */
export async function sessionAccount(env: Env, token: string): Promise<string | null> {
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) return null;
  const hash = await sha256(token);
  const now = Date.now();
  const row = await env.DB.prepare("SELECT s.account, s.used FROM sessions s JOIN accounts a ON a.id = s.account "
    + "WHERE s.hash = ? AND s.expires > ? AND a.suspended IS NULL").bind(hash, stamp(now)).first<{ account: string; used: string }>();
  if (!row) return null;
  if (Date.parse(row.used) < now - RENEW_SECONDS * 1000) {
    await env.DB.prepare("UPDATE sessions SET used = ?1, expires = ?2 WHERE hash = ?3")
      .bind(stamp(now), stamp(now + SESSION_SECONDS * 1000), hash).run();
  }
  return row.account;
}

/** Ends a session. */
export async function endSession(env: Env, token: string): Promise<void> {
  await env.DB.prepare("DELETE FROM sessions WHERE hash = ?").bind(await sha256(token)).run();
}

/** Whether `request` comes from the service's own pages: its `Origin` is its own. */
export function sameOrigin(request: Request): boolean {
  return request.headers.get("Origin") === new URL(request.url).origin;
}

/** The account the request's session signs in, where the session may answer for this request (see the module):
 * with its token, for a page that ends it or sets the cookie again. */
export async function signedIn(request: Request, env: Env): Promise<{ account: string; token: string } | null> {
  const token = cookie(request, COOKIE);
  if (!token) return null;
  if (!SAFE.has(request.method) && !sameOrigin(request)) return null;
  const account = await sessionAccount(env, token);
  return account ? { account, token } : null;
}
