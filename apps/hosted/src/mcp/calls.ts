/** What the MCP server's tools share: a call's caller, the service's own routes called as that caller, and a tool's
 * result made of a route's answer. A tool is its route: what it answers is what the route answers, as MCP says it. */

import type { Caller } from "../auth/authenticate";
import type { Env } from "../env";
import type { Context, Handler } from "../worker";

/** One request to the MCP server: its bindings, and who calls, as the token said. */
export interface McpCall {
  env: Env;
  ctx: ExecutionContext;
  caller: Caller;
}

/** A JSON-RPC error: its code, its message and what it carries. */
export class RpcError extends Error {
  constructor(readonly code: number, message: string, readonly data?: unknown) {
    super(message);
  }
}

export const PARSE_ERROR = -32700;
export const INVALID_REQUEST = -32600;
export const METHOD_NOT_FOUND = -32601;
export const INVALID_PARAMS = -32602;

export type Structured = Record<string, unknown>;

export type Content =
  | { type: "text"; text: string }
  | { type: "image"; data: string; mimeType: string }
  | { type: "resource_link"; uri: string; name: string; mimeType?: string; description?: string };

/** A tool's result. */
export interface ToolResult {
  content: Content[];
  structuredContent?: Structured;
  isError?: boolean;
  _meta?: Structured;
}

/** A request of one of the service's routes as `call`'s caller, on the service's own origin (so every link it
 * answers is the service's, not the MCP server's), as the router hands it to its handler. */
export function contextOf(call: McpCall, method: string, path: string, body?: unknown,
                          params: Record<string, string> = {}): Context {
  const url = new URL(`${call.env.ORIGIN}${path}`);
  const text = body === undefined ? undefined : JSON.stringify(body);
  const headers: HeadersInit = text === undefined ? {} : {
    "Content-Type": "application/json", "Content-Length": String(new TextEncoder().encode(text).byteLength),
  };
  const request = new Request(url, { method, headers, body: text });
  return { request, env: call.env, ctx: call.ctx, url, params, caller: call.caller, who: async () => call.caller };
}

/** A route's handler's answer to `call`. */
export async function routed(call: McpCall, handler: Handler, method: string, path: string, body?: unknown,
                             params?: Record<string, string>): Promise<Response> {
  return handler(contextOf(call, method, path, body, params));
}

/** A result that answers `structured`: its JSON as its text, unless the text is said, and any more content after. */
export function answered(structured: Structured, text = JSON.stringify(structured), more: Content[] = []): ToolResult {
  return { content: [{ type: "text", text }, ...more], structuredContent: structured };
}

/** A refusal as a tool's result: `{error, hint, reason}` (and what else the route said), its hint as its text. */
export function refused(body: { error: string; hint: string; reason?: string } & Structured): ToolResult {
  return { content: [{ type: "text", text: body.hint }], structuredContent: { ...body, reason: body.reason ?? body.error },
           isError: true };
}

/** A route's answer: its JSON where it did what was asked, else its refusal as a tool's result. */
export async function outcome(response: Response): Promise<{ body: Structured; status: number } | { refusal: ToolResult }> {
  const text = await response.text();
  let body: Structured = {};
  try {
    body = text ? JSON.parse(text) as Structured : {};
  } catch {
    body = { error: "failed", hint: text.slice(0, 300) || `the service answered ${response.status}` };
  }
  if (response.status < 300) return { body, status: response.status };
  const error = typeof body.error === "string" ? body.error : "failed";
  const hint = typeof body.hint === "string" ? body.hint : `the service answered ${response.status}`;
  return { refusal: refused({ ...body, error, hint }) };
}

/** A tool's input schema's checks, for the tools the service writes its own schemas for: the type of each
 * argument (an array's items too), its enum, the required ones, and no others. The problem, or null. */
export function inputProblem(tool: string, schema: Structured, args: Structured): string | null {
  const properties = (schema.properties ?? {}) as Record<string, Structured>;
  for (const name of Object.keys(args)) {
    if (!Object.hasOwn(properties, name)) return `${tool} takes no argument ${JSON.stringify(name)}.`;
  }
  for (const name of (schema.required ?? []) as string[]) {
    if (args[name] === undefined || args[name] === null) return `${tool} needs ${name}.`;
  }
  for (const [name, property] of Object.entries(properties)) {
    const value = args[name];
    if (value === undefined || value === null) continue;
    if (!typed(value, property)) return `${name} is not of its type (${describe(property)}).`;
  }
  return null;
}

function typed(value: unknown, schema: Structured): boolean {
  if (Array.isArray(schema.enum) && !schema.enum.includes(value)) return false;
  switch (schema.type) {
    case "string":
      return typeof value === "string";
    case "integer":
      return Number.isInteger(value);
    case "number":
      return typeof value === "number" && Number.isFinite(value);
    case "boolean":
      return typeof value === "boolean";
    case "array":
      return Array.isArray(value) && (typeof schema.maxItems !== "number" || value.length <= schema.maxItems)
        && value.every((item) => typed(item, (schema.items ?? {}) as Structured));
    default:
      return true;
  }
}

function describe(schema: Structured): string {
  if (Array.isArray(schema.enum)) return `one of ${schema.enum.join(", ")}`;
  if (schema.type === "array") return `an array of ${describe((schema.items ?? {}) as Structured)}`;
  return String(schema.type);
}
