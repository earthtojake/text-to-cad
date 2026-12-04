/**
 * Who a sign-in is: an identity (`github:<numeric id>`, `google:<sub>`, `email:<address>`) and the account it signs
 * in to. An identity seen before signs in to its account. A new one whose verified address is an account's joins that
 * account; otherwise it makes a new account -- unless `SIGNUP` is `allowlist` and the address is not in D1's
 * `allowlist`, when the sign-in is refused.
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

export type SignedIn = { account: string } | { refused: string };

/** An address as accounts and identities keep it: trimmed and lowercased. */
export function normalEmail(email: string): string {
  return email.trim().toLowerCase();
}

/** Whether an address may be signed in with an email code or made an account by: one `@`, a dotted domain, no
 * space, at most 254 characters. */
export function plausibleEmail(email: string): boolean {
  return email.length <= 254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

/** Whether a new account may be made for `email`. */
export async function mayJoin(env: Env, email: string): Promise<boolean> {
  if (env.SIGNUP === "open") return true;
  return (await env.DB.prepare("SELECT 1 AS found FROM allowlist WHERE email = ?").bind(normalEmail(email)).first()) !== null;
}

/** Whether an account holds `email`, or a new one may be made for it: whether an email code may be sent to it. */
export async function maySignIn(env: Env, email: string): Promise<boolean> {
  const address = normalEmail(email);
  const known = await env.DB.prepare("SELECT 1 AS found FROM accounts WHERE email = ?").bind(address).first();
  return known !== null || mayJoin(env, address);
}

export const REFUSED = "cad.fun is open to invited addresses for now, and this one is not among them.";

/** The account `identity` signs in to, joined or made where needed (see the module). */
export async function signIn(env: Env, identity: Identity): Promise<SignedIn> {
  const key = `${identity.provider}:${identity.subject}`;
  const email = normalEmail(identity.email);
  const now = stamp();
  const known = await env.DB.prepare("SELECT account FROM identities WHERE identity = ?").bind(key)
    .first<{ account: string }>();
  if (known) {
    await env.DB.prepare("UPDATE identities SET used = ?1, email = ?2 WHERE identity = ?3").bind(now, email, key).run();
    return { account: known.account };
  }
  let account = await env.DB.prepare("SELECT id FROM accounts WHERE email = ?").bind(email).first<string>("id");
  if (!account) {
    if (!(await mayJoin(env, email))) return { refused: REFUSED };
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
  return { account: signed! };
}
