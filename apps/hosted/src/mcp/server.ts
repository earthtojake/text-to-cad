/**
 * The remote MCP server, `<MCP_ORIGIN>/mcp` (`https://mcp.cad.fun/mcp`): Streamable HTTP, stateless, every call
 * answered as JSON in the response to its own POST. Each message is read, answered and forgotten: there is no
 * session, no stream of the server's own, and nothing kept between calls but what the service keeps anyway (a build's
 * row is its task).
 *
 * The host, `mcp.cad.fun`, is the authorization server's protected resource (`OAuthResourceServer`): it serves its
 * metadata (RFC 9728, at `/.well-known/oauth-protected-resource/mcp` and at the bare well-known path), answers a call
 * with no valid token `401` with `WWW-Authenticate: Bearer resource_metadata="..."`, and hands every other to this
 * server with the token's account and scopes. A token is an access token the authorization server issued for this
 * resource (never the API's), or a personal token. Each tool, and each task method, checks its own scope: a call that
 * needs one the token lacks is `403` with `WWW-Authenticate: Bearer error="insufficient_scope"`, naming the scopes to
 * ask for (step-up).
 *
 * Protocol revisions: 2026-07-28 (`server/discover`, each request's `_meta`), and before it 2025-11-25, 2025-06-18,
 * 2025-03-26 and 2024-11-05 (`initialize`). Tasks are the 2025-11-25 utility, for `cad_build` (`tasks.ts`).
 */

import { insufficientScope, OAuthResourceServer, type OAuthResourceAuth } from "@cloudflare/workers-oauth-provider";

import { suspensionOf } from "../abuse";
import { SCOPES, type Scope } from "../auth/authenticate";
import { authorization, mcpResource, type Props } from "../auth/provider";
import { personalCaller, PREFIX } from "../auth/tokens";
import type { Env } from "../env";
import { finished, json, lengthOf, readAtMost, refuse } from "../http";
import packageJson from "../../package.json";
import { INVALID_PARAMS, INVALID_REQUEST, inputProblem, METHOD_NOT_FOUND, PARSE_ERROR, refused, RpcError,
         type McpCall, type Structured } from "./calls";
import { listedPage, ownsUri, pageUri, readPage } from "./app";
import { cancelTask, getTask, listTasks, taskResult } from "./tasks";
import { listed, MESSAGE_BYTES, tools, type Tool } from "./tools";

/** The protocol revisions served, the newest first; `initialize` answers one it does not serve with `INITIALIZED`. */
export const PROTOCOL_VERSIONS = ["2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const INITIALIZED = "2025-11-25";
const STATELESS = "2026-07-28";
/** A resource the server has none of. */
const RESOURCE_NOT_FOUND = -32002;
/** The `_meta` keys of the 2026-07-28 revision. */
const META_VERSION = "io.modelcontextprotocol/protocolVersion";
const META_SERVER = "io.modelcontextprotocol/serverInfo";

export const SERVER_INFO = { name: "cad", title: "CAD", version: packageJson.version };

export const INSTRUCTIONS = "CAD builds CAD models from Python you send (build123d with cad's decorators) on "
  + "cad.fun's machines, keeps them in your account, and shows them. Build with cad_build (the whole module each "
  + "time); read with cad_inspect, cad_snapshot and cad_dfm; get a file with cad_export (a download link); show with "
  + "cad_show, or cad_open once if no view is open; put a file of the person's in the account with cad_upload.";

const CAPABILITIES = {
  tools: { listChanged: false },
  resources: { listChanged: false },
  tasks: { list: {}, cancel: {}, requests: { tools: { call: {} } } },
};

/** The scope each task method needs. */
const TASK_SCOPES: Record<string, Scope> = {
  "tasks/get": "cad:read", "tasks/result": "cad:read", "tasks/list": "cad:read", "tasks/cancel": "cad:build",
};

interface Message {
  jsonrpc?: unknown;
  id?: unknown;
  method?: unknown;
  params?: unknown;
}

/** A call that needs `scope`, which the token lacks: the challenge that asks for it beside the scopes it has. */
class Insufficient extends Error {
  constructor(readonly scope: Scope, readonly what: string) {
    super(`${what} needs the ${scope} scope`);
  }
}

// ---- the host ----------------------------------------------------------------------------------------------------

const hosts = new Map<string, OAuthResourceServer<Env, Props>>();

/** The MCP host for `env`'s origins, made once an isolate. */
function host(env: Env): OAuthResourceServer<Env, Props> {
  const resource = mcpResource(env);
  let found = hosts.get(`${env.ORIGIN} ${resource}`);
  if (!found) {
    found = new OAuthResourceServer<Env, Props>({
      resourceMetadata: { resource, authorization_servers: [env.ORIGIN], resource_name: "CAD" },
      requiredScopes: [...SCOPES],
      // A suspended account's token is none here: the app signs in again, and the sign-in says why.
      validateToken: (bindings) => async (audience, token) => {
        const found = token.startsWith(PREFIX)
          ? await personalCaller(bindings, token).then((caller) => caller
            && { props: { account: caller.account }, audience, scope: [...caller.scopes] })
          : await authorization(bindings).validateToken<Props>(audience, token, bindings);
        return found && (await suspensionOf(bindings, found.props.account)) === null ? found : null;
      },
      handler: {
        fetch: (request, bindings, ctx) => serve(request, { env: bindings, ctx, caller: {
          account: ctx.props.account, via: "bearer",
          scopes: new Set(SCOPES.filter((scope) => ctx.auth.scope.includes(scope))),
        } }, ctx.auth),
      },
    });
    hosts.set(`${env.ORIGIN} ${resource}`, found);
  }
  return found;
}

/** Every request to the MCP server's host. */
export async function mcpFetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
  const url = new URL(request.url);
  // A client of a revision that looks for the metadata at the bare path finds it there too.
  if (url.pathname === "/.well-known/oauth-protected-resource") {
    url.pathname += new URL(mcpResource(env)).pathname;
    request = new Request(url, request);
  }
  const answer = await host(env).fetch(request, env, ctx);
  if (answer.body !== null || (answer.status !== 401 && answer.status !== 404)) return finished(answer);
  // The provider's challenge and its 404 carry no body: the service's refusals do.
  const headers = new Headers(answer.headers);
  headers.delete("Content-Length");
  return finished(answer.status === 401
    ? refuse("unauthorized", "Sign in to cad.fun: this MCP server needs a token its authorization server issued.", {},
             headers)
    : refuse("not_found", `Nothing is at ${url.pathname}: the MCP server is ${mcpResource(env)}.`, {}, headers));
}

// ---- the transport -----------------------------------------------------------------------------------------------

/** One HTTP request to `/mcp`, from a caller the host let through. */
async function serve(request: Request, call: McpCall, auth: OAuthResourceAuth): Promise<Response> {
  if (request.method !== "POST") {
    return refuse("method_not_allowed", "This MCP server is stateless: POST each message; it opens no stream.", {},
                  { Allow: "POST" });
  }
  const type = (request.headers.get("Content-Type") ?? "").split(";")[0].trim().toLowerCase();
  if (type !== "application/json") return json(415, rpcError(null, INVALID_REQUEST, "Content-Type is application/json."));
  const accept = request.headers.get("Accept");
  if (accept !== null && !/application\/json|\*\/\*|application\/\*/i.test(accept)) {
    return json(406, rpcError(null, INVALID_REQUEST, "Accept application/json: every answer is JSON."));
  }
  const version = request.headers.get("MCP-Protocol-Version");
  if (version !== null && !PROTOCOL_VERSIONS.includes(version)) {
    return json(400, rpcError(null, INVALID_REQUEST, `MCP-Protocol-Version ${version} is not served: `
      + PROTOCOL_VERSIONS.join(", ")));
  }
  // A body past the most one message carries is refused by its Content-Length, or as the read runs past it.
  const declared = lengthOf(request);
  const body = declared !== null && declared > MESSAGE_BYTES ? null
    : await readAtMost(request, declared ?? 0, MESSAGE_BYTES);
  if (!body) {
    return json(413, rpcError(null, INVALID_REQUEST, `A message to this server carries ${MESSAGE_BYTES / 1024 / 1024} `
      + "MiB at most (its whole body): send a larger file by the upload link cad_upload answers when called with the "
      + "file's name alone."));
  }
  let message: Message;
  try {
    message = JSON.parse(new TextDecoder().decode(body));
  } catch {
    return json(400, rpcError(null, PARSE_ERROR, "The body is not JSON."));
  }
  if (!message || typeof message !== "object" || Array.isArray(message) || message.jsonrpc !== "2.0") {
    return json(400, rpcError(null, INVALID_REQUEST, "The body is one JSON-RPC 2.0 message."));
  }
  // A notification, or a response to a request of the server's (it sends none): taken, nothing answered.
  if (typeof message.method !== "string" || !("id" in message)) return new Response(null, { status: 202 });
  const id = message.id;
  if (typeof id !== "string" && typeof id !== "number") {
    return json(400, rpcError(null, INVALID_REQUEST, "A request's id is a string or a number."));
  }
  const params = (message.params ?? {}) as Structured;
  if (typeof params !== "object" || Array.isArray(params)) {
    return json(200, rpcError(id, INVALID_PARAMS, "params is an object."));
  }
  const meta = (params._meta ?? {}) as Structured;
  const stateless = (version ?? meta[META_VERSION]) === STATELESS;
  try {
    const result = await answer(message.method, params, call);
    if (stateless) result._meta = { ...(result._meta as Structured | undefined), [META_SERVER]: SERVER_INFO };
    return json(200, { jsonrpc: "2.0", id, result });
  } catch (error) {
    if (error instanceof Insufficient) {
      const asked = SCOPES.filter((scope) => scope === error.scope || call.caller.scopes.has(scope));
      return finished(insufficientScope(auth, asked, `${error.what} needs the ${error.scope} scope.`));
    }
    if (error instanceof RpcError) return json(200, rpcError(id, error.code, error.message, error.data));
    throw error;
  }
}

function rpcError(id: unknown, code: number, message: string, data?: unknown): Structured {
  return { jsonrpc: "2.0", id: id ?? null, error: { code, message, ...(data === undefined ? {} : { data }) } };
}

// ---- the methods -------------------------------------------------------------------------------------------------

async function answer(method: string, params: Structured, call: McpCall): Promise<Structured> {
  switch (method) {
    case "initialize": {
      const asked = params.protocolVersion;
      return {
        protocolVersion: typeof asked === "string" && PROTOCOL_VERSIONS.includes(asked) ? asked : INITIALIZED,
        capabilities: CAPABILITIES, serverInfo: SERVER_INFO, instructions: INSTRUCTIONS,
      };
    }
    case "server/discover":
      return { supportedVersions: PROTOCOL_VERSIONS, capabilities: CAPABILITIES, instructions: INSTRUCTIONS };
    case "ping":
      return {};
    case "tools/list": {
      const uri = await pageUri(call.env);
      return { tools: tools().map((tool) => listed(tool, uri)) };
    }
    // The CAD app's page (`app.ts`), which an app that shows MCP Apps mounts for cad_open.
    case "resources/list":
      return { resources: [await listedPage(call.env)] };
    case "resources/templates/list":
      return { resourceTemplates: [] };
    case "resources/read":
      if (!ownsUri(params.uri)) throw new RpcError(RESOURCE_NOT_FOUND, `There is no resource ${JSON.stringify(params.uri)}.`);
      return readPage(call.env, params.uri as string);
    case "tools/call":
      return callTool(params, call);
    case "tasks/get":
    case "tasks/result":
    case "tasks/cancel":
    case "tasks/list": {
      const scope = TASK_SCOPES[method];
      if (!call.caller.scopes.has(scope)) throw new Insufficient(scope, method);
      if (method === "tasks/list") return { ...(await listTasks(call)) };
      if (method === "tasks/get") return { ...(await getTask(call, params)) };
      if (method === "tasks/cancel") return { ...(await cancelTask(call, params)) };
      return { ...(await taskResult(call, params)) };
    }
    default:
      throw new RpcError(METHOD_NOT_FOUND, `${method} is not a method of this server.`);
  }
}

/** `tools/call`: the tool, given its scope and its arguments, run; with `task`, the task it made. */
async function callTool(params: Structured, call: McpCall): Promise<Structured> {
  const tool: Tool | undefined = tools().find((each) => each.name === params.name);
  if (!tool) throw new RpcError(INVALID_PARAMS, `There is no tool ${JSON.stringify(params.name)}.`);
  if (!call.caller.scopes.has(tool.scope)) throw new Insufficient(tool.scope, tool.name);
  const args = (params.arguments ?? {}) as Structured;
  if (typeof args !== "object" || Array.isArray(args)) {
    return { ...refused({ error: "bad_request", hint: `${tool.name}'s arguments are an object.` }) };
  }
  const task = params.task !== undefined;
  if (task && tool.execution?.taskSupport !== "optional" && tool.execution?.taskSupport !== "required") {
    throw new RpcError(METHOD_NOT_FOUND, `${tool.name} is not run as a task.`);
  }
  if (tool.checked) {
    const problem = inputProblem(tool.name, tool.inputSchema, args);
    if (problem) return { ...refused({ error: "bad_request", hint: problem }) };
  }
  const result = await tool.run(call, args, task);
  if (task && !("task" in result)) {
    // Refused before any build was made: no task, the refusal as the request's error.
    const body = result.structuredContent as { error: string; hint: string };
    throw new RpcError(body.error === "bad_request" || body.error === "not_found" ? INVALID_PARAMS : -32000,
                       body.hint, body);
  }
  return { ...result };
}
