/**
 * Signing in with a code mailed to an address: `POST /signin/email {email}` mails a 6-digit code from
 * login@cad.fun (the `MAIL` binding), good for 10 minutes and 5 tries, and sets the cookie `cad_email` (a random
 * secret, for those 10 minutes, sent only under /signin/email); `POST /signin/email/verify {email, code}` signs in as
 * `email:<address>`. Both are taken only from the service's own page (`Origin`), and a code only in the browser that
 * asked for it: the one holding the cookie. An address gets 5 mails an hour and a client 20 (`clientAddress`), and an
 * address 25 tries an hour, its 5 codes' 5 each.
 *
 * D1 keeps an address's one code (`email_codes`): the SHA-256 of the code with its address, of the cookie's secret, and
 * the tries taken. A try is taken before the code is compared, in one statement that takes it only while one is left,
 * and a right code is used in one statement that only one request can win: requests at once cannot share a try, nor
 * make two sessions of one code. The hourly counts are one statement each, too (`counters`).
 */

import type { Env } from "../env";
import { clientAddress } from "../http";
import { nextPath } from "../pages/page";
import { codePage, signinPage } from "../pages/signin";
import type { Context } from "../worker";
import { normalEmail, plausibleEmail } from "./accounts";
import { cookie, sameOrigin } from "./sessions";
import { same, secret, sha256, stamp } from "./secrets";
import { fields, finish, SIGNED_IN, signinAllowed } from "./signin";

export const CODE_SECONDS = 600;
export const CODE_TRIES = 5;
/** Mails an hour: to one address, and from one client. */
export const MAILS_AN_ADDRESS = 5;
export const MAILS_A_CLIENT = 20;
/** Tries an hour of an address's codes, from any clients: every try of every code it can be mailed in the hour. */
export const TRIES_AN_ADDRESS = MAILS_AN_ADDRESS * CODE_TRIES;
const SENDER = "login@cad.fun";

/** The cookie that binds a code to the browser that asked for it, and the one that forgets it. */
const CODE_COOKIE = "cad_email";
const CODE_PATH = "/signin/email";
const END_CODE = `${CODE_COOKIE}=; Path=${CODE_PATH}; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;

/** A code: 6 digits, each of the million alike. */
function newCode(): string {
  const range = 1_000_000;
  const limit = Math.floor(0x1_0000_0000 / range) * range;
  for (;;) {
    const [value] = crypto.getRandomValues(new Uint32Array(1));
    if (value < limit) return String(value % range).padStart(6, "0");
  }
}

/** Counts one more against `key`'s hourly allowance of `most`, in one statement: whether it was within it. A count
 * whose hour has passed starts again. */
async function counted(env: Env, key: string, most: number): Promise<boolean> {
  const now = Date.now();
  const count = await env.DB.prepare("INSERT INTO counters (key, count, until) VALUES (?1, 1, ?3) ON CONFLICT (key) DO "
    + "UPDATE SET count = CASE WHEN until <= ?2 THEN 1 ELSE count + 1 END, "
    + "until = CASE WHEN until <= ?2 THEN ?3 ELSE until END RETURNING count")
    .bind(key, stamp(now), stamp(now + 3600_000)).first<number>("count");
  return count !== null && count <= most;
}

function signinChoices(env: Env, next: string, email: string, refusal: string, status: number,
  headers: HeadersInit = {}): Response {
  return signinPage({ next, github: !!env.GITHUB_CLIENT_ID, google: !!env.GOOGLE_CLIENT_ID, email, refusal, status,
    headers });
}

/** The line that refuses a form posted from anywhere but the service's own page. */
const NOT_OURS = "That form was not sent from this site's sign-in page: start again here.";

/** POST /signin/email: a code mailed to the address, and the page that takes it. */
export async function emailSend({ request, env }: Context): Promise<Response> {
  const given = await fields(request);
  const next = nextPath(given.next, SIGNED_IN);
  if (!sameOrigin(request)) return signinChoices(env, next, "", NOT_OURS, 403);
  const email = normalEmail(given.email ?? "");
  if (!plausibleEmail(email)) return signinChoices(env, next, given.email ?? "", "That is no email address.", 400);
  if (!(await signinAllowed(request, env))) {
    return signinChoices(env, next, email, "Too many sign-ins from here: wait a minute.", 429);
  }
  const key = await sha256(email);
  // The client first: one past its own allowance spends none of the address's.
  if (!(await counted(env, `mail:client:${await sha256(clientAddress(request))}`, MAILS_A_CLIENT))
      || !(await counted(env, `mail:address:${key}`, MAILS_AN_ADDRESS))) {
    return signinChoices(env, next, email, "Too many codes were mailed: try again within the hour.", 429);
  }
  const code = newCode();
  const hash = await sha256(`${email}:${code}`);
  const browser = secret();
  await env.DB.prepare("INSERT INTO email_codes (key, hash, browser, tries, expires) VALUES (?1, ?2, ?3, 0, ?4) "
    + "ON CONFLICT (key) DO UPDATE SET hash = excluded.hash, browser = excluded.browser, tries = 0, "
    + "expires = excluded.expires")
    .bind(key, hash, await sha256(browser), stamp(Date.now() + CODE_SECONDS * 1000)).run();
  try {
    await env.MAIL.send({ from: { name: "cad.fun", email: SENDER }, to: email, subject: `${code} is your cad.fun code`,
      text: `Your code to sign in to cad.fun as ${email} is ${code}.\n\nIt works for 10 minutes. If you did not ask `
        + "to sign in, ignore this mail: nothing happens without the code.\n" });
  } catch {
    await env.DB.prepare("DELETE FROM email_codes WHERE key = ?1 AND hash = ?2").bind(key, hash).run();
    return signinChoices(env, next, email, "The code could not be mailed: try again in a moment.", 502);
  }
  const bound = `${CODE_COOKIE}=${browser}; Path=${CODE_PATH}; HttpOnly; Secure; SameSite=Lax; Max-Age=${CODE_SECONDS}`;
  return codePage(email, next, undefined, undefined, { "Set-Cookie": bound });
}

/** POST /signin/email/verify: the code traded for a session. A try is taken first; then the code must be this
 * browser's, and the one mailed. */
export async function emailVerify({ request, env }: Context): Promise<Response> {
  const given = await fields(request);
  const next = nextPath(given.next, SIGNED_IN);
  const email = normalEmail(given.email ?? "");
  if (!sameOrigin(request)) return signinChoices(env, next, "", NOT_OURS, 403);
  const code = (given.code ?? "").replace(/\s+/g, "");
  if (!(await signinAllowed(request, env))) return codePage(email, next, "Too many sign-ins from here: wait a minute.", 429);
  const ended = (why: string) => signinChoices(env, next, email, why, 400, { "Set-Cookie": END_CODE });
  if (!plausibleEmail(email)) return ended("That code has expired: ask for a new one.");
  const key = await sha256(email);
  if (!(await counted(env, `try:address:${key}`, TRIES_AN_ADDRESS))) {
    return signinChoices(env, next, email, "Too many tries for this address: try again within the hour.", 429);
  }
  const now = stamp();
  const kept = await env.DB.prepare("UPDATE email_codes SET tries = tries + 1 "
    + "WHERE key = ?1 AND tries < ?2 AND expires > ?3 RETURNING hash, browser, tries")
    .bind(key, CODE_TRIES, now).first<{ hash: string; browser: string; tries: number }>();
  if (!kept) {
    const dead = await env.DB.prepare("SELECT tries FROM email_codes WHERE key = ?1 AND expires > ?2").bind(key, now)
      .first<number>("tries");
    return ended(dead === null ? "That code has expired: ask for a new one."
      : "Too many wrong codes: ask for a new one.");
  }
  const held = cookie(request, CODE_COOKIE);
  if (!held || !same(await sha256(held), kept.browser)) {
    return ended("Enter the code in the browser you asked for it in, or ask for a new one here.");
  }
  if (!/^\d{6}$/.test(code) || !same(await sha256(`${email}:${code}`), kept.hash)) {
    if (kept.tries >= CODE_TRIES) return ended("Too many wrong codes: ask for a new one.");
    return codePage(email, next, "That code is not the one mailed.", 400);
  }
  const used = await env.DB.prepare("DELETE FROM email_codes WHERE key = ?1 AND hash = ?2 RETURNING key")
    .bind(key, kept.hash).first();
  if (!used) return ended("That code has expired: ask for a new one.");
  return finish(env, { provider: "email", subject: email, email, name: "" }, next, { "Set-Cookie": END_CODE });
}
