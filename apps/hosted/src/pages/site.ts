/**
 * The service's own front pages: `GET /`, the landing page, for a browser not signed in (one signed in goes to its
 * dashboard, `/home`); and `GET /install`, the install guide, for anyone. Each is HTML the deploy's build rendered
 * from the docs site's components (`build.mjs`, `site.mjs`) into the assets, `site/landing.html` and
 * `site/install.html`, shown here inside the service's header and footer as one of its pages, drawn by the
 * stylesheet the build made with them (`/site/cad-fun.<hash>.css`, which the fragment's first line names) and no
 * script. The fragments give the MCP server's address as production's; the Worker gives its own (staging's).
 */

import type { Env } from "../env";
import { refuse } from "../http";
import type { Context } from "../worker";
import { Html, page, redirect, type Header } from "./page";

/** The MCP server's address as the build writes it, which the Worker's own `MCP_ORIGIN` replaces. */
export const BUILT_MCP_ORIGIN = "https://mcp.cad.fun";
/** A fragment's first line: the stylesheet it is drawn by. */
const STYLESHEET = /^<link rel="stylesheet" href="(\/site\/cad-fun\.[0-9a-f]{16}\.css)">\n/;

/** A front page from its fragment in the assets, or null where the deploy built none. */
async function frontPage(request: Request, env: Env, name: string, title: string, header: Header): Promise<Response | null> {
  const asset = await env.ASSETS.fetch(new Request(new URL(`/site/${name}.html`, request.url), { method: "GET" }));
  if (!asset.ok) {
    await asset.body?.cancel();
    return null;
  }
  const fragment = await asset.text();
  const stylesheet = STYLESHEET.exec(fragment);
  if (!stylesheet) return null;
  const body = fragment.slice(stylesheet[0].length).replaceAll(BUILT_MCP_ORIGIN, new URL(env.MCP_ORIGIN).origin);
  // The same address answers a browser signed in otherwise: no cache keeps one person's answer for another.
  return page(title, new Html(body), { header, stylesheet: stylesheet[1], cache: "private, no-cache" });
}

/** `GET /`: the landing page; a browser signed in goes to its dashboard. */
export async function landingRoute(context: Context): Promise<Response> {
  if ((await context.who())?.via === "cookie") return redirect("/home");
  return await frontPage(context.request, context.env, "landing", "CAD your agent builds, in your browser", "visitor")
    ?? refuse("not_found", "The landing page is not deployed with this service: https://www.texttocad.dev has the project.");
}

/** `GET /install`: the install guide, its header the visitor's or the person's signed in. */
export async function installRoute(context: Context): Promise<Response> {
  const member = (await context.who())?.via === "cookie";
  return await frontPage(context.request, context.env, "install", "Connect your agent", member ? "member" : "visitor")
    ?? refuse("not_found", "The install guide is not deployed with this service: https://www.texttocad.dev/docs/install has it.");
}
