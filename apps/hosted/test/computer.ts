/** `cad login`'s side of the device flow, and the person who answers it, for the tests. */

import { env } from "cloudflare:workers";
import { expect } from "vitest";

import { sha256 } from "../src/auth/secrets";
import { address, api, Browser, form } from "./browser";

const open = { ...env, SIGNUP: "open" };
export const GRANT = "urn:ietf:params:oauth:grant-type:device_code";

export interface Started {
  device_code: string;
  user_code: string;
  verification_uri: string;
  verification_uri_complete: string;
  expires_in: number;
  interval: number;
}

export interface Pair {
  access_token: string;
  token_type: string;
  expires_in: number;
  refresh_token: string;
  scope: string;
}

/** `cad login`'s first request. */
export async function start(scope = "cad:read cad:build"): Promise<Started> {
  const answer = await api("/oauth/device", form({ client_id: "cad-cli", scope }));
  expect(answer.status).toBe(200);
  return answer.json<Started>();
}

/** One ask for the flow's tokens, as `cad login` makes it. */
export function poll(code: string) {
  return api("/oauth/token", form({ grant_type: GRANT, device_code: code, client_id: "cad-cli" }));
}

export async function error(answer: Response): Promise<string> {
  expect(answer.status).toBe(400);
  return (await answer.json<{ error: string }>()).error;
}

/** Lets the next ask of a flow be on time, as if its interval had passed. */
export async function intervalPassed(code: string): Promise<void> {
  const key = `device:${await sha256(code)}`;
  const flow = await env.OAUTH_KV.get<{ asked: number; expires: number }>(key, "json");
  await env.OAUTH_KV.put(key, JSON.stringify({ ...flow, asked: 0 }));
}

/** A browser signed in to a new account, which answers flows on the device page. */
export async function person(): Promise<{ browser: Browser; account: string }> {
  const browser = new Browser(open);
  return { browser, account: await browser.signInByEmail(address()) };
}

export async function answer(browser: Browser, flow: Started, decision: "allow" | "deny"): Promise<Response> {
  const shown = await browser.fetch(`/device?code=${flow.user_code}`);
  expect(shown.status).toBe(200);
  expect(await shown.text()).toContain(flow.user_code);
  return browser.post("/device", { code: flow.user_code.toLowerCase().replace("-", " "), decision });
}

/** A computer signed in to `account` by the device flow: its pair. */
export async function signedInComputer(browser: Browser, scope?: string): Promise<Pair> {
  const flow = await start(scope);
  expect((await answer(browser, flow, "allow")).status).toBe(200);
  const tokens = await poll(flow.device_code);
  expect(tokens.status).toBe(200);
  return tokens.json<Pair>();
}

export function refresh(token: string) {
  return api("/oauth/token", form({ grant_type: "refresh_token", refresh_token: token, client_id: "cad-cli" }));
}

