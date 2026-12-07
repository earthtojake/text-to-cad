/**
 * cad-fun: the hosted service's Worker (docs/design/hosted.md). One router over a table of routes, each a path and
 * the methods it answers, each method with who may call it. The router answers what no route takes -- 404 for a
 * path no route has, 405 (with `Allow`) for a method its route has not -- asks who calls where a route needs an
 * account (401 for no one, 403 for a credential without the route's scope), and gives every answer the headers every
 * answer carries. The browser's session cookie signs in only where a route takes it: a read of a route that takes
 * the cookie, and a route that takes a session (and nothing else). The MCP server's host, `MCP_ORIGIN`, is its own
 * (src/mcp/server.ts).
 */

import { ADMIN_ROUTES } from "./api/admin";
import { MACHINE_ROUTES, STORAGE_ROUTES } from "./api/routes";
import { authenticate, type Authenticate, type Caller, type Scope } from "./auth/authenticate";
import { AUTH_ROUTES } from "./auth/routes";
import { renewed } from "./auth/sessions";
import type { Env } from "./env";
import { finished, refuse } from "./http";
import { mcpFetch } from "./mcp/server";
import { privacyPage, termsPage } from "./pages/legal";
import { reportPageRoute, reportRoute } from "./pages/report";
import { rulesPage } from "./pages/rules";
import { installRoute, landingRoute } from "./pages/site";
import { sweep } from "./sweep";

export { Account } from "./objects/account";
export { Builder } from "./objects/builder";

/** A request as a route's handler gets it: the path's parameters decoded, and its caller where the route needs
 * one. */
export interface Context {
  request: Request;
  env: Env;
  ctx: ExecutionContext;
  url: URL;
  params: Record<string, string>;
  caller: Caller | null;
  /** Asks who calls (once a request, taken as the router takes a caller), for a public route that takes a caller
   * where one comes (a share's delete). */
  who: () => Promise<Caller | null>;
  /** The most bytes an answer may be, whole, for a caller that takes no longer one (the MCP server's `cad_http`,
   * one reply): a route that makes its answers to fit (a pieces' read) does so; none: no such most. */
  oneReply?: number;
}

export type Handler = (context: Context) => Response | Promise<Response>;

/** Who may call a method: anyone (`public`), any signed-in caller (`account`), one whose credential carries a
 * scope, or only the browser signed in, by its session cookie (`session`). Elsewhere a caller is a bearer token's,
 * but on a read marked `cookie`. */
export type Access = "public" | "account" | "session" | Scope;

/** A method of a route: who may call it, and what answers. `cookie` lets the browser's session cookie sign in a read
 * as well as a bearer token (a page's reads); a `session` route takes the cookie alone. */
export interface Method {
  access: Access;
  handler: Handler;
  cookie?: true;
}

export interface Route {
  /** `/v1/files/:name+/content`: a `:word` is one segment, a `:word+` one or more, joined by `/`. */
  path: string;
  methods: Partial<Record<string, Method>>;
}

/** The service's routes. */
export const ROUTES: Route[] = [
  // The landing page, for a browser not signed in (one signed in goes to its dashboard), and the install guide.
  { path: "/", methods: { GET: { access: "public", cookie: true, handler: landingRoute } } },
  { path: "/install", methods: { GET: { access: "public", cookie: true, handler: installRoute } } },
  // The Terms of Use and the Privacy Policy, which the sign-in page and the sign-in providers' consent screens link to.
  { path: "/terms", methods: { GET: { access: "public", handler: termsPage } } },
  { path: "/privacy", methods: { GET: { access: "public", handler: privacyPage } } },
  // What may not be shared, and how it is reported; the form that reports a share, for anyone (src/abuse.ts).
  { path: "/acceptable-use", methods: { GET: { access: "public", handler: rulesPage } } },
  { path: "/report", methods: {
    GET: { access: "public", handler: reportPageRoute },
    POST: { access: "public", handler: reportRoute },
  } },
  ...AUTH_ROUTES,
  ...STORAGE_ROUTES,
  ...MACHINE_ROUTES,
  // The operator's: 404 to anyone else (src/api/admin.ts).
  ...ADMIN_ROUTES,
];

const READS = new Set(["GET", "HEAD"]);

type Segment = { literal: string } | { param: string; rest: boolean };

function compile(path: string): Segment[] {
  return path.split("/").slice(1).map((part) => {
    if (!part.startsWith(":")) return { literal: part };
    return part.endsWith("+") ? { param: part.slice(1, -1), rest: true } : { param: part.slice(1), rest: false };
  });
}

/** The parameters `parts` gives `pattern`, or null where it does not match. A `rest` parameter takes as few
 * segments as lets the rest match. */
function match(pattern: Segment[], parts: string[]): Record<string, string[]> | null {
  if (pattern.length === 0) return parts.length === 0 ? {} : null;
  const [head, ...tail] = pattern;
  if ("literal" in head) {
    return parts.length > 0 && parts[0] === head.literal ? match(tail, parts.slice(1)) : null;
  }
  // A parameter's segments are never empty: `/v1/files/` names no file.
  const empty = parts.indexOf("");
  const most = Math.min(head.rest ? parts.length : 1, empty === -1 ? parts.length : empty);
  for (let taken = 1; taken <= most; taken += 1) {
    const found = match(tail, parts.slice(taken));
    if (found) return { [head.param]: parts.slice(0, taken), ...found };
  }
  return null;
}

/** A segment of a path, percent-decoded; null for one that does not decode. */
function decoded(segment: string): string | null {
  try {
    return decodeURIComponent(segment);
  } catch {
    return null;
  }
}

/** The Worker's fetch handler over `routes`, asking `who` for the caller. */
export function router(routes: Route[], who: Authenticate = authenticate) {
  const compiled = routes.map((route) => ({ route, pattern: compile(route.path) }));
  const routed = async (request: Request, env: Env, ctx: ExecutionContext): Promise<Response> => {
    const url = new URL(request.url);
    const parts = url.pathname.split("/").slice(1);
    for (const { route, pattern } of compiled) {
      const found = match(pattern, parts);
      if (!found) continue;
      const head = request.method === "HEAD" && !route.methods.HEAD;
      const method = route.methods[head ? "GET" : request.method];
      if (!method) {
        const allowed = Object.keys(route.methods);
        if (allowed.includes("GET") && !allowed.includes("HEAD")) allowed.push("HEAD");
        return finished(refuse("method_not_allowed", `${url.pathname} takes ${allowed.join(", ")}.`, {},
                               { Allow: allowed.join(", ") }));
      }
      const params: Record<string, string> = {};
      for (const [name, segments] of Object.entries(found)) {
        const texts = segments.map(decoded);
        if (texts.some((text) => text === null)) {
          return finished(refuse("bad_request", "A path's segments are percent-encoded UTF-8."));
        }
        params[name] = texts.join("/");
      }
      // Who calls, asked once: the session cookie is a caller only on a route that takes a session, and for a read
      // of one that takes the cookie too. A suspended account's bearer is refused here, and is no handler's caller.
      let calling: Promise<Caller | null> | undefined;
      const whoever = () => (calling ??= who(request, env).then((each) => (
        each?.via === "cookie" && method.access !== "session" && !(method.cookie && READS.has(request.method))
          ? null : each)));
      const asked = async () => {
        const each = await whoever();
        return each?.suspended === undefined ? each : null;
      };
      let caller: Caller | null = null;
      if (method.access !== "public") {
        const suspended = (await whoever())?.suspended;
        if (suspended !== undefined) return finished(refuse("suspended", suspended));
        caller = await asked();
        if (!caller) {
          return finished(refuse("unauthorized", "Sign in to cad.fun first: cad login, or a token in CAD_TOKEN.",
                                 {}, { "WWW-Authenticate": "Bearer" }));
        }
        if (method.access === "session" && caller.via !== "cookie") {
          return finished(refuse("forbidden", `${url.pathname} answers only the browser signed in to cad.fun, at /account.`));
        }
        if (method.access !== "account" && method.access !== "session" && !caller.scopes.has(method.access)) {
          return finished(refuse("forbidden", `This needs the ${method.access} scope, which this credential does not carry.`));
        }
      }
      const answer = finished(await method.handler({ request, env, ctx, url, params, caller, who: asked }));
      return head ? new Response(null, answer) : answer;
    }
    return finished(refuse("not_found", `Nothing is at ${url.pathname}.`));
  };
  // Every answer, whoever asked for the session (the router, a page): a session its request found due is renewed
  // with it, the browser's cookie set again (src/auth/sessions.ts).
  return async (request: Request, env: Env, ctx: ExecutionContext): Promise<Response> => (
    renewed(request, env, await routed(request, env, ctx)));
}

const routed = router(ROUTES);

export default {
  // Two hosts: the MCP server's (src/mcp/server.ts), and the service's, every other route.
  fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    return new URL(request.url).host === new URL(env.MCP_ORIGIN).host ? mcpFetch(request, env, ctx) : routed(request, env, ctx);
  },
  // Daily (wrangler.jsonc's `triggers`): what no account keeps any longer is deleted.
  scheduled(controller, env, ctx) {
    ctx.waitUntil(sweep(env, controller.scheduledTime));
  },
} satisfies ExportedHandler<Env>;
