/**
 * The viewer's pages: the built client's `index.html` (`ASSETS`), which opens what its address names. `/home` is the
 * home of the account the browser is signed in to, its documents, and `/d/<id>` one of them, each read with its
 * session (a browser signed in to none is sent to sign in first, and back); `/s/<id>` a share, for anyone; the earlier share service's `/<id>` (`legacy/share.ts`)
 * the same page under that service's policy. The build's asset URLs are relative (`./assets/...`): a page two
 * segments deep is given `<base href="/">`, so they resolve from the root as they do from `/<id>`. Each page runs under
 * one content security policy: the viewer fetches from its own origin only, each inline script of the HTML allowed by
 * its hash, never by 'unsafe-inline'. Whose the document is, and whether the share is there, the page's own reads
 * say (`/v1/documents/<id>/manifest`, `/v1/shares/<id>`): the page answers the same for every id of its form.
 */

import type { Env } from "../env";
import { refuse } from "../http";
import type { Context } from "../worker";
import { redirect } from "./page";

/** A document's or share's id: 22 base64url characters. */
const ID = /^[A-Za-z0-9_-]{22}$/;
const UTF8 = new TextEncoder();

// The page's policy. 'wasm-unsafe-eval': the viewer's mesh decoders and view core compile WebAssembly.
const CSP: Record<string, string[]> = {
  "default-src": ["'self'"],
  "script-src": ["'self'", "'wasm-unsafe-eval'"],
  "style-src": ["'self'", "'unsafe-inline'"],
  "img-src": ["'self'", "data:", "blob:"],
  "font-src": ["'self'", "data:"],
  "connect-src": ["'self'", "data:", "blob:"],
  "worker-src": ["'self'", "blob:"],
  "frame-ancestors": ["'none'"],
  "base-uri": ["'none'"],
  "form-action": ["'none'"],
};

/** The security headers of an HTML answer, its inline scripts allowed by their hashes; `base` where the page sets
 * its own base (`<base href="/">`), which the policy then allows, and no other. */
export async function pageHeaders(html: string, { base = false } = {}): Promise<Record<string, string>> {
  const policy = structuredClone(CSP);
  if (base) policy["base-uri"] = ["'self'"];
  for (const [, attributes, text] of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
    if (/\bsrc\s*=/i.test(attributes) || text.length === 0) continue;
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", UTF8.encode(text)));
    policy["script-src"].push(`'sha256-${btoa(String.fromCharCode(...digest))}'`);
  }
  return {
    "Content-Security-Policy": Object.entries(policy).map(([name, values]) => `${name} ${values.join(" ")}`).join("; "),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
  };
}

/** The mark of the home's page, which the client reads to know it is the home (an engine serves its page at any path
 * of one segment, `/home` among them). */
export const HOME_MARK = '<meta name="cad-page" content="home">';

/** The viewer's `index.html`, under the page's policy; with `base`, its `<base href="/">` first in its head, and with
 * `home` the home's mark after it. */
export async function viewerPage(request: Request, env: Env, { base = false, home = false } = {}): Promise<Response> {
  const index = await env.ASSETS.fetch(new Request(new URL("/index.html", request.url), { method: "GET" }));
  if (!index.ok) return refuse("not_found", "The viewer is not deployed with this service.");
  let html = await index.text();
  if (base) {
    const head = /<head\b[^>]*>/i.exec(html);
    if (!head) return refuse("not_found", "The viewer deployed with this service has no head to its page.");
    html = `${html.slice(0, head.index + head[0].length)}<base href="/">${home ? HOME_MARK : ""}${html.slice(head.index + head[0].length)}`;
  }
  const headers = new Headers(index.headers);
  headers.delete("Content-Length");
  headers.delete("ETag");
  headers.set("Content-Type", "text/html; charset=utf-8");
  headers.set("Cache-Control", "no-cache");
  for (const [name, value] of Object.entries(await pageHeaders(html, { base }))) headers.set(name, value);
  return new Response(html, { status: index.status, headers });
}

/** `GET /d/<id>`: the viewer on a document of the account the browser is signed in to; a browser signed in to none
 * goes to sign in, and comes back here. */
export async function documentPage(context: Context): Promise<Response> {
  const { id } = context.params;
  if (!ID.test(id)) return refuse("not_found", `Nothing is at /d/${id}.`);
  const caller = await context.who();
  if (caller?.via !== "cookie") return redirect(`/signin?next=${encodeURIComponent(`/d/${id}`)}`);
  return viewerPage(context.request, context.env, { base: true });
}

/** `GET /home`: the viewer's home over the account the browser is signed in to (its documents, the last changed first,
 * `GET /v1/documents`); a browser signed in to none goes to sign in, and comes back here. */
export async function homePage(context: Context): Promise<Response> {
  const caller = await context.who();
  if (caller?.via !== "cookie") return redirect("/signin?next=%2Fhome");
  return viewerPage(context.request, context.env, { base: true, home: true });
}

/** `GET /s/<id>`: the viewer on a share, for anyone. */
export function sharePage(context: Context): Promise<Response> {
  return viewerPage(context.request, context.env, { base: true });
}
