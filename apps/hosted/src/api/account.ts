/** `GET /v1/account`: who the caller is, how they sign in, and the account's usage against its plan's limits. */

import type { Env } from "../env";
import { json, refuse } from "../http";
import type { Context } from "../worker";

/** A variable's number, or `fallback` where it is no positive number. */
function limit(value: string | undefined, fallback: number): number {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : fallback;
}

/** The free plan's limits (the only plan), from the Worker's variables. */
export function limits(env: Env) {
  return {
    builder_seconds: limit(env.FREE_BUILDER_SECONDS, 18000),
    warm_builders: 1,
    idle_seconds: limit(env.IDLE_SECONDS, 90),
    build_seconds: limit(env.BUILD_SECONDS, 300),
    stored_bytes: limit(env.FREE_STORED_BYTES, 1073741824),
    build_bytes: limit(env.MAX_BUILD_BYTES, 268435456),
  };
}

/** The account `id` as the API answers it; null where there is none. */
export async function accountOf(env: Env, id: string) {
  const month = new Date().toISOString().slice(0, 7);
  const [person, identities, used, stored] = await env.DB.batch([
    env.DB.prepare("SELECT id, email, name, plan FROM accounts WHERE id = ?").bind(id),
    env.DB.prepare("SELECT provider FROM identities WHERE account = ? ORDER BY created, identity").bind(id),
    env.DB.prepare("SELECT builder_seconds FROM usage WHERE account = ? AND month = ?").bind(id, month),
    env.DB.prepare("SELECT coalesce(sum(bytes), 0) AS bytes FROM packs WHERE account = ?").bind(id),
  ]);
  const row = person.results[0] as { id: string; email: string; name: string; plan: string } | undefined;
  if (!row) return null;
  const providers = [...new Set((identities.results as { provider: string }[]).map((entry) => entry.provider))];
  return {
    id: row.id,
    email: row.email,
    name: row.name,
    identities: providers,
    plan: row.plan,
    limits: limits(env),
    usage: {
      month,
      builder_seconds: Math.round((used.results[0] as { builder_seconds: number } | undefined)?.builder_seconds ?? 0),
      stored_bytes: (stored.results[0] as { bytes: number }).bytes,
    },
  };
}

/** GET /v1/account. */
export async function accountRoute({ env, caller }: Context): Promise<Response> {
  const found = await accountOf(env, caller!.account);
  return found ? json(200, found) : refuse("unauthorized", "This account no longer exists: sign in again.");
}
