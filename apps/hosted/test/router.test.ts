import { createExecutionContext } from "cloudflare:test";
import { env, exports } from "cloudflare:workers";
import { describe, expect, it } from "vitest";

import { LEGACY_ROUTES } from "../src/api/routes";
import type { Authenticate } from "../src/auth/authenticate";
import { REFUSALS } from "../src/http";
import { ROUTES as WORKER_ROUTES, router, type Handler, type Route } from "../src/worker";
import { headerAuthenticate } from "./auth";

const echo = (name: string) => ({ params, caller }: { params: Record<string, string>; caller: unknown }) =>
  Response.json({ route: name, params, caller: caller && { ...(caller as object), scopes: [...(caller as { scopes: Set<string> }).scopes] } });

const ROUTES: Route[] = [
  { path: "/v1/open", methods: { GET: { access: "public", handler: echo("open") } } },
  { path: "/v1/files/:name+/content", methods: { GET: { access: "cad:read", handler: echo("content") } } },
  { path: "/v1/files/:name+", methods: {
    GET: { access: "cad:read", handler: echo("file") },
    PUT: { access: "cad:build", handler: echo("put") },
    DELETE: { access: "cad:build", handler: echo("delete") },
  } },
  { path: "/v1/account", methods: { GET: { access: "account", cookie: true, handler: echo("account") } } },
  { path: "/v1/builds/:id", methods: { GET: { access: "cad:read", handler: echo("build") } } },
  { path: "/v1/own", methods: { GET: { access: "session", handler: echo("own") }, POST: { access: "session", handler: echo("own") } } },
];
const handle = router(ROUTES, headerAuthenticate);

async function call(path: string, init: RequestInit & { as?: string; session?: string } = {}) {
  const headers = new Headers(init.headers);
  if (init.as) headers.set("Cad-Test-Account", init.as);
  if (init.session) headers.set("Cad-Test-Session", init.session);
  return handle(new Request(`https://cad.fun${path}`, { ...init, headers }), env, createExecutionContext());
}

async function refusal(answer: Response, status: number, error: string) {
  expect(answer.status).toBe(status);
  expect(answer.headers.get("Content-Type")).toMatch(/^application\/json/);
  const body = await answer.json<{ error: string; hint: string }>();
  expect(body.error).toBe(error);
  expect(body.hint).toMatch(/\S/);
  return body;
}

describe("the router", () => {
  it("routes by path, decoding a rest parameter's segments and taking as few as let the rest match", async () => {
    expect(await (await call("/v1/open")).json()).toMatchObject({ route: "open", params: {} });
    const file = await (await call("/v1/files/parts/br%C3%BCcke%20a.step", { as: "a1" })).json();
    expect(file).toMatchObject({ route: "file", params: { name: "parts/brücke a.step" } });
    const content = await (await call("/v1/files/parts/a.step/content", { as: "a1" })).json();
    expect(content).toMatchObject({ route: "content", params: { name: "parts/a.step" } });
    // A one-segment parameter takes one segment only.
    await refusal(await call("/v1/builds/a/b", { as: "a1" }), 404, "not_found");
  });

  it("answers 404 for a path no route has, an empty parameter among them", async () => {
    for (const path of ["/nothing", "/v1", "/v1/open/more", "/v1/files/", "/v1/files//a.step", "/v1/builds/"]) {
      await refusal(await call(path, { as: "a1" }), 404, "not_found");
    }
  });

  it("answers 405 with Allow for a method the route has not, and HEAD wherever GET is", async () => {
    const answer = await call("/v1/files/a.step", { method: "POST", as: "a1" });
    await refusal(answer, 405, "method_not_allowed");
    expect(answer.headers.get("Allow")).toBe("GET, PUT, DELETE, HEAD");
    await refusal(await call("/v1/open", { method: "OPTIONS" }), 405, "method_not_allowed");
    const head = await call("/v1/open", { method: "HEAD" });
    expect(head.status).toBe(200);
    expect(await head.text()).toBe("");
  });

  it("refuses a path segment that is no percent-encoded UTF-8", async () => {
    await refusal(await call("/v1/files/%E0%A4%A.step", { as: "a1" }), 400, "bad_request");
  });

  it("asks who calls only where a route needs an account: 401 for no one, 403 without the route's scope", async () => {
    expect((await call("/v1/open")).status).toBe(200);
    const unsigned = await call("/v1/account");
    await refusal(unsigned, 401, "unauthorized");
    expect(unsigned.headers.get("WWW-Authenticate")).toBe("Bearer");
    expect(await (await call("/v1/account", { as: "a1 cad:read" })).json())
      .toMatchObject({ caller: { account: "a1", scopes: ["cad:read"], via: "bearer" } });
    expect((await call("/v1/files/a.step", { as: "a1 cad:read" })).status).toBe(200);
    await refusal(await call("/v1/files/a.step", { method: "PUT", as: "a1 cad:read" }), 403, "forbidden");
    expect((await call("/v1/files/a.step", { method: "PUT", as: "a1 cad:build" })).status).toBe(200);
    // The route's existence and its methods are said before anyone is asked for.
    await refusal(await call("/v1/files/a.step", { method: "POST" }), 405, "method_not_allowed");
  });

  it("lets the browser's session read only a route that takes the cookie, and change only on a route that takes a session, which takes nothing else", async () => {
    expect(await (await call("/v1/account", { session: "a1" })).json())
      .toMatchObject({ route: "account", caller: { account: "a1", via: "cookie" } });
    await refusal(await call("/v1/files/a.step", { session: "a1" }), 401, "unauthorized");
    await refusal(await call("/v1/files/a.step", { method: "PUT", session: "a1" }), 401, "unauthorized");
    expect(await (await call("/v1/own", { method: "POST", session: "a1" })).json())
      .toMatchObject({ route: "own", caller: { account: "a1", via: "cookie" } });
    await refusal(await call("/v1/own", { as: "a1" }), 403, "forbidden");
    await refusal(await call("/v1/own", { method: "POST" }), 401, "unauthorized");
  });

  it("answers a public route's own question of who calls as it takes a caller, asking once a request", async () => {
    let asked = 0;
    const counting: Authenticate = async (request, bindings) => {
      asked += 1;
      return headerAuthenticate(request, bindings);
    };
    const whoCalls: Handler = async ({ who }) => {
      const first = await who();
      await who();
      return Response.json({ via: first?.via ?? null });
    };
    const own = router([
      { path: "/v1/asks", methods: { GET: { access: "public", handler: whoCalls }, DELETE: { access: "public", handler: whoCalls } } },
      { path: "/v1/reads", methods: { GET: { access: "public", cookie: true, handler: whoCalls } } },
    ], counting);
    const via = async (path: string, method: string, header: [string, string]) => {
      const answer = await own(new Request(`https://cad.fun${path}`, { method, headers: [header] }), env, createExecutionContext());
      return (await answer.json<{ via: string | null }>()).via;
    };
    expect(await via("/v1/asks", "DELETE", ["Cad-Test-Account", "a1"])).toBe("bearer");
    expect(asked).toBe(1);
    expect(await via("/v1/asks", "GET", ["Cad-Test-Session", "a1"])).toBeNull();
    expect(await via("/v1/asks", "DELETE", ["Cad-Test-Session", "a1"])).toBeNull();
    expect(await via("/v1/reads", "GET", ["Cad-Test-Session", "a1"])).toBe("cookie");
  });

  it("marks every answer, a handler's and a refusal, never indexed and kept by no cache unless it says so", async () => {
    const own = router([{ path: "/cached", methods: { GET: { access: "public",
      handler: () => new Response("x", { headers: { "Cache-Control": "public, max-age=60" } }) } } }]);
    const cached = await own(new Request("https://cad.fun/cached"), env, createExecutionContext());
    expect(cached.headers.get("Cache-Control")).toBe("public, max-age=60");
    for (const answer of [cached, await call("/v1/open"), await call("/nothing"), await call("/v1/account")]) {
      expect(answer.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
      expect(answer.headers.has("Access-Control-Allow-Origin")).toBe(false);
    }
    expect((await call("/v1/open")).headers.get("Cache-Control")).toBe("no-store");
  });

  it("says each refusal with its word's one status", () => {
    expect(REFUSALS).toMatchObject({ bad_request: 400, unauthorized: 401, forbidden: 403, quota_exceeded: 403,
      not_found: 404, method_not_allowed: 405, conflict: 409, missing_packs: 409, gone: 410, length_required: 411,
      too_large: 413, rate_limited: 429, busy: 429 });
  });
});

describe("the Worker", () => {
  it("answers its own address with the landing page the deploy built, and 404 where it has no route, asking no one", async () => {
    // No landing page is built into the tests' Worker (site.test.ts serves one).
    const home = await exports.default.fetch("https://cad.fun/", { redirect: "manual" });
    await refusal(home, 404, "not_found");
    expect(home.headers.get("X-Robots-Tag")).toBe("noindex, nofollow");
    for (const path of ["/nothing", "/v1/nothing", "/oauth/nothing", "/p/AAAAAAAAAAAAAAAAAAAAAA.zip",
                        "/v1/shares/AAAAAAAAAAAAAAAAAAAAAA"]) {
      await refusal(await exports.default.fetch(`https://cad.fun${path}`), 404, "not_found");
    }
    // A page no share or document is at is the page that says so.
    const page = await exports.default.fetch("https://cad.fun/p/AAAAAAAAAAAAAAAAAAAAAA");
    expect([page.status, page.headers.get("Content-Type")]).toEqual([404, "text/html; charset=utf-8"]);
    // An account's routes ask who calls, and no one is signed in.
    await refusal(await exports.default.fetch("https://cad.fun/v1/files"), 401, "unauthorized");
    await refusal(await exports.default.fetch("https://cad.fun/v1/account"), 401, "unauthorized");
  });

  it("gives a path of one segment to the earlier share service's pages only where no route of its own takes it", async () => {
    expect(WORKER_ROUTES.at(-1)).toBe(LEGACY_ROUTES.at(-1));
    const fetched = (path: string, init: RequestInit = {}) =>
      exports.default.fetch(`https://cad.fun${path}`, { redirect: "manual", ...init });
    expect((await fetched("/signin")).status).toBe(200);
    for (const path of ["/device", "/account"]) {
      const answer = await fetched(path);
      expect(answer.status, path).toBe(302);
      expect(answer.headers.get("Location"), path).toMatch(/^\/signin\?next=/);
    }
    // A route of its own that takes no GET answers 405, where the earlier pages would answer 404.
    await refusal(await fetched("/signout"), 405, "method_not_allowed");
    expect((await fetched("/.well-known/oauth-authorization-server")).status).toBe(200);
    // Every other path of one segment is the earlier service's: a share's id, its zip, or nothing.
    for (const path of ["/AAAAAAAAAAAAAAAAAAAAAA", "/AAAAAAAAAAAAAAAAAAAAAA.zip", "/signins"]) {
      await refusal(await fetched(path), 404, "not_found");
    }
    await refusal(await fetched("/AAAAAAAAAAAAAAAAAAAAAA", { method: "POST" }), 405, "method_not_allowed");
  });

  it("binds every resource the service uses", () => {
    for (const name of ["ASSETS", "ACCOUNT", "BUILDER", "DB", "OAUTH_KV", "FILES", "SHARES", "MAIL",
                        "LIMIT_ACCOUNT", "LIMIT_BUILDS", "LIMIT_SIGNIN", "LIMIT_PUBLIC"]) {
      expect(env[name as keyof typeof env], name).toBeTruthy();
    }
  });
});
