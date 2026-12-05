/**
 * Signing in with a code mailed to an address: `POST /signin/email {email}` mails an 8-digit code from login@cad.fun
 * (the `MAIL` binding), good for 10 minutes and 5 tries, and sets the cookie `cad_email` (`<code id>.<secret>`, for
 * those 10 minutes, sent only under /signin/email); `POST /signin/email/verify {code}` signs in as `email:<address>`.
 * Both are taken only from the service's own page (`Origin`).
 *
 * A code belongs to the browser that asked for it. Verifying reads which code from the cookie alone (a form's address
 * is not read), and a new code ends only the same browser's code before it: a stranger's request for an address ends
 * nothing of its owner's, and several browsers may each hold a live code for one address.
 *
 * D1 keeps each code (`email_codes`): its id, its address, the HMAC-SHA256 of `<id>:<code>` under a key derived from
 * `EXPORT_KEY` (never the code), the SHA-256 of the cookie's secret, its tries and how many it may take. Every try
 * counts, the right one too, taken in one statement before the code is compared and only while one is left; a right
 * code is used in one statement that only one request can win, so requests at once cannot share a try, nor make two
 * sessions of one code.
 *
 * Counts, each one statement (`counters`): mails, 5 an hour to an address from one client, 20 an hour from a client,
 * 20 a day to an address; wrong codes, 10 an hour for an address from one client (then that pair waits out the hour)
 * and 100 a day for an address (past which each new code for it takes one try).
 */

import type { Env } from "../env";
import { clientAddress } from "../http";
import { hex } from "../ids";
import { nextPath } from "../pages/page";
import { codePage, deadCodePage, signinPage } from "../pages/signin";
import type { Context } from "../worker";
import { normalEmail, plausibleEmail } from "./accounts";
import { codeMail } from "./mail";
import { cookie, sameOrigin } from "./sessions";
import { newId, same, secret, sha256, stamp } from "./secrets";
import { fields, finish, SIGNED_IN, signinAllowed } from "./signin";

export const CODE_SECONDS = 600;
export const CODE_TRIES = 5;
export const CODE_DIGITS = 8;
const HOUR = 3600;
const DAY = 24 * HOUR;
/** Mails: an hour to an address from one client, an hour from one client, a day to an address. */
export const MAILS_AN_ADDRESS_A_CLIENT = 5;
export const MAILS_A_CLIENT = 20;
export const MAILS_AN_ADDRESS_A_DAY = 20;
/** Wrong codes: an hour for an address from one client, before that pair waits; a day for an address, past which a
 * new code takes one try. */
export const WRONG_AN_ADDRESS_A_CLIENT = 10;
export const WRONG_AN_ADDRESS_A_DAY = 100;
const SENDER = "login@cad.fun";

/** The cookie that binds a code to the browser that asked for it, and the one that forgets it. */
const CODE_COOKIE = "cad_email";
const CODE_PATH = "/signin/email";
const END_CODE = `${CODE_COOKIE}=; Path=${CODE_PATH}; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;

const UTF8 = new TextEncoder();

/** A code: 8 digits, each of the hundred million alike. */
function newCode(): string {
  const range = 10 ** CODE_DIGITS;
  const limit = Math.floor(0x1_0000_0000 / range) * range;
  for (;;) {
    const [value] = crypto.getRandomValues(new Uint32Array(1));
    if (value < limit) return String(value % range).padStart(CODE_DIGITS, "0");
  }
}

/** The key codes are kept under: HKDF-SHA256 of `EXPORT_KEY`, for this use alone; null where it is not set. */
async function codeKey(env: Env): Promise<CryptoKey | null> {
  if (!env.EXPORT_KEY) return null;
  const material = await crypto.subtle.importKey("raw", UTF8.encode(env.EXPORT_KEY), "HKDF", false, ["deriveKey"]);
  return crypto.subtle.deriveKey(
    { name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: UTF8.encode("email code") }, material,
    { name: "HMAC", hash: "SHA-256", length: 256 }, false, ["sign"]);
}

/** What is kept of code `code` of id `id`. */
async function codeHash(key: CryptoKey, id: string, code: string): Promise<string> {
  return hex(new Uint8Array(await crypto.subtle.sign("HMAC", key, UTF8.encode(`${id}:${code}`))));
}

/** Counts one more against `key`'s allowance of `most` a window of `seconds`, in one statement: whether it was within
 * it. A count whose window has passed starts again. */
async function counted(env: Env, key: string, most: number, seconds: number): Promise<boolean> {
  return (await count(env, key, seconds)) <= most;
}

function counting(env: Env, key: string, seconds: number): D1PreparedStatement {
  const now = Date.now();
  return env.DB.prepare("INSERT INTO counters (key, count, until) VALUES (?1, 1, ?3) ON CONFLICT (key) DO "
    + "UPDATE SET count = CASE WHEN until <= ?2 THEN 1 ELSE count + 1 END, "
    + "until = CASE WHEN until <= ?2 THEN ?3 ELSE until END RETURNING count")
    .bind(key, stamp(now), stamp(now + seconds * 1000));
}

async function count(env: Env, key: string, seconds: number): Promise<number> {
  return (await counting(env, key, seconds).first<number>("count")) ?? Number.MAX_SAFE_INTEGER;
}

/** `key`'s count within its window, counting nothing. */
async function peek(env: Env, key: string): Promise<number> {
  return (await env.DB.prepare("SELECT count FROM counters WHERE key = ?1 AND until > ?2").bind(key, stamp())
    .first<number>("count")) ?? 0;
}

/** The counters' keys: digests, never an address. */
const keys = {
  mailPair: async (email: string, client: string) => `mail:pair:${await sha256(`${email}\n${client}`)}`,
  mailClient: async (client: string) => `mail:client:${await sha256(client)}`,
  mailDay: async (email: string) => `mail:day:${await sha256(email)}`,
  wrongPair: async (email: string, client: string) => `wrong:pair:${await sha256(`${email}\n${client}`)}`,
  wrongDay: async (email: string) => `wrong:day:${await sha256(email)}`,
};

/** The cookie's code id and secret, or null for none. */
function heldCode(request: Request): { id: string; secret: string } | null {
  const [id, held, ...rest] = (cookie(request, CODE_COOKIE) ?? "").split(".");
  return id && held && !rest.length && /^[A-Za-z0-9_-]{22}$/.test(id) && /^[A-Za-z0-9_-]{43}$/.test(held)
    ? { id, secret: held } : null;
}

function signinChoices(env: Env, next: string, email: string, refusal: string, status: number,
  headers: HeadersInit = {}): Response {
  return signinPage({ next, github: !!env.GITHUB_CLIENT_ID, google: !!env.GOOGLE_CLIENT_ID, email, refusal, status,
    headers });
}

/** The line that refuses a form posted from anywhere but the service's own page. */
const NOT_OURS = "That form was not sent from this site's sign-in page: start again here.";

/** Why a code no longer works: its tries are out, or its 10 minutes, or it signed in once already. */
const TRIED = "Too many wrong codes.";
const EXPIRED = "It expired: a code works for 10 minutes.";
const USED = "It was already used.";

/** The line of a client locked out of an address's codes, naming the other ways in where there are any. */
function lockedOut(env: Env): string {
  const others = [env.GITHUB_CLIENT_ID ? "GitHub" : "", env.GOOGLE_CLIENT_ID ? "Google" : ""].filter(Boolean);
  return "Too many wrong codes for this address from here: wait up to an hour"
    + (others.length ? `, or sign in with ${others.join(" or ")}, which still works.` : ".");
}

/** POST /signin/email: a code mailed to the address, and the page that takes it. */
export async function emailSend({ request, env }: Context): Promise<Response> {
  const given = await fields(request);
  const next = nextPath(given.next, SIGNED_IN);
  if (!sameOrigin(request)) return signinChoices(env, next, "", NOT_OURS, 403);
  const email = normalEmail(given.email ?? "");
  if (!plausibleEmail(email)) return signinChoices(env, next, given.email ?? "", "That is no email address.", 400);
  const key = await codeKey(env);
  if (!key) return signinChoices(env, next, email, "Signing in by email is not set up here.", 503);
  if (!(await signinAllowed(request, env))) {
    return signinChoices(env, next, email, "Too many sign-ins from here: wait a minute.", 429);
  }
  const client = clientAddress(request);
  if (await peek(env, await keys.wrongPair(email, client)) >= WRONG_AN_ADDRESS_A_CLIENT) {
    return signinChoices(env, next, email, lockedOut(env), 429);
  }
  // The client first, then the pair, then the address: one past its own allowance spends none of the next.
  if (!(await counted(env, await keys.mailClient(client), MAILS_A_CLIENT, HOUR))
      || !(await counted(env, await keys.mailPair(email, client), MAILS_AN_ADDRESS_A_CLIENT, HOUR))
      || !(await counted(env, await keys.mailDay(email), MAILS_AN_ADDRESS_A_DAY, DAY))) {
    return signinChoices(env, next, email, "Too many codes were mailed: try again later.", 429);
  }
  // This browser's code before, if any, ends; no one else's does.
  const before = heldCode(request);
  if (before) {
    await env.DB.prepare("DELETE FROM email_codes WHERE id = ?1 AND browser = ?2")
      .bind(before.id, await sha256(before.secret)).run();
  }
  const most = await peek(env, await keys.wrongDay(email)) >= WRONG_AN_ADDRESS_A_DAY ? 1 : CODE_TRIES;
  const id = newId();
  const code = newCode();
  const browser = secret();
  await env.DB.prepare("INSERT INTO email_codes (id, email, hash, browser, tries, most, expires) "
    + "VALUES (?1, ?2, ?3, ?4, 0, ?5, ?6)")
    .bind(id, email, await codeHash(key, id, code), await sha256(browser), most,
      stamp(Date.now() + CODE_SECONDS * 1000)).run();
  try {
    await env.MAIL.send({ from: { name: "cad.fun", email: SENDER }, to: email, ...codeMail(code, email) });
  } catch {
    await env.DB.prepare("DELETE FROM email_codes WHERE id = ?1").bind(id).run();
    return signinChoices(env, next, email, "The code could not be mailed: try again in a moment.", 502,
      { "Set-Cookie": END_CODE });
  }
  const bound = `${CODE_COOKIE}=${id}.${browser}; Path=${CODE_PATH}; HttpOnly; Secure; SameSite=Lax; `
    + `Max-Age=${CODE_SECONDS}`;
  return codePage(email, next, undefined, undefined, { "Set-Cookie": bound });
}

/** POST /signin/email/verify: the code this browser holds traded for a session. A try is taken first, the right one
 * too; then the code must be the one mailed. */
export async function emailVerify({ request, env }: Context): Promise<Response> {
  const given = await fields(request);
  const next = nextPath(given.next, SIGNED_IN);
  if (!sameOrigin(request)) return signinChoices(env, next, "", NOT_OURS, 403);
  const typed = (given.code ?? "").replace(/\s+/g, "");
  const ended = (why: string, email = "", status = 400) =>
    signinChoices(env, next, email, why, status, { "Set-Cookie": END_CODE });
  const held = heldCode(request);
  if (!held) return ended("Enter the code in the browser you asked for it in, or ask for a new one here.");
  const key = await codeKey(env);
  if (!key) return ended("Signing in by email is not set up here.", "", 503);
  const browser = await sha256(held.secret);
  const row = await env.DB.prepare("SELECT email FROM email_codes WHERE id = ?1 AND browser = ?2")
    .bind(held.id, browser).first<{ email: string }>();
  if (!row) return ended("That code has expired: ask for a new one.");
  const email = row.email;
  if (!(await signinAllowed(request, env))) return codePage(email, next, "Too many sign-ins from here: wait a minute.", 429);
  const client = clientAddress(request);
  const wrongPair = await keys.wrongPair(email, client);
  if (await peek(env, wrongPair) >= WRONG_AN_ADDRESS_A_CLIENT) {
    return signinChoices(env, next, email, lockedOut(env), 429);
  }
  const wrongDay = await keys.wrongDay(email);
  // The try, in one statement: only while one is left and the code is live. Past the address's wrong codes of a day,
  // it is the code's last.
  const now = stamp();
  const taken = await env.DB.prepare("UPDATE email_codes SET tries = CASE WHEN ?4 >= ?5 THEN most ELSE tries + 1 END "
    + "WHERE id = ?1 AND browser = ?2 AND tries < most AND expires > ?3 RETURNING hash, tries, most")
    .bind(held.id, browser, now, await peek(env, wrongDay), WRONG_AN_ADDRESS_A_DAY)
    .first<{ hash: string; tries: number; most: number }>();
  // A code that is dead says so on a page of its own, whose one button mails a new one.
  const dead = (why: string) => deadCodePage(email, next, why, 400, { "Set-Cookie": END_CODE });
  if (!taken) {
    const live = await env.DB.prepare("SELECT 1 AS live FROM email_codes WHERE id = ?1 AND expires > ?2")
      .bind(held.id, now).first();
    return dead(live ? TRIED : EXPIRED);
  }
  const right = new RegExp(`^\\d{${CODE_DIGITS}}$`).test(typed)
    && same(await codeHash(key, held.id, typed), taken.hash);
  if (!right) {
    const [pair] = await env.DB.batch<{ count: number }>([counting(env, wrongPair, HOUR),
      counting(env, wrongDay, DAY)]);
    if ((pair.results[0]?.count ?? 0) >= WRONG_AN_ADDRESS_A_CLIENT) return ended(lockedOut(env), email, 429);
    const left = taken.most - taken.tries;
    if (left <= 0) return dead(TRIED);
    return codePage(email, next, `Wrong code. ${left} ${left === 1 ? "try" : "tries"} left.`, 400);
  }
  const used = await env.DB.prepare("DELETE FROM email_codes WHERE id = ?1 AND hash = ?2 RETURNING id")
    .bind(held.id, taken.hash).first();
  if (!used) return dead(USED);
  return finish(env, { provider: "email", subject: email, email, name: "" }, next, { "Set-Cookie": END_CODE });
}
