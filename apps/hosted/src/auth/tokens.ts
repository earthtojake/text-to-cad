/**
 * Personal tokens, for CI through `CAD_TOKEN`: `cad_pat_` and 43 base64url characters (32 random bytes). D1's
 * `tokens` keeps each one's SHA-256, its name, its scopes, and when it expires (never, or after 30, 90 or 365 days)
 * and was last used. They are made, listed and revoked only by a browser signed in to the account (`/v1/tokens`
 * and `/account`): a token never makes another.
 */

import type { Env } from "../env";
import { json, refuse } from "../http";
import type { Context } from "../worker";
import type { Caller } from "./authenticate";
import { SCOPES, type Scope } from "./scopes";
import { newId, secret, sha256, stamp } from "./secrets";

export const PREFIX = "cad_pat_";
export const DAYS = [30, 90, 365] as const;
/** The most tokens an account holds. */
export const MOST_TOKENS = 100;
/** A use is written down at most once in this many seconds. */
const USED_SECONDS = 3600;

interface Row {
  id: string;
  name: string;
  scopes: string;
  created: string;
  expires: string | null;
  used: string | null;
}

/** A token as the API shows it: never its secret, which only the answer that made it holds. */
function shown(row: Row) {
  return { id: row.id, name: row.name, scopes: row.scopes.split(" "), created: row.created, expires: row.expires,
    used: row.used };
}

/** The caller a personal token signs in, or null for one that is unknown or has expired. */
export async function personalCaller(env: Env, token: string): Promise<Caller | null> {
  if (!/^cad_pat_[A-Za-z0-9_-]{43}$/.test(token)) return null;
  const hash = await sha256(token);
  const now = Date.now();
  const row = await env.DB.prepare("SELECT id, account, scopes, used FROM tokens WHERE hash = ?1 AND (expires IS NULL OR expires > ?2)")
    .bind(hash, stamp(now)).first<{ id: string; account: string; scopes: string; used: string | null }>();
  if (!row) return null;
  if (!row.used || Date.parse(row.used) < now - USED_SECONDS * 1000) {
    await env.DB.prepare("UPDATE tokens SET used = ? WHERE id = ?").bind(stamp(now), row.id).run();
  }
  const scopes = SCOPES.filter((scope) => row.scopes.split(" ").includes(scope));
  return { account: row.account, scopes: new Set(scopes), via: "bearer" };
}

/** The account's tokens, newest first. */
export async function listTokens(env: Env, account: string): Promise<ReturnType<typeof shown>[]> {
  const { results } = await env.DB.prepare("SELECT id, name, scopes, created, expires, used FROM tokens WHERE account = ? "
    + "ORDER BY created DESC, id").bind(account).all<Row>();
  return results.map(shown);
}

export type Made = { made: ReturnType<typeof shown> & { token: string } } | { refusal: Response };

/** A new token for `account` (see `POST /v1/tokens`). */
export async function makeToken(env: Env, account: string, given: { name?: unknown; days?: unknown; scopes?: unknown }): Promise<Made> {
  const name = typeof given.name === "string" ? given.name.trim() : "";
  if (!name || name.length > 100) return { refusal: refuse("bad_request", "A token's name is 1 to 100 characters.") };
  const days = given.days ?? null;
  if (days !== null && !DAYS.includes(days as (typeof DAYS)[number])) {
    return { refusal: refuse("bad_request", "A token's days are null (it never expires), 30, 90 or 365.") };
  }
  const asked = given.scopes ?? [...SCOPES];
  if (!Array.isArray(asked) || !asked.length || asked.some((scope) => !(SCOPES as readonly unknown[]).includes(scope))) {
    return { refusal: refuse("bad_request", `A token's scopes are some of ${SCOPES.join(", ")}.`) };
  }
  const scopes = SCOPES.filter((scope) => asked.includes(scope)) as Scope[];
  const held = await env.DB.prepare("SELECT count(*) AS n FROM tokens WHERE account = ?").bind(account).first<number>("n") ?? 0;
  if (held >= MOST_TOKENS) {
    return { refusal: refuse("quota_exceeded", `An account holds at most ${MOST_TOKENS} tokens: revoke one first.`,
      { limit: MOST_TOKENS, used: held }) };
  }
  const token = PREFIX + secret();
  const now = Date.now();
  const row: Row = { id: newId(), name, scopes: scopes.join(" "), created: stamp(now),
    expires: days === null ? null : stamp(now + (days as number) * 86_400_000), used: null };
  await env.DB.prepare("INSERT INTO tokens (id, account, name, hash, scopes, created, expires) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)")
    .bind(row.id, account, row.name, await sha256(token), row.scopes, row.created, row.expires).run();
  return { made: { ...shown(row), token } };
}

/** Revokes the account's token `id`: whether it held one. */
export async function revokeToken(env: Env, account: string, id: string): Promise<boolean> {
  const done = await env.DB.prepare("DELETE FROM tokens WHERE id = ? AND account = ?").bind(id, account).run();
  return done.meta.changes > 0;
}

/** GET /v1/tokens. */
export async function tokensListRoute({ env, caller }: Context): Promise<Response> {
  return json(200, { tokens: await listTokens(env, caller!.account) });
}

/** POST /v1/tokens `{name, days, scopes?}`: 201 and the token, shown this once. */
export async function tokensMakeRoute({ request, env, caller }: Context): Promise<Response> {
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object" || Array.isArray(body)) return refuse("bad_request", "Send a JSON object: {\"name\", \"days\"}.");
  const made = await makeToken(env, caller!.account, body);
  return "refusal" in made ? made.refusal : json(201, made.made);
}

/** DELETE /v1/tokens/:id: 204. */
export async function tokensRevokeRoute({ env, caller, params }: Context): Promise<Response> {
  if (!(await revokeToken(env, caller!.account, params.id))) return refuse("not_found", "This account holds no such token.");
  return new Response(null, { status: 204 });
}
