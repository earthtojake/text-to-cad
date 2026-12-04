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

/** A form's body. */
export function form(fields: Record<string, string>): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams(fields).toString() };
}

/** A client's address no other test comes from: the sign-in limits count by it. */
export function someAddress(): string {
  return `2001:db8::${crypto.randomUUID().slice(0, 4)}:${crypto.randomUUID().slice(0, 4)}`;
}

let addresses = 0;

/** An address no other test uses. */
export function address(name = "ada"): string {
  addresses += 1;
  return `${name}-${addresses}-${crypto.randomUUID().slice(0, 8)}@example.com`;
}

/** Lets `email` make an account while SIGNUP is `allowlist`. */
export async function invite(email: string): Promise<void> {
  await env.DB.prepare("INSERT INTO allowlist (email, added) VALUES (?, '2026-12-04T09:00:00Z')").bind(email).run();
}

/** The text of the newest mail sent to `email`, or null for none within 5 seconds. */
export async function mail(email: string): Promise<string | null> {
  const answer = await env.TEST_MAILBOX.fetch(`http://mailbox/?to=${encodeURIComponent(email)}`);
  return answer.ok ? answer.text() : null;
}

/** The code of the newest mail sent to `email`. */
export async function mailedCode(email: string): Promise<string> {
  const text = await mail(email);
  const code = text?.match(/ is (\d{6})\./)?.[1];
  expect(code, `a code mailed to ${email}`).toBeTruthy();
  return code!;
}

/** A browser: its cookies, kept from each answer and sent with each request, from an address of its own; a form it
 * posts comes from the service's own page (its `Origin`). */
export class Browser {
  readonly cookies = new Map<string, string>();
  readonly address = someAddress();
  constructor(readonly bindings: Env = env) {}

  async fetch(path: string, init: RequestInit & { origin?: string | null } = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    if (this.cookies.size) headers.set("Cookie", [...this.cookies].map(([name, value]) => `${name}=${value}`).join("; "));
    headers.set("CF-Connecting-IP", this.address);
    const method = (init.method ?? "GET").toUpperCase();
    const origin = init.origin === undefined ? (method === "GET" || method === "HEAD" ? null : ORIGIN) : init.origin;
    if (origin) headers.set("Origin", origin);
    const answer = await call(path, { ...init, headers, redirect: "manual" }, this.bindings);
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

  post(path: string, fields: Record<string, string>, init: { origin?: string | null } = {}): Promise<Response> {
    return this.fetch(path, { ...form(fields), ...init });
  }

  /** Signs in with a code mailed to `email`: the account's id. */
  async signInByEmail(email: string): Promise<string> {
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
