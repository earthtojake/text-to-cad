/** The service's own pages: plain server-rendered HTML, no script, every value escaped where it is written. */

import { ABUSE_ADDRESS } from "../abuse";
import { cadFunLogo } from "./logo";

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

/** The project's links, as the docs site gives them (apps/docs/src/lib/github.ts; site.test.mjs holds them to it). */
export const GITHUB_URL = "https://github.com/earthtojake/text-to-cad";
export const DISCORD_URL = "https://discord.gg/5FGB9DwJYU";
/** Where signing up starts: the sign-in page, which makes an account on a first sign-in, then the dashboard. */
export const GET_STARTED = "/signin?next=%2Fhome";

// The docs site's colours (apps/docs/src/app/globals.css's `:root` and `.dark`, held to them by site.test.mjs),
// light or dark as the system is, and its type: the pages read as the landing page does.
const LIGHT = "--background:oklch(1 0 0);--foreground:oklch(0.145 0 0);--card:oklch(1 0 0);--brand:#2c7197;"
  + "--primary:#2c7197;--primary-hover:#24658a;--primary-foreground:#f5fbff;--muted:oklch(0.97 0 0);"
  + "--muted-foreground:oklch(0.556 0 0);--destructive:oklch(0.577 0.245 27.325);--border:oklch(0.922 0 0);"
  + "--input:oklch(0.922 0 0);--ring:#2c7197";
const DARK = "--background:oklch(0.28 0 0);--foreground:oklch(0.985 0 0);--card:oklch(0.31 0 0);--brand:#62b7ec;"
  + "--primary:#30779d;--primary-hover:#2c7197;--primary-foreground:#f5fbff;--muted:oklch(0.34 0 0);"
  + "--muted-foreground:oklch(0.75 0 0);--destructive:oklch(0.704 0.191 22.216);--border:oklch(1 0 0 / 10%);"
  + "--input:oklch(1 0 0 / 15%);--ring:#94d9fa";

// The header and footer, then a page's own text: headings, lists and tables of a long document, and forms.
const STYLE = `:root{color-scheme:light;${LIGHT}}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;${DARK}}}
*,::before,::after{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;flex-direction:column;background:var(--background);color:var(--foreground);
font:16px/1.6 ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased;-webkit-text-size-adjust:100%}
.site-header :focus-visible,.site-footer :focus-visible,.site-text :focus-visible{outline:2px solid var(--ring);
outline-offset:2px}
.cadfun-logo{font-weight:700;letter-spacing:-.04em;white-space:nowrap}.cadfun-logo-dot{color:var(--brand)}
.site-header{position:sticky;top:0;z-index:40;height:3.5rem;flex:none;border-bottom:1px solid var(--border);
background:var(--background)}
.site-bar,.site-footer nav{display:flex;align-items:center;max-width:1200px;margin:0 auto;padding:0 1rem}
.site-bar{height:100%;gap:.75rem}
.site-home{font-size:1.2rem;color:var(--foreground);text-decoration:none;border-radius:.375rem}
.site-nav{margin-left:auto;display:flex;align-items:center;gap:.25rem}
.site-nav a{display:inline-flex;align-items:center;justify-content:center;height:2rem;border-radius:.5rem;
font-size:.875rem;font-weight:500;color:var(--muted-foreground);text-decoration:none;white-space:nowrap}
.site-nav a:hover{background:var(--muted);color:var(--foreground)}
.site-nav .site-icon{width:2rem}.site-icon svg{width:1rem;height:1rem;fill:currentColor}
.site-nav .site-link{padding:0 .625rem}
.site-nav .site-action{margin-left:.25rem;padding:0 .75rem;background:var(--primary);color:var(--primary-foreground)}
.site-nav .site-action:hover{background:var(--primary-hover);color:var(--primary-foreground)}
.site-main{flex:1 0 auto;width:100%;max-width:46rem;margin:0 auto;padding:2.5rem 1rem 4rem;overflow-wrap:break-word}
.site-main.site-wide{max-width:none;padding:0}
.site-footer{flex:none;border-top:1px solid var(--border);padding:1.5rem 0}
.site-footer nav{flex-wrap:wrap;gap:.5rem 1.25rem;font-size:.8125rem}
.site-footer a{color:var(--muted-foreground);text-decoration:none}.site-footer a:hover{color:var(--foreground)}
@media (min-width:640px){.site-bar,.site-footer nav{padding:0 1.5rem}.site-footer nav{justify-content:flex-end}}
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
.site-text :not(pre)>code{font-size:.86em;background:var(--muted);border-radius:.375rem;padding:.1em .3em}
.site-text pre{overflow-x:auto;background:var(--muted);border:1px solid var(--border);border-radius:.75rem;padding:.75rem 1rem;
font-size:.8125rem}
.site-text table{display:block;max-width:100%;overflow-x:auto;border-collapse:collapse;font-size:.9rem}
.site-text td,.site-text th{text-align:left;vertical-align:top;padding:.5rem 1rem .5rem 0;border-bottom:1px solid var(--border)}
.site-text th{font-weight:600}.site-text hr{border:0;border-top:1px solid var(--border);margin:2rem 0}
.code{font-size:1.6rem;letter-spacing:.15em}
.site-text form{margin:1rem 0;display:flex;flex-wrap:wrap;align-items:center;gap:.5rem}.site-text td form{margin:0}
.site-text label{display:inline-flex;flex-wrap:wrap;align-items:center;gap:.5rem}
.site-text :is(input,select,button){font:inherit;font-size:.9375rem;color:var(--foreground)}
.site-text :is(input:not([type=checkbox],[type=radio],[type=hidden]),select){height:2.25rem;max-width:100%;
padding:0 .75rem;border:1px solid var(--input);border-radius:.5rem;background:var(--background)}
.site-text :is(button,p>a:only-child[href^="/signin/"]){display:inline-flex;align-items:center;height:2.25rem;
padding:0 .875rem;border:1px solid var(--border);border-radius:.5rem;background:var(--background);font-size:.875rem;
font-weight:500;cursor:pointer;text-decoration:none}
.site-text :is(button,p>a:only-child[href^="/signin/"]):hover{background:var(--muted)}
.site-text textarea{font:inherit;width:100%;padding:.5rem .75rem;border:1px solid var(--input);border-radius:.5rem;
background:var(--background);color:var(--foreground)}.site-text>footer{margin-top:2rem;font-size:.9rem}
.refusal{color:var(--destructive)}.muted{color:var(--muted-foreground)}`;

const GITHUB_MARK = "M12 .3a12 12 0 0 0-3.8 23.4c.6.1.8-.3.8-.6v-2c-3.3.7-4-1.6-4-1.6-.5-1.3-1.2-1.6-1.2-1.6-1-.7.1-.7.1-.7 "
  + "1.1.1 1.7 1.2 1.7 1.2 1 1.7 2.6 1.2 3.3.9.1-.7.4-1.2.7-1.5-2.7-.3-5.5-1.3-5.5-5.9 0-1.3.5-2.4 1.2-3.2-.1-.3-.5-1.6.1-3.2 "
  + "0 0 1-.3 3.3 1.2a11.2 11.2 0 0 1 6 0C17 4.7 18 5 18 5c.7 1.6.3 2.9.1 3.2.8.8 1.2 1.9 1.2 3.2 0 4.6-2.8 5.6-5.5 5.9.4.4.8 "
  + "1.1.8 2.2v3.3c0 .3.2.7.8.6A12 12 0 0 0 12 .3Z";
const DISCORD_MARK = "M20.32 4.37a19.8 19.8 0 0 0-4.89-1.51.07.07 0 0 0-.07.03c-.21.38-.44.86-.61 1.25a18.27 18.27 0 0 0-5.49 0 "
  + "12.64 12.64 0 0 0-.62-1.25.08.08 0 0 0-.07-.03 19.74 19.74 0 0 0-4.89 1.51.07.07 0 0 0-.03.03C.53 9.05-.32 13.58.1 18.06a.08.08 "
  + "0 0 0 .03.06 19.9 19.9 0 0 0 5.99 3.03.08.08 0 0 0 .08-.03c.46-.63.87-1.3 1.23-1.99a.08.08 0 0 0-.04-.11 13.1 13.1 0 0 1-1.87-.89"
  + ".08.08 0 0 1-.01-.13c.13-.09.25-.19.37-.29a.07.07 0 0 1 .08-.01c3.93 1.79 8.18 1.79 12.06 0a.07.07 0 0 1 .08.01c.12.1.25.2.37.29a"
  + ".08.08 0 0 1-.01.13 12.3 12.3 0 0 1-1.87.89.08.08 0 0 0-.04.11c.36.7.77 1.36 1.23 1.99a.08.08 0 0 0 .08.03 19.84 19.84 0 0 0 6-3.03"
  + ".08.08 0 0 0 .03-.05c.5-5.18-.84-9.67-3.55-13.66a.06.06 0 0 0-.02-.04ZM8.02 15.33c-1.18 0-2.16-1.09-2.16-2.42s.96-2.42 "
  + "2.16-2.42c1.21 0 2.18 1.1 2.16 2.42 0 1.33-.96 2.42-2.16 2.42Zm7.98 0c-1.18 0-2.16-1.09-2.16-2.42s.96-2.42 2.16-2.42c1.21 0 "
  + "2.18 1.1 2.16 2.42 0 1.33-.95 2.42-2.16 2.42Z";

function mark(path: string): Html {
  return html`<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="${path}"/></svg>`;
}

/** Who the header speaks to: a page's own (none, the two links alone), a visitor (sign in, get started) or a
 * person signed in (their dashboard). */
export type Header = "plain" | "visitor" | "member";

function header(kind: Header): Html {
  const account = kind === "visitor"
    ? html`<a class="site-link" href="${GET_STARTED}">Sign in</a><a class="site-action" href="${GET_STARTED}">Get started</a>`
    : kind === "member" ? html`<a class="site-action" href="/home">Dashboard</a>` : "";
  return html`<header class="site-header"><div class="site-bar">
<a class="site-home" href="/" aria-label="cad.fun home">${new Html(cadFunLogo())}</a>
<nav class="site-nav" aria-label="cad.fun">
<a class="site-icon" href="${GITHUB_URL}" aria-label="GitHub">${mark(GITHUB_MARK)}</a>
<a class="site-icon" href="${DISCORD_URL}" aria-label="Discord">${mark(DISCORD_MARK)}</a>
${account}</nav></div></header>`;
}

const SITE_FOOTER = html`<footer class="site-footer"><nav aria-label="About cad.fun">
<a href="/terms">Terms</a><a href="/privacy">Privacy</a><a href="/acceptable-use">Acceptable use</a>
<a href="/install">Install</a><a href="${GITHUB_URL}">GitHub</a><a href="${DISCORD_URL}">Discord</a>
</nav></footer>`;

/** The foot of the sign-in, account and report pages: the rules of what may be shared, and where abuse is reported. */
export const FOOTER = html`<footer class="muted"><a href="/acceptable-use">Acceptable use and reporting</a> · Report abuse: <a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a></footer>`;

export interface PageOptions {
  status?: number;
  headers?: HeadersInit;
  /** Whether the page's forms may lead elsewhere: the consent page's answer leads to the app that asked. */
  formsLeave?: boolean;
  /** The header's links beside the logo; the page's own two by default. */
  header?: Header;
  /** A page drawn by the site's stylesheet, a file of the service's own (`/site/*.css`), which the page's policy
   * then allows, and its pictures, the service's own: its body spans the page, and is the stylesheet's to set. */
  stylesheet?: string;
  /** Its `Cache-Control`; `no-store` by default. */
  cache?: string;
}

/** A whole page: never framed, never cached, sending no referrer to another site (a page's address can hold a code).
 * Its referrer policy is `same-origin`, not `no-referrer`: a browser sends `Origin: null` with a form posted from a
 * `no-referrer` page, and the session answers a change only where `Origin` is the service's own (`signedIn`). Its
 * header has the logo, leading home, and the project's links; its footer the service's pages and the project's. */
export function page(title: string, body: Html, options: PageOptions = {}): Response {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "text/html; charset=utf-8");
  const style = options.stylesheet ? "style-src 'self' 'unsafe-inline'; img-src 'self'" : "style-src 'unsafe-inline'";
  headers.set("Content-Security-Policy", `default-src 'none'; ${style}; frame-ancestors 'none'; `
    + `base-uri 'none'${options.formsLeave ? "" : "; form-action 'self'"}`);
  headers.set("X-Frame-Options", "DENY");
  headers.set("Referrer-Policy", "same-origin");
  headers.set("X-Content-Type-Options", "nosniff");
  headers.set("Cache-Control", options.cache ?? "no-store");
  const frame = options.stylesheet ? "site-main site-wide" : "site-main site-text";
  const document = html`<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} · cad.fun</title><style>${new Html(STYLE)}</style>
${options.stylesheet ? html`<link rel="stylesheet" href="${options.stylesheet}">` : ""}
<body>${header(options.header ?? "plain")}
<main class="${frame}">${body}</main>
${SITE_FOOTER}</body></html>`;
  return new Response(document.text, { status: options.status ?? 200, headers });
}

/** A redirect to a path of the service, or another address, keeping `headers` (cookies among them). */
export function redirect(location: string, headers: HeadersInit = {}): Response {
  const answer = new Headers(headers);
  answer.set("Location", location);
  return new Response(null, { status: 302, headers: answer });
}

/** A page's `next`: a path of this service, `fallback` for anything else (another site, `//host`). */
export function nextPath(value: string | null | undefined, fallback = "/account"): string {
  return value && /^\/(?![/\\])/.test(value) && !/[\u0000-\u001f]/.test(value) ? value : fallback;
}
