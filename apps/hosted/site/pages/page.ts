/** The service's own pages: plain HTML the site's build writes (../../site.mjs), every value escaped where it is
 * written, and no script. */

import { siteMark } from "./logo";
import { DARK, LIGHT } from "./palette";

/** Where abuse is reported, and anything else about the service is asked. */
export const ABUSE_ADDRESS = "contact@cad.fun";

/** `text` safe inside HTML, an attribute's value among it. */
export function escape(text: string): string {
  return text.replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
}

/** HTML written by `html`: its values escaped, a nested `html` kept as it is. */
export class Html {
  constructor(readonly text: string) {}
  toString(): string {
    return this.text;
  }
}

/** A template of HTML whose values are escaped unless they are `Html`; an array is joined. */
export function html(strings: TemplateStringsArray, ...values: unknown[]): Html {
  let text = strings[0];
  values.forEach((value, index) => {
    text += written(value) + strings[index + 1];
  });
  return new Html(text);
}

function written(value: unknown): string {
  if (value instanceof Html) return value.text;
  if (Array.isArray(value)) return value.map(written).join("");
  if (value === null || value === undefined || value === false) return "";
  return escape(String(value));
}

/** The project's links, as the docs site gives them (apps/docs/src/lib/github.ts; render.test.mjs holds them to it). */
export const GITHUB_URL = "https://github.com/earthtojake/text-to-cad";
export const DISCORD_URL = "https://discord.gg/5FGB9DwJYU";
const MADE_BY_URL = "https://x.com/earthtojake";
/** Where a visitor signs in: the sign-in page, which makes an account on a first sign-in, then the home. */
export const SIGN_IN = "/signin?next=%2Fhome";
/** Where getting started starts: the homepage's agents, each with the one action that connects it. */
export const GET_STARTED = "/#connect";

// The header and footer, the site's own (apps/docs/src/components/site-header-client.tsx, site-footer.tsx), then a
// page's own text. The header's logo is the C mark and the name, top left and leading home; then the site's Shop and
// Docs, GitHub, and the account's links; a phone's row drops Get started, and for a member, whose Dashboard is the
// longer word, GitHub (`site-start`). Then the headings, lists and tables of a long document, and forms. Its colours
// are the project's one palette (./palette.ts, written from the viewer's), light or dark as the system is; its
// controls the viewer's: neutral, a field's edge the input's, the focus ring the brand's. A button is the site's
// outline one; `primary`, its filled one; `danger`, its destructive one; a link drawn as a button is `a.btn`; the
// focus ring is written after them all, so each kind wears it. A phone's fields are 16px, which its browser does not
// zoom in to.
export const STYLE = `:root{color-scheme:light;${LIGHT}}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;${DARK}}}
*,::before,::after{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;flex-direction:column;background:var(--background);color:var(--foreground);
font:16px/1.6 ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased;-webkit-text-size-adjust:100%}
::selection{background:var(--selection);color:var(--selection-foreground)}
.site-header :focus-visible,.site-footer :focus-visible,.site-text :focus-visible{outline:2px solid var(--ring);
outline-offset:2px}
.site-mark{display:block;width:auto;height:1.5rem}
.site-header{position:sticky;top:0;z-index:40;height:3.5rem;flex:none;border-bottom:1px solid var(--border);
background:var(--sidebar)}
.site-bar,.site-footer nav{display:flex;align-items:center;max-width:1200px;margin:0 auto;padding:0 1rem}
.site-bar{height:100%;gap:.75rem}
.site-home{flex:none;display:flex;align-items:center;gap:.5rem;font-size:1rem;font-weight:600;letter-spacing:-.025em;
color:var(--foreground);text-decoration:none;border-radius:calc(var(--radius) - 2px)}
.site-nav{margin-left:auto;display:flex;align-items:center;gap:.25rem}
.site-nav a{display:inline-flex;align-items:center;justify-content:center;height:2rem;border-radius:calc(var(--radius) - 2px);
font-size:.875rem;font-weight:500;color:var(--muted-foreground);text-decoration:none;white-space:nowrap}
.site-nav a:hover{background:var(--accent);color:var(--accent-foreground)}
.site-nav .site-icon{width:2rem}.site-icon svg{width:1rem;height:1rem;fill:currentColor}
.site-nav .site-link{padding:0 .625rem}
.site-nav .site-action{padding:0 .625rem;color:var(--foreground)}
.site-main{flex:1 0 auto;width:100%;max-width:46rem;margin:0 auto;padding:2.5rem 1rem 4rem;overflow-wrap:break-word}
.site-footer{flex:none;border-top:1px solid var(--border);padding:1.5rem 0}
.site-footer nav{flex-wrap:wrap;gap:.5rem 1.25rem;font-size:.75rem}
.site-footer a{color:var(--muted-foreground);text-decoration:none}
.site-footer a:hover{color:var(--foreground)}
@media (max-width:639.98px){.site-nav .site-start{display:none}}
@media (min-width:640px){.site-bar,.site-footer nav{padding:0 1.5rem}.site-footer nav{justify-content:flex-end}
.site-home{font-size:1.125rem}}
.site-text{font-size:.9375rem;line-height:1.75}
.site-text h1{font-size:1.75rem;line-height:1.25;letter-spacing:-.02em;font-weight:600;margin:0 0 1rem}
.site-text h2{font-size:1.25rem;line-height:1.4;letter-spacing:-.01em;font-weight:600;margin:2.25rem 0 .75rem;
padding-top:1.5rem;border-top:1px solid var(--border)}
.site-text h3{font-size:1.05rem;font-weight:600;margin:1.75rem 0 .5rem}.site-text h4{font-size:1rem;margin:1.5rem 0 .5rem}
.site-text p,.site-text ul,.site-text ol,.site-text table,.site-text blockquote,.site-text pre{margin:0 0 1rem}
.site-text ul,.site-text ol{padding-left:1.5rem}.site-text li{margin:.375rem 0}.site-text li::marker{color:var(--muted-foreground)}
.site-text li>ul,.site-text li>ol{margin:.375rem 0}
.site-text blockquote{border-left:2px solid var(--border);padding-left:1rem;color:var(--muted-foreground)}
.site-text a{font-weight:500;color:var(--foreground);text-decoration:underline;text-decoration-color:var(--border);
text-underline-offset:4px}.site-text a:hover{text-decoration-color:var(--foreground)}
.site-text code,.code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.site-text :not(pre)>code{font-size:.86em;background:var(--muted);border-radius:calc(var(--radius) - 2px);padding:.1em .3em}
.site-text pre{overflow-x:auto;background:var(--muted);border:1px solid var(--border);border-radius:var(--radius);
padding:.75rem 1rem;font-size:.8125rem}
.site-text table{display:block;max-width:100%;overflow-x:auto;border-collapse:collapse;font-size:.875rem}
.site-text td,.site-text th{text-align:left;vertical-align:top;padding:.5rem 1rem .5rem 0;border-bottom:1px solid var(--border)}
.site-text th{font-weight:500}.site-text hr{border:0;border-top:1px solid var(--border);margin:2rem 0}
.code{font-size:1.6rem;letter-spacing:.15em}
.site-text form{margin:1rem 0;display:flex;flex-wrap:wrap;align-items:center;gap:.5rem}.site-text td form{margin:0}
.site-text label{display:inline-flex;flex-wrap:wrap;align-items:center;gap:.5rem}
.site-text :is(input,select,button,textarea){font:inherit;font-size:.875rem;color:var(--foreground)}
.site-text :is(input:not([type=checkbox],[type=radio],[type=hidden]),select){height:2.25rem;max-width:100%;
padding:0 .75rem;border:1px solid var(--input);border-radius:calc(var(--radius) - 2px);background:var(--background);
box-shadow:0 1px 2px 0 rgb(0 0 0 / .05)}
.site-text :is(input,select,textarea):focus-visible{outline:none;border-color:var(--ring);
box-shadow:0 0 0 3px color-mix(in oklab,var(--ring) 50%,transparent)}
.site-text input:is([type=checkbox],[type=radio]){accent-color:var(--primary);margin:0;flex:none}
.site-text label:has(>input:is([type=checkbox],[type=radio])){flex-wrap:nowrap;align-items:baseline}
.site-text fieldset{min-width:0;margin:0 0 1rem;padding:.25rem 1rem;border:1px solid var(--border);border-radius:var(--radius)}
.site-text legend{padding:0 .375rem;font-weight:500}.site-text fieldset p{margin:.5rem 0}
.site-text :is(button,a.btn){display:inline-flex;align-items:center;justify-content:center;height:2.25rem;
padding:0 1rem;border:1px solid var(--border);border-radius:calc(var(--radius) - 2px);background:var(--background);
box-shadow:0 1px 2px 0 rgb(0 0 0 / .05);font-weight:500;white-space:nowrap;cursor:pointer;text-decoration:none}
.site-text :is(button,a.btn):hover{background:var(--accent);color:var(--accent-foreground)}
.site-text :is(button,a.btn).primary{border-color:transparent;background:var(--primary);color:var(--primary-foreground)}
.site-text :is(button,a.btn).primary:hover{background:color-mix(in oklab,var(--primary) 90%,transparent)}
.site-text :is(button,a.btn).danger{border-color:transparent;box-shadow:none;color:var(--destructive);
background:color-mix(in oklab,var(--destructive) 12%,transparent)}
.site-text :is(button,a.btn).danger:hover{background:color-mix(in oklab,var(--destructive) 22%,transparent)}
.site-text :is(button,a.btn):focus-visible{outline:none;border-color:var(--ring);
box-shadow:0 0 0 3px color-mix(in oklab,var(--ring) 50%,transparent)}
.site-text textarea{width:100%;padding:.5rem .75rem;border:1px solid var(--input);border-radius:calc(var(--radius) - 2px);
background:var(--background)}.site-text>footer{margin-top:2rem;font-size:.875rem}
.refusal{color:var(--destructive)}.muted{color:var(--muted-foreground)}
@media (max-width:639.98px){.site-text :is(input:not([type=checkbox],[type=radio]),select,textarea){font-size:1rem}}`;

/** GitHub's mark, as a path of a 24-unit square (`mark`). */
export const GITHUB_MARK = "M12 .3a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2c-3.3.7-4-1.6-4-1.6-.5-1.3-1.2-1.6-1.2-1.6-1-.7.1-.7.1-.7 "
  + "1.1.1 1.7 1.2 1.7 1.2 1 1.7 2.6 1.2 3.3.9.1-.7.4-1.2.7-1.5-2.7-.3-5.5-1.3-5.5-5.9 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.6.1-3.2 "
  + "0 0 1-.3 3.3 1.2a11.2 11.2 0 0 1 6 0C17 4.7 18 5 18 5c.7 1.6.3 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 "
  + "1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .3Z";
export function mark(path: string): Html {
  return html`<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="${path}"/></svg>`;
}

/** Who the header speaks to: a visitor (sign in, get started), a person signed in (their home), or whoever is on a
 * page of signing in itself, or one that does not know who reads it (`plain`: the site's links alone). */
export type Header = "visitor" | "member" | "plain";

export function header(kind: Header): Html {
  const account = kind === "member" ? html`<a class="site-action" href="/home">Dashboard</a>` : kind === "plain" ? ""
    : html`<a class="site-link" href="${SIGN_IN}">Sign in</a><a class="site-action site-start" href="${GET_STARTED}">Get started</a>`;
  return html`<header class="site-header"><div class="site-bar">
<a class="site-home" href="/" aria-label="text-to-cad home">${new Html(siteMark())}</a>
<nav class="site-nav" aria-label="text-to-cad">
<a class="site-link" href="/shop">Shop</a><a class="site-link" href="/docs">Docs</a>
<a class="site-icon${kind === "member" ? " site-start" : ""}" href="${GITHUB_URL}" aria-label="GitHub">${mark(GITHUB_MARK)}</a>
${account}</nav></div></header>`;
}

export const SITE_FOOTER = html`<footer class="site-footer"><nav aria-label="About text-to-cad">
<a href="/terms">Terms</a><a href="/privacy">Privacy</a><a href="/acceptable-use">Acceptable use</a>
<a href="/privacy-policy">Software privacy notice</a><a href="${GITHUB_URL}">GitHub</a><a href="${DISCORD_URL}">Discord</a>
<a href="${MADE_BY_URL}">Made by @earthtojake</a>
</nav></footer>`;

/** The foot of the acceptable use page: where abuse is reported (the rules of what may be shared are the site's
 * footer's Acceptable use). */
export const FOOTER = html`<footer class="muted">Report abuse: <a href="/report">the report form</a> or <a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a></footer>`;

export interface PageOptions {
  status?: number;
  headers?: HeadersInit;
  /** The header's account links; a visitor's by default. */
  header?: Header;
  /** Its `Cache-Control`; `no-store` by default. */
  cache?: string;
  /** More of the page's inline style, after the frame's. */
  style?: string;
}

/** The browser's icons for the service's pages: the site's own, the C. */
export const ICONS = new Html('<link rel="icon" href="/favicon.ico" type="image/x-icon">'
  + '<link rel="icon" href="/favicon.png" type="image/png"><link rel="apple-touch-icon" href="/favicon.png">');

/** A page's content security policy: nothing but its style and pictures of its own address, no script. `style` is
 * what its style may be: the one stylesheet in its head, by its hash (`'sha256-…'`: the site's build knows it, and
 * writes it here, ../../site.mjs), so no other style applies, not one written into the page nor a file's. */
export function policy(style: string): string {
  return `default-src 'none'; style-src ${style}; img-src 'self'; base-uri 'none'; form-action 'self'`;
}

/** The policy a page is rendered with, before the build names its stylesheet. */
export const POLICY = policy("'unsafe-inline'");

/** What a page's text is written between, so a proxy that rewrites the email addresses of the pages it passes (and
 * adds a script to show them, which no page of these allows) leaves them as they are written. */
export const ADDRESSES_KEPT: readonly [string, string] = ["<!--email_off-->", "<!--/email_off-->"];

/** A whole page: never framed, never cached, sending no referrer to another site (a page's address can hold a code).
 * Its referrer policy is `same-origin`, not `no-referrer`: a browser sends `Origin: null` with a form posted from a
 * `no-referrer` page, and the session answers a change only where `Origin` is the service's own (`signedIn`). Its
 * header and footer are the site's: the logo, leading home, the site's pages and the project's links. The page
 * carries its policy itself (a `<meta>`, which a file in a bucket keeps where an answer's header is CloudFront's to
 * give: template.yaml's SitePagesHeaders, the looser one the site's scripted pages need), all but framing, which only
 * a header forbids; the build then names the page's one stylesheet in it (`policy`). */
export function page(title: string, body: Html, options: PageOptions = {}): Response {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "text/html; charset=utf-8");
  headers.set("Content-Security-Policy", `${POLICY}; frame-ancestors 'none'`);
  headers.set("X-Frame-Options", "DENY");
  headers.set("Referrer-Policy", "same-origin");
  headers.set("X-Content-Type-Options", "nosniff");
  headers.set("Cache-Control", options.cache ?? "no-store");
  const document = html`<!doctype html>
<html lang="en"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${POLICY}"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} · cad.fun</title>${ICONS}<style>${new Html(STYLE + (options.style ?? ""))}</style>
<body>${header(options.header ?? "visitor")}
${new Html(ADDRESSES_KEPT[0])}<main class="site-main site-text">${body}</main>${new Html(ADDRESSES_KEPT[1])}
${SITE_FOOTER}</body></html>`;
  return new Response(document.text, { status: options.status ?? 200, headers });
}
