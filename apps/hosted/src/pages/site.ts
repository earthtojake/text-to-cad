/**
 * The service's own front pages: `GET /`, the landing page, for a browser not signed in (one signed in goes to its
 * dashboard, `/home`); and `GET /install`, the install guide, for anyone. Each is HTML the deploy's build rendered
 * from the docs site's components (`build.mjs`, `site.mjs`) into the assets, `site/landing.html` and
 * `site/install.html`, shown here inside the service's header and footer as one of its pages, drawn by the
 * stylesheet the build made with them (`/site/cad-fun.<hash>.css`, which the fragment's first line names) and
 * loading the one script it made (`/site/cad-fun.<hash>.js`, its second), which the pages work without. The build
 * gives the MCP server's address and the command that signs a computer in as production's; the Worker gives its
 * own (`ours`), in the pages and in the guide they show, which the viewer's home shows too (`connectGuide`).
 */

import type { Env } from "../env";
import { refuse } from "../http";
import type { Context } from "../worker";
import { Html, page, redirect, type Header } from "./page";

/** The MCP server's address as the build writes it, which the Worker's own `MCP_ORIGIN` replaces. */
export const BUILT_MCP_ORIGIN = "https://mcp.cad.fun";
/** The sign-in command as the build writes it, cad's own remote named. */
export const BUILT_LOGIN = "cad login https://cad.fun";
/** A fragment's first two lines: the stylesheet it is drawn by, and the script it loads. */
const HEAD = /^<link rel="stylesheet" href="(\/site\/cad-fun\.[0-9a-f]{16}\.css)">\n<script src="(\/site\/cad-fun\.[0-9a-f]{16}\.js)" defer><\/script>\n/;

/** What the build wrote, the Worker's own: the MCP server's address, plain and as a link carries it in its query, and
 * the command that signs a computer in to this service: `cad login` alone where the service is cad's own remote,
 * else with its address. */
export function ours(built: string, env: Env): string {
  const [mcp, origin] = [new URL(env.MCP_ORIGIN).origin, new URL(env.ORIGIN).origin];
  const login = BUILT_LOGIN.endsWith(` ${origin}`) ? "cad login" : `cad login ${origin}`;
  return built.replaceAll(BUILT_LOGIN, login).replaceAll(BUILT_MCP_ORIGIN, mcp)
    .replaceAll(encodeURIComponent(BUILT_MCP_ORIGIN), encodeURIComponent(mcp));
}

/** The guide the front pages show (in `@cad/core/connect`'s shape, as the build wrote it), the Worker's own, as JSON; null
 * where the deploy built none, which the assets may answer with a page of theirs. */
export async function connectGuide(request: Request, env: Env): Promise<string | null> {
  const asset = await env.ASSETS.fetch(new Request(new URL("/site/connect.json", request.url), { method: "GET" }));
  if (!asset.ok || !/^application\/json\b/.test(asset.headers.get("Content-Type") ?? "")) {
    await asset.body?.cancel();
    return null;
  }
  return ours(await asset.text(), env);
}

/** A front page from its fragment in the assets, or null where the deploy built none. */
async function frontPage(request: Request, env: Env, name: string, title: string, header: Header): Promise<Response | null> {
  const asset = await env.ASSETS.fetch(new Request(new URL(`/site/${name}.html`, request.url), { method: "GET" }));
  if (!asset.ok) {
    await asset.body?.cancel();
    return null;
  }
  const fragment = await asset.text();
  const head = HEAD.exec(fragment);
  if (!head) return null;
  // The same address answers a browser signed in otherwise: no cache keeps one person's answer for another.
  return page(title, new Html(ours(fragment.slice(head[0].length), env)),
    { header, stylesheet: head[1], script: head[2], cache: "private, no-cache" });
}

/** `GET /`: the landing page; a browser signed in goes to its dashboard. */
export async function landingRoute(context: Context): Promise<Response> {
  if ((await context.who())?.via === "cookie") return redirect("/home");
  return await frontPage(context.request, context.env, "landing", "Design physical products with AI", "front")
    ?? refuse("not_found", "The landing page is not deployed with this service: https://www.texttocad.dev has the project.");
}

/** `GET /install`: the install guide, its header the visitor's or the person's signed in. */
export async function installRoute(context: Context): Promise<Response> {
  const member = (await context.who())?.via === "cookie";
  return await frontPage(context.request, context.env, "install", "Connect your agent", member ? "member" : "visitor")
    ?? refuse("not_found", "The install guide is not deployed with this service: https://www.texttocad.dev/docs/install has it.");
}
