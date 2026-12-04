/**
 * Signing in with a code mailed to an address: `POST /signin/email {email}` mails a 6-digit code from
 * login@cad.fun (the `MAIL` binding), good for 10 minutes and 5 tries; `POST /signin/email/verify {email, code}`
 * signs in as `email:<address>`. An address gets 5 mails an hour and a client's address 20; a code is mailed only to
 * an address that holds an account or may make one (`SIGNUP`), so a refusal is said before anything is sent.
 *
 * KV keeps a code's SHA-256 (with its address) under the address's, never the code.
 */

import type { Env } from "../env";
import { nextPath } from "../pages/page";
import { codePage, signinPage } from "../pages/signin";
import type { Context } from "../worker";
import { maySignIn, normalEmail, plausibleEmail, REFUSED } from "./accounts";
import { sha256 } from "./secrets";
import { clientAddress, fields, finish, signinAllowed } from "./signin";

export const CODE_SECONDS = 600;
export const CODE_TRIES = 5;
/** Mails an hour: to one address, and from one client's address. */
export const MAILS_AN_ADDRESS = 5;
export const MAILS_A_CLIENT = 20;
const SENDER = "login@cad.fun";

interface Kept {
  hash: string;
  tries: number;
  /** When the code expires, in milliseconds. */
  expires: number;
}

/** Keeps `kept` until its code expires (a minute at least, KV's shortest). */
async function keep(env: Env, key: string, kept: Kept): Promise<void> {
  await env.OAUTH_KV.put(key, JSON.stringify(kept),
    { expiration: Math.max(Math.ceil(kept.expires / 1000), Math.ceil(Date.now() / 1000) + 60) });
}

/** A code: 6 digits, each of the million alike. */
function newCode(): string {
  const range = 1_000_000;
  const limit = Math.floor(0x1_0000_0000 / range) * range;
  for (;;) {
    const [value] = crypto.getRandomValues(new Uint32Array(1));
    if (value < limit) return String(value % range).padStart(6, "0");
  }
}

/** Counts one more against `key`'s hourly allowance of `most`: whether it was within it. */
async function counted(env: Env, key: string, most: number): Promise<boolean> {
  const now = Date.now();
  const kept = await env.OAUTH_KV.get<{ count: number; until: number }>(key, "json");
  const window = kept && kept.until > now ? kept : { count: 0, until: now + 3600_000 };
  if (window.count >= most) return false;
  await env.OAUTH_KV.put(key, JSON.stringify({ count: window.count + 1, until: window.until }),
    { expiration: Math.max(Math.ceil(window.until / 1000), Math.ceil(now / 1000) + 60) });
  return true;
}

function signinChoices(env: Env, next: string, email: string, refusal: string, status: number): Response {
  return signinPage({ next, github: !!env.GITHUB_CLIENT_ID, google: !!env.GOOGLE_CLIENT_ID, email, refusal, status });
}

/** POST /signin/email: a code mailed to the address, and the page that takes it. */
export async function emailSend({ request, env }: Context): Promise<Response> {
  const given = await fields(request);
  const next = nextPath(given.next);
  const email = normalEmail(given.email ?? "");
  if (!plausibleEmail(email)) return signinChoices(env, next, given.email ?? "", "That is no email address.", 400);
  if (!(await signinAllowed(request, env))) {
    return signinChoices(env, next, email, "Too many sign-ins from here: wait a minute.", 429);
  }
  if (!(await maySignIn(env, email))) return signinChoices(env, next, email, REFUSED, 403);
  const keyOf = await sha256(email);
  if (!(await counted(env, `mails:address:${keyOf}`, MAILS_AN_ADDRESS))
      || !(await counted(env, `mails:client:${await sha256(clientAddress(request))}`, MAILS_A_CLIENT))) {
    return signinChoices(env, next, email, "Too many codes were mailed: try again within the hour.", 429);
  }
  const code = newCode();
  await keep(env, `email-code:${keyOf}`,
    { hash: await sha256(`${email}:${code}`), tries: 0, expires: Date.now() + CODE_SECONDS * 1000 });
  try {
    await env.MAIL.send({ from: { name: "cad.fun", email: SENDER }, to: email, subject: `${code} is your cad.fun code`,
      text: `Your code to sign in to cad.fun as ${email} is ${code}.\n\nIt works for 10 minutes. If you did not ask `
        + "to sign in, ignore this mail: nothing happens without the code.\n" });
  } catch {
    await env.OAUTH_KV.delete(`email-code:${keyOf}`);
    return signinChoices(env, next, email, "The code could not be mailed: try again in a moment.", 502);
  }
  return codePage(email, next);
}

/** POST /signin/email/verify: the code traded for a session. */
export async function emailVerify({ request, env }: Context): Promise<Response> {
  const given = await fields(request);
  const next = nextPath(given.next);
  const email = normalEmail(given.email ?? "");
  const code = (given.code ?? "").replace(/\s+/g, "");
  if (!(await signinAllowed(request, env))) return codePage(email, next, "Too many sign-ins from here: wait a minute.", 429);
  const key = `email-code:${await sha256(email)}`;
  const kept = plausibleEmail(email) ? await env.OAUTH_KV.get<Kept>(key, "json") : null;
  if (!kept || kept.expires <= Date.now()) return signinChoices(env, next, email, "That code has expired: ask for a new one.", 400);
  if (!/^\d{6}$/.test(code) || (await sha256(`${email}:${code}`)) !== kept.hash) {
    if (kept.tries + 1 >= CODE_TRIES) {
      await env.OAUTH_KV.delete(key);
      return signinChoices(env, next, email, "Too many wrong codes: ask for a new one.", 400);
    }
    await keep(env, key, { ...kept, tries: kept.tries + 1 });
    return codePage(email, next, "That code is not the one mailed.", 400);
  }
  await env.OAUTH_KV.delete(key);
  return finish(env, { provider: "email", subject: email, email, name: "" }, next);
}
