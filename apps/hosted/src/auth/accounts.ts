/**
 * Who a sign-in is: an identity (`github:<numeric id>`, `google:<sub>`, `email:<address>`) and the account it signs
 * in to. An identity seen before signs in to its account. A new one whose verified address is an account's joins that
 * account; otherwise it makes a new account: anyone may make one.
 */

import type { Env } from "../env";
import { newId, stamp } from "./secrets";

export type Provider = "github" | "google" | "email";

/** What a provider vouches for: the identity, its verified address, and a name to show. */
export interface Identity {
  provider: Provider;
  subject: string;
  email: string;
  name: string;
}

/** An address as accounts and identities keep it: trimmed and lowercased. */
export function normalEmail(email: string): string {
  return email.trim().toLowerCase();
}

/** Whether an address may be signed in with an email code or made an account by: one `@`, a dotted domain, no
 * space, at most 254 characters. */
export function plausibleEmail(email: string): boolean {
  return email.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

/** The account `identity` signs in to, joined or made where needed (see the module). */
export async function signIn(env: Env, identity: Identity): Promise<string> {
  const key = `${identity.provider}:${identity.subject}`;
  const email = normalEmail(identity.email);
  const now = stamp();
  const known = await env.DB.prepare("SELECT account FROM identities WHERE identity = ?").bind(key)
    .first<{ account: string }>();
  if (known) {
    await env.DB.prepare("UPDATE identities SET used = ?1, email = ?2 WHERE identity = ?3").bind(now, email, key).run();
    return known.account;
  }
  let account = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first<string>("id");
  if (!account) {
    // Two first sign-ins of one address at once make one account: the second's insert does nothing.
    await env.DB.prepare("INSERT INTO accounts (id, email, name, created) VALUES (?1, ?2, ?3, ?4) ON CONFLICT (email) DO NOTHING")
      .bind(newId(), email, identity.name, now).run();
    account = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first<string>("id");
    if (!account) throw new Error("the account just made is not found");
  }
  await env.DB.batch([
    env.DB.prepare("INSERT INTO identities (identity, provider, account, email, created, used) VALUES (?1, ?2, ?3, ?4, ?5, ?5) "
      + "ON CONFLICT (identity) DO NOTHING").bind(key, identity.provider, account, email, now),
    env.DB.prepare("UPDATE accounts SET name = ?1 WHERE id = ?2 AND name = ''").bind(identity.name, account),
  ]);
  const signed = await env.DB.prepare("SELECT account FROM identities WHERE identity = ?").bind(key).first<string>("account");
  return signed!;
}

/** Who an account is, as the pages that grant access in its name say it: its address and its name ('' for none);
 * null for no account. */
export async function personOf(env: Env, account: string): Promise<{ email: string; name: string } | null> {
  return env.DB.prepare("SELECT email, name FROM accounts WHERE id = ?1").bind(account)
    .first<{ email: string; name: string }>();
}

/** The address an account is known by, which the pages that grant access in its name show; null for none. */
export async function emailOf(env: Env, account: string): Promise<string | null> {
  return env.DB.prepare("SELECT email FROM accounts WHERE id = ?1").bind(account).first<string>("email");
}
