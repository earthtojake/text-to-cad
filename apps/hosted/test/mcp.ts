/** The MCP server as an agent app reaches it, for the tests: JSON-RPC posted to `https://mcp.cad.fun/mcp` through the
 * Worker, with a personal token of the account's. */

import { env } from "cloudflare:workers";
import { expect } from "vitest";

import { makeToken } from "../src/auth/tokens";
import type { Env } from "../src/env";
import { MCP } from "./apps";
import { call } from "./browser";

export { MCP };

/** A personal token of `account`'s, of `scopes`. */
export async function tokenOf(account: string, scopes = ["cad:read", "cad:build"]): Promise<string> {
  const made = await makeToken(env, account, { name: "an app", scopes });
  if (!("made" in made)) throw new Error("no token was made");
  return made.made.token;
}

let ids = 0;

/** One message posted to the server: its HTTP answer, under `bindings` (the tests' own by default). */
export function post(token: string | null, message: unknown, headers: HeadersInit = {}, bindings: Env = env): Promise<Response> {
  return call(MCP, { method: "POST", body: JSON.stringify(message), headers: {
    "Content-Type": "application/json", Accept: "application/json, text/event-stream",
    ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers,
  } }, bindings);
}

/** A request's result; it fails the test where the server answers an error. */
export async function rpc<T = Record<string, any>>(token: string, method: string, params: unknown = {},
                                                   headers: HeadersInit = {}, bindings: Env = env): Promise<T> {
  const answer = await post(token, { jsonrpc: "2.0", id: (ids += 1), method, params }, headers, bindings);
  expect(answer.status, method).toBe(200);
  const body = await answer.json<{ result?: T; error?: unknown }>();
  expect(body.error, method).toBeUndefined();
  return body.result!;
}

/** A request's JSON-RPC error. */
export async function rpcError(token: string, method: string, params: unknown = {},
                               bindings: Env = env): Promise<{ code: number; message: string; data?: any }> {
  const answer = await post(token, { jsonrpc: "2.0", id: (ids += 1), method, params }, {}, bindings);
  expect(answer.status, method).toBe(200);
  const body = await answer.json<{ error?: { code: number; message: string; data?: any } }>();
  expect(body.error, method).toBeDefined();
  return body.error!;
}

export interface Result {
  content: ({ type: "text"; text: string } | { type: "image"; data: string; mimeType: string }
            | { type: "resource_link"; uri: string; name: string; mimeType?: string })[];
  structuredContent?: Record<string, any>;
  isError?: boolean;
  _meta?: Record<string, any>;
}

/** A tool's result. */
export function tool(token: string, name: string, args: Record<string, unknown> = {}, bindings: Env = env): Promise<Result> {
  return rpc<Result>(token, "tools/call", { name, arguments: args }, {}, bindings);
}

/** A result's text. */
export function text(result: Result): string {
  const first = result.content[0];
  return first.type === "text" ? first.text : "";
}

/** A refusal's `{error, hint, reason}`. */
export function refusedAs(result: Result, error: string, reason = error): Record<string, any> {
  expect(result.isError, JSON.stringify(result)).toBe(true);
  expect(result.structuredContent).toMatchObject({ error, reason, hint: expect.stringMatching(/\S/) });
  expect(text(result)).toBe(result.structuredContent!.hint);
  return result.structuredContent!;
}
