/** What the sign-in tests drive the Worker with: a browser that keeps its cookies and comes from an address of its
 * own, a computer's plain requests, and the mail the local send_email binding sent. */

import { createExecutionContext, waitOnExecutionContext } from "cloudflare:test";
import { env } from "cloudflare:workers";
import { expect } from "vitest";

import type { Env } from "../src/env";
import worker from "../src/worker";

export const ORIGIN = "https://cad.fun";

/** One request of the Worker, as `fetch` would make it, under `bindings` (the tests' own by default). */
export async function call(path: string, init: RequestInit = {}, bindings: Env = env): Promise<Response> {
  const url = path.startsWith("http") ? path : `${ORIGIN}${path}`;
  const ctx = createExecutionContext();
  const answer = await worker.fetch(new Request(url, init), bindings, ctx);
  await waitOnExecutionContext(ctx);
  return answer;
}

/** A form's body: its fields, a name given more than once where they are pairs. */
export function form(fields: Record<string, string> | [string, string][]): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams(fields).toString() };
}

/** A client's address no other test comes from: the sign-in limits count by it, an IPv6 address by its /64. */
export function someAddress(): string {
  return `2001:db8:${crypto.randomUUID().slice(0, 4)}:${crypto.randomUUID().slice(0, 4)}::1`;
}

let addresses = 0;

/** An address no other test uses. */
export function address(name = "ada"): string {
  addresses += 1;
  return `${name}-${addresses}-${crypto.randomUUID().slice(0, 8)}@example.com`;
}

/** The text of the newest mail sent to `email` (or, for `part` "html", its HTML), or null for none within 5
 * seconds. */
export async function mail(email: string, part: "text" | "html" = "text"): Promise<string | null> {
  const answer = await env.TEST_MAILBOX.fetch(`http://mailbox/?to=${encodeURIComponent(email)}&part=${part}`);
  return answer.ok ? answer.text() : null;
}

/** The code of the newest mail sent to `email`. */
export async function mailedCode(email: string): Promise<string> {
  const text = await mail(email);
  const code = text?.match(/ is (\d{8})\./)?.[1];
  expect(code, `a code mailed to ${email}`).toBeTruthy();
  return code!;
}

/** The `Origin` a browser sends with a form posted from `page` to `target` (the Fetch standard's "append a request
 * `Origin` header", for a navigation): the page's origin, or `null` where the page's `Referrer-Policy` withholds it. */
export function formOrigin(page: { url: URL; policy: string }, target: URL): string {
  const policy = page.policy.split(",").map((each) => each.trim().toLowerCase()).filter(Boolean).at(-1) ?? "";
  const downgrade = page.url.protocol === "https:" && target.protocol !== "https:";
  if (policy === "no-referrer") return "null";
  if (policy === "same-origin" && page.url.origin !== target.origin) return "null";
  if (["", "no-referrer-when-downgrade", "strict-origin", "strict-origin-when-cross-origin"].includes(policy) && downgrade) {
    return "null";
  }
  return page.url.origin;
}

/** A browser: its cookies, kept from each answer and sent with each request, from an address of its own. A request
 * it makes with `fetch` is a script's, from the service's own page (its `Origin`); a form it posts with `post` comes
 * from the page it shows, the last HTML page it was answered, and carries the `Origin` that page's `Referrer-Policy`
 * lets it send. */
export class Browser {
  readonly cookies = new Map<string, string>();
  readonly address = someAddress();
  /** The page it shows: where a form it posts comes from. */
  page: { url: URL; policy: string } | null = null;
  constructor(readonly bindings: Env = env) {}

  async fetch(path: string, init: RequestInit & { origin?: string | null } = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    if (this.cookies.size) headers.set("Cookie", [...this.cookies].map(([name, value]) => `${name}=${value}`).join("; "));
    headers.set("CF-Connecting-IP", this.address);
    const method = (init.method ?? "GET").toUpperCase();
    const origin = init.origin === undefined ? (method === "GET" || method === "HEAD" ? null : ORIGIN) : init.origin;
    if (origin) headers.set("Origin", origin);
    const answer = await call(path, { ...init, headers, redirect: "manual" }, this.bindings);
    if (answer.headers.get("Content-Type")?.startsWith("text/html")) {
      this.page = { url: new URL(path, ORIGIN), policy: answer.headers.get("Referrer-Policy") ?? "" };
    }
    for (const line of answer.headers.getSetCookie()) {
      const [pair, ...attributes] = line.split(";");
      const at = pair.indexOf("=");
      const name = pair.slice(0, at).trim();
      const value = pair.slice(at + 1).trim();
      if (!value || attributes.some((attribute) => /^\s*max-age=0\s*$/i.test(attribute))) this.cookies.delete(name);
      else this.cookies.set(name, value);
    }
    return answer;
  }

  /** A form posted from the page the browser shows (fetch that page first), or, with `origin`, from another site's. */
  post(path: string, fields: Record<string, string> | [string, string][], init: { origin?: string | null } = {}):
    Promise<Response> {
    if (init.origin === undefined && !this.page) throw new Error(`a form is posted from a page: fetch the one ${path}'s is on`);
    const origin = init.origin === undefined ? formOrigin(this.page!, new URL(path, ORIGIN)) : init.origin;
    return this.fetch(path, { ...form(fields), origin });
  }

  /** Signs in with a code mailed to `email`: the account's id. */
  async signInByEmail(email: string): Promise<string> {
    expect((await this.fetch("/signin?next=%2Faccount")).status).toBe(200);
    const sent = await this.post("/signin/email", { email, next: "/account" });
    expect(sent.status).toBe(200);
    const signed = await this.post("/signin/email/verify", { email, code: await mailedCode(email), next: "/account" });
    expect(signed.status).toBe(302);
    expect(signed.headers.get("Location")).toBe("/account");
    return this.account();
  }

  /** The account the browser is signed in to, by `GET /v1/account`. */
  async account(): Promise<string> {
    const answer = await this.fetch("/v1/account");
    expect(answer.status).toBe(200);
    return (await answer.json<{ id: string }>()).id;
  }
}

/** A computer's request: JSON or a form, its bearer, from an address of its own unless it names one. */
export async function api(path: string, init: RequestInit & { token?: string } = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (init.token) headers.set("Authorization", `Bearer ${init.token}`);
  if (!headers.has("CF-Connecting-IP")) headers.set("CF-Connecting-IP", someAddress());
  return call(path, { ...init, headers });
}
