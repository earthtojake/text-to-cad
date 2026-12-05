/** `/v1/account`: who the caller is, how they sign in, and the account's usage against its plan's limits (`GET`); and
 * the account deleted, by the browser signed in to it (`DELETE`). */

import { normalEmail } from "../auth/accounts";
import { helpers } from "../auth/provider";
import { sessionCookie } from "../auth/sessions";
import type { Env } from "../env";
import { json, refuse } from "../http";
import { accountObject, once } from "./builds";
import { HostedStorage, limitsOf } from "../storage";
import type { Context } from "../worker";

/** A variable's number, or `fallback` where it is no positive number. */
function limit(value: string | undefined, fallback: number): number {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? number : fallback;
}

/** The free plan's limits (the only plan), from the Worker's variables: the stored and build bytes as storage holds
 * an account to them. */
export function limits(env: Env) {
  const kept = limitsOf(env);
  return {
    builder_seconds: limit(env.FREE_BUILDER_SECONDS, 18000),
    warm_builders: 1,
    idle_seconds: limit(env.IDLE_SECONDS, 90),
    build_seconds: limit(env.BUILD_SECONDS, 300),
    stored_bytes: kept.storedBytes,
    build_bytes: kept.commitBytes,
  };
}

/** This month's machine time: the account's object's count, which runs on while the machine is awake (D1's row has
 * it only once the object adds it, at a run's end and at sleep); D1's row alone where the object does not answer. */
async function machineTime(env: Env, id: string): Promise<{ month: string; seconds: number }> {
  try {
    const { month, used } = await once(() => accountObject(env, id).usage(id));
    return { month, seconds: used };
  } catch {
    const month = new Date().toISOString().slice(0, 7);
    const row = await env.DB.prepare("SELECT builder_seconds FROM usage WHERE account = ? AND month = ?").bind(id, month)
      .first<{ builder_seconds: number }>();
    return { month, seconds: row?.builder_seconds ?? 0 };
  }
}

/** The account `id` as the API answers it; null where there is none. Its stored bytes are those its quota counts. */
export async function accountOf(env: Env, id: string) {
  const [[person, identities], stored, used] = await Promise.all([
    env.DB.batch([
      env.DB.prepare("SELECT id, email, name, plan FROM accounts WHERE id = ?").bind(id),
      env.DB.prepare("SELECT provider FROM identities WHERE account = ? ORDER BY created, identity").bind(id),
    ]),
    new HostedStorage(env, env.ORIGIN).storedBytes(id),
    machineTime(env, id),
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
      month: used.month,
      builder_seconds: Math.round(used.seconds),
      stored_bytes: stored,
    },
  };
}

/** GET /v1/account. */
export async function accountRoute({ env, caller }: Context): Promise<Response> {
  const found = await accountOf(env, caller!.account);
  return found ? json(200, found) : refuse("unauthorized", "This account no longer exists: sign in again.");
}

/** Deletes `account`: its grants first, so no computer or app acts for it again, then its row, whose foreign keys
 * take every file, revision, pack, share, token, session and identity of it at once. Its objects in R2 are the daily
 * sweep's, which deletes those of an account D1 no longer holds. */
export async function deleteAccount(env: Env, account: string): Promise<void> {
  const api = await helpers(env);
  for (let cursor: string | undefined; ;) {
    const page = await api.listUserGrants(account, { limit: 1000, ...(cursor ? { cursor } : {}) });
    for (const grant of page.items) await api.revokeGrant(grant.id, account);
    if (!page.cursor) break;
    cursor = page.cursor;
  }
  await env.DB.prepare("DELETE FROM accounts WHERE id = ?").bind(account).run();
}

/** Whether `confirm` is the account's email, as deleting it asks (in any case); null where there is no account. */
export async function confirmsDeletion(env: Env, account: string, confirm: unknown): Promise<boolean | null> {
  const found = await env.DB.prepare("SELECT email FROM accounts WHERE id = ?").bind(account).first<{ email: string }>();
  if (!found) return null;
  return typeof confirm === "string" && normalEmail(confirm) === found.email;
}

/** DELETE /v1/account `{"confirm": "<the account's email>"}`: 204, and the browser's session ended. */
export async function deleteAccountRoute({ request, env, caller }: Context): Promise<Response> {
  const account = caller!.account;
  const body = await request.json<{ confirm?: unknown }>().catch(() => null);
  const confirmed = await confirmsDeletion(env, account, body?.confirm);
  if (confirmed === null) return refuse("unauthorized", "This account no longer exists: sign in again.");
  if (!confirmed) {
    return refuse("bad_request", "Send {\"confirm\": \"<this account's email>\"}: deleting the account deletes every "
      + "file, share and token of it, and cannot be undone.");
  }
  await deleteAccount(env, account);
  return new Response(null, { status: 204, headers: { "Set-Cookie": sessionCookie(null) } });
}
