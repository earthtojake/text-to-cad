/**
 * `GET /terms` and `GET /privacy`: the Terms of Use and the Privacy Policy of cad.fun and of the site (the Privacy
 * Policy's Cookie Notice is a section of it), which the site's footer, the sign-in page and the sign-in providers'
 * consent screens link to. Each says first what it covers: the service and the website, not the open-source software
 * a person installs, whose own documents are the site's pages (`scope`, ../legal/facts.ts). Their text is `../legal/`'s,
 * filled in from its facts and rendered from Markdown when the site is built: plain pages, no script.
 */

import { dates } from "../legal/facts";
import { render } from "../legal/markdown";
import { privacy, PRIVACY_TITLE } from "../legal/privacy";
import { terms, TERMS_TITLE } from "../legal/terms";
import { html, page } from "./page";

/** A legal document as a page: its title, its head (when it applies), the other document, then its text. */
function document(title: string, head: string, other: { href: string; title: string }, markdown: string): Response {
  return page(title, html`<h1>${title}</h1>
<p class="muted">${head}</p>
<p class="muted">See also our <a href="${other.href}">${other.title}</a>.</p>
${render(markdown)}`);
}

export function termsPage(): Response {
  return document(TERMS_TITLE, `Version 1.0. ${dates("the Site")}`, { href: "/privacy", title: PRIVACY_TITLE }, terms());
}

export function privacyPage(): Response {
  return document(PRIVACY_TITLE, dates("the Service"), { href: "/terms", title: TERMS_TITLE }, privacy());
}
