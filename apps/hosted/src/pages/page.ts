/** The service's own pages: plain server-rendered HTML, no script, every value escaped where it is written. */

import { ABUSE_ADDRESS } from "../abuse";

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

const STYLE = `body{font:16px/1.5 system-ui,sans-serif;max-width:34rem;margin:3rem auto;padding:0 1rem;color:#1d1d1f}
h1{font-size:1.4rem}code,.code{font-family:ui-monospace,monospace}.code{font-size:1.6rem;letter-spacing:.15em}
form{margin:1rem 0}input,select,button{font:inherit;padding:.35rem .6rem}button{cursor:pointer}
.refusal{color:#b00020}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:.25rem .5rem .25rem 0}
.muted{color:#6e6e73}textarea{font:inherit;width:100%;box-sizing:border-box}footer{margin-top:2rem;font-size:.9rem}`;

/** The foot of the sign-in, account and report pages: the rules of what may be shared, and where abuse is reported. */
export const FOOTER = html`<footer class="muted"><a href="/acceptable-use">Acceptable use and reporting</a> · Report abuse: <a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a></footer>`;

export interface PageOptions {
  status?: number;
  headers?: HeadersInit;
  /** Whether the page's forms may lead elsewhere: the consent page's answer leads to the app that asked. */
  formsLeave?: boolean;
}

/** A whole page: never framed, never cached, sending no referrer to another site (a page's address can hold a code).
 * Its referrer policy is `same-origin`, not `no-referrer`: a browser sends `Origin: null` with a form posted from a
 * `no-referrer` page, and the session answers a change only where `Origin` is the service's own (`signedIn`). */
export function page(title: string, body: Html, options: PageOptions = {}): Response {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "text/html; charset=utf-8");
  headers.set("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; "
    + `base-uri 'none'${options.formsLeave ? "" : "; form-action 'self'"}`);
  headers.set("X-Frame-Options", "DENY");
  headers.set("Referrer-Policy", "same-origin");
  headers.set("Cache-Control", "no-store");
  const document = html`<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>${title} · cad.fun</title><style>${new Html(STYLE)}</style>
<body>${body}</body></html>`;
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
