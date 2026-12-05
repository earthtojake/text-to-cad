/**
 * The browser's session: the cookie `cad_session` (HttpOnly, Secure, SameSite=Lax), 32 random bytes whose SHA-256
 * D1's `sessions` keeps. It lives 30 days from its last use: a use renews it, at most once an hour, the row and the
 * browser's cookie together, as that use is answered (`renewed`).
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

/** The requests whose use found their session due its renewal, each with the session's token: the answer to one
 * renews it (`renewed`). */
const DUE = new WeakMap<Request, string>();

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

/** The account a session's token signs in, and whether the session is due its renewal (its last one is older than
 * an hour); null for one that is unknown or has expired, or whose account is suspended (kept, it signs in again
 * once the suspension is lifted). */
export async function sessionAccount(env: Env, token: string): Promise<{ account: string; due: boolean } | null> {
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) return null;
  const now = Date.now();
  const row = await env.DB.prepare("SELECT s.account, s.used FROM sessions s JOIN accounts a ON a.id = s.account "
    + "WHERE s.hash = ? AND s.expires > ? AND a.suspended IS NULL").bind(await sha256(token), stamp(now))
    .first<{ account: string; used: string }>();
  return row ? { account: row.account, due: Date.parse(row.used) < now - RENEW_SECONDS * 1000 } : null;
}

/** The answer to `request`, with the session its use found due renewed: the row lives 30 days from now, and the
 * answer sets the cookie again as the sign-in set it, so the browser keeps it as long. Two answers are left as they
 * are, their session as it was: one that sets the cookie itself (a sign-in's, a sign-out's, a deleted account's),
 * and one a cache may give again without asking (`Cache-Control` with neither `no-store` nor `no-cache`: a pack's),
 * which is no place for one browser's cookie; the session is still due at its next use, whose answer renews it.
 * `answer` is one whose headers can be set (the router's `finished`). */
export async function renewed(request: Request, env: Env, answer: Response): Promise<Response> {
  const token = DUE.get(request);
  if (token === undefined) return answer;
  if (answer.headers.getSetCookie().some((line) => line.startsWith(`${COOKIE}=`))) return answer;
  if (!/\bno-(store|cache)\b/.test(answer.headers.get("Cache-Control") ?? "")) return answer;
  const now = Date.now();
  const kept = await env.DB.prepare("UPDATE sessions SET used = ?1, expires = ?2 WHERE hash = ?3")
    .bind(stamp(now), stamp(now + SESSION_SECONDS * 1000), await sha256(token)).run();
  // A session the request itself ended has no row, and no cookie to keep.
  if (kept.meta.changes) answer.headers.append("Set-Cookie", sessionCookie(token));
  return answer;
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
 * with its token, for a page that ends it or sets the cookie again. A session due its renewal is noted by the
 * request, whose answer renews it (`renewed`). */
export async function signedIn(request: Request, env: Env): Promise<{ account: string; token: string } | null> {
  const token = cookie(request, COOKIE);
  if (!token) return null;
  if (!SAFE.has(request.method) && !sameOrigin(request)) return null;
  const session = await sessionAccount(env, token);
  if (!session) return null;
  if (session.due) DUE.set(request, token);
  return { account: session.account, token };
}
