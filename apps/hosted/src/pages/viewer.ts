/**
 * The viewer's pages: the built client's `index.html` (`ASSETS`), which opens what its address names. `/home` is the
 * home of the account the browser is signed in to, its documents, and `/d/<id>` one of them, each read with its
 * session (a browser signed in to none is sent to sign in first, and back); `/p/<id>` a share, for anyone; the earlier share service's `/<id>` (`legacy/share.ts`)
 * the same page under that service's policy. The build's asset URLs are relative (`./assets/...`): a page two
 * segments deep is given `<base href="/">`, so they resolve from the root as they do from `/<id>`, and the service's
 * own pages are marked as what they are (`pageMark`), which the client reads to know them. Each page runs under
 * one content security policy: the viewer fetches from its own origin only, each inline script of the HTML allowed by
 * its hash, never by 'unsafe-inline'. Whose the document is, and whether the share is there, the page's own reads
 * say (`/v1/documents/<id>/manifest`, `/v1/shares/<id>`): the page answers the same for every id of its form, but for
 * a share that is down (`src/abuse.ts`), whose page is `410`, and the link to report it, which every page of a share
 * carries (`/report?share=<its path>`), the earlier service's among them.
 */

import { shareDown } from "../abuse";
import type { Env } from "../env";
import { refuse } from "../http";
import type { Context } from "../worker";
import { escape, html, page, redirect } from "./page";
import { connectGuide } from "./site";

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
    // A script of another type is data the page reads, never run: the policy has nothing to allow.
    if (/\bsrc\s*=/i.test(attributes) || /\btype\s*=\s*["']?application\/json/i.test(attributes) || text.length === 0) continue;
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", UTF8.encode(text)));
    policy["script-src"].push(`'sha256-${btoa(String.fromCharCode(...digest))}'`);
  }
  return {
    "Content-Security-Policy": Object.entries(policy).map(([name, values]) => `${name} ${values.join(" ")}`).join("; "),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
  };
}

// Where the report link stands, in the viewer's own colours (its palette's variables, light or dark as the viewer is):
// at the view's bottom-right corner, which nothing of the viewer holds where the window is wide enough to keep it clear
// of Quick Edit's bar (at most 560px, centred); in a narrower window, whose bottom is Quick Edit's, at the view's
// top-right under the navbar (40px, a phone's 48px), the view's corner control lowered clear of it by the viewer's
// own variable for a host's control there (`--cad-viewport-corner-top`). Under the viewer's dialogs and its phone's
// sheet, which come after it in the page.
const REPORT_STYLE = ".cad-report{position:fixed;right:8px;bottom:8px;z-index:1;font:12px/20px system-ui,sans-serif;"
  + "padding:0 8px;border:1px solid var(--border,#e4e4e7);border-radius:6px;background:var(--card,#fff);"
  + "color:var(--muted-foreground,#71717a);text-decoration:none}"
  + ".cad-report:hover{color:var(--foreground,#09090b)}"
  + ".cad-report:focus-visible{outline:2px solid var(--ring,#3b82f6);outline-offset:2px}"
  + "@media (max-width:719.98px){:root{--cad-viewport-corner-top:30px}.cad-report{bottom:auto;top:48px}}"
  + "@media (max-width:599.98px){.cad-report{top:56px}}";

/** The link to report what a page shows, `reported` its path (`/p/<id>`, `/<id>`): over the viewer, in a corner of the
 * view nothing else holds (`REPORT_STYLE`), styled by an inline stylesheet (the page's policy takes inline styles). */
export function reportLink(reported: string): string {
  return `<style>${REPORT_STYLE}</style><a class="cad-report" href="/report?share=${escape(encodeURIComponent(reported))}" `
    + 'rel="nofollow">Report</a>';
}

/** The page of a share that is down: `410`, saying no more than that. */
export function sharePageGone(): Response {
  return page("Not available", html`<h1>This share is no longer available</h1>
<p class="muted"><a href="/acceptable-use">Acceptable use and reporting</a></p>`, { status: 410 });
}

/** What a page of the service is: its home, a document of the account's, or a share. */
export type PageKind = "home" | "document" | "share";

/** The mark of a page of the service, written in its head, which the client reads to know what the page is: the home
 * (an engine serves its own page at any path of one segment, `/home` among them), a document (`/d/<id>`) or a share
 * (`/p/<id>`, the path at which an engine serves its own page of a document too). The mark tells them apart, never
 * the address or the form of an id. */
export function pageMark(kind: PageKind): string {
  return `<meta name="cad-page" content="${kind}">`;
}

/** The home's mark. */
export const HOME_MARK = pageMark("home");

/** Where the home's page carries the guide to connecting an agent (`connectGuide`), as JSON the client reads: what its
 * home shows while the account has no document. */
export const CONNECT_ID = "cad-connect";

/** The viewer's `index.html`, under the page's policy; with `base`, its `<base href="/">` first in its head, and with
 * `kind` that page's mark after it (`pageMark`), the home's with the guide to connecting an agent where the deploy
 * built one; with `report`, the link to report the share at that path last in its body. */
export async function viewerPage(request: Request, env: Env,
  { base = false, kind, report }: { base?: boolean; kind?: PageKind; report?: string } = {}): Promise<Response> {
  const index = await env.ASSETS.fetch(new Request(new URL("/index.html", request.url), { method: "GET" }));
  if (!index.ok) return refuse("not_found", "The viewer is not deployed with this service.");
  let html = await index.text();
  if (base) {
    const head = /<head\b[^>]*>/i.exec(html);
    if (!head) return refuse("not_found", "The viewer deployed with this service has no head to its page.");
    // JSON in a script that is data: no `<` of it can end the script.
    const guide = kind === "home" ? (await connectGuide(request, env))?.replace(/</g, "\\u003c") : null;
    html = `${html.slice(0, head.index + head[0].length)}<base href="/">${kind ? pageMark(kind) : ""}`
      + (guide ? `<script type="application/json" id="${CONNECT_ID}">${guide}</script>` : "")
      + html.slice(head.index + head[0].length);
  }
  if (report !== undefined) {
    const end = html.search(/<\/body\s*>/i);
    html = end === -1 ? html + reportLink(report) : `${html.slice(0, end)}${reportLink(report)}${html.slice(end)}`;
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
  return viewerPage(context.request, context.env, { base: true, kind: "document" });
}

/** `GET /home`: the viewer's home over the account the browser is signed in to (its documents, the last changed first,
 * `GET /v1/documents`); a browser signed in to none goes to sign in, and comes back here. */
export async function homePage(context: Context): Promise<Response> {
  const caller = await context.who();
  if (caller?.via !== "cookie") return redirect("/signin?next=%2Fhome");
  return viewerPage(context.request, context.env, { base: true, kind: "home" });
}

/** `GET /p/<id>`: the viewer on a share, for anyone, with the link to report it; `410` for a share that is down. */
export async function sharePage(context: Context): Promise<Response> {
  const id = context.params.file;
  if (await shareDown(context.env, id)) return sharePageGone();
  return viewerPage(context.request, context.env, { base: true, kind: "share", report: `/p/${id}` });
}
