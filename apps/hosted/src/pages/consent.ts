/** The page that asks whether an app may act for the person signed in: what MCP's authorization asks it to show. */

import type { ConsentDescription } from "@cloudflare/workers-oauth-provider";

import { destination } from "./apps";
import { cardPage, notice, pair, signedInAs, SOME_APP } from "./card";
import { html } from "./page";

/** What each scope lets an app do, as the page says it. */
const SAYS: Record<string, string> = {
  "cad:read": "See your files: list, inspect, snapshot, export and check them",
  "cad:build": "Change your files: build, upload, push, clone, share and delete",
};

/** Where connected apps are disconnected. */
export const CONNECTED = "/account#apps";

/** The question, over the account it is asked of (`who`, with a way to sign in as someone else and come back to
 * `asked`, the authorization's own path): the service's mark joined to the app's, which is chosen by where the app's
 * redirect leads and never by its name (./apps.ts); the name it gives; the domain that vouches for it (its metadata
 * document's, or a redirect host the service knows), or that none does; where access is sent, with a warning where
 * that is this computer; what it will be able to do, one line a scope; and one Allow, with Deny beside it. The form
 * carries each scope asked for, and `asked`, so a browser no longer signed in comes back to the same question. */
export function consentPage(details: ConsentDescription, handle: string, headers: Headers,
  who: { email: string; name: string }, asked: string): Response {
  const to = destination(details.redirectUri, details.redirectIsLoopback);
  const by = details.clientDomain ?? to.domain;
  const mark = to.picture ? html`<img src="${to.picture}" width="48" height="48" alt="">` : SOME_APP;
  const warning = to.kind === "loopback"
    ? html`This sends access to a program on this computer (<code>${details.redirectHost}</code>): allow it only if you started connecting an app here yourself, just now.`
    : to.kind === "native"
      ? html`This sends access to whichever app on this computer opens <code>${to.scheme}://</code> links: allow it only if you started this from that app yourself, just now.`
      : "";
  return cardPage(`Connect ${details.clientName}`, html`${pair(mark)}
<h1>${details.clientName} wants to connect to your cad.fun account</h1>
<p class="by">${by ? html`By <strong>${by}</strong>` : "Unverified app"}${to.kind === "web" && details.redirectHost !== by
    ? html` · sends access to <strong>${details.redirectHost}</strong>` : ""}</p>
${notice(warning, "warn")}
<div class="inset"><p>It will be able to:</p>
<ul>${details.scope.map((scope) => html`<li>${SAYS[scope] ?? scope}</li>`)}</ul></div>
<form method="post" action="/oauth/authorize" class="stack">
  <input type="hidden" name="handle" value="${handle}"><input type="hidden" name="asked" value="${asked}">
  ${details.scope.map((scope) => html`<input type="hidden" name="scope" value="${scope}">`)}
  <button class="btn wide primary" name="decision" value="allow">Allow</button>
  <button class="btn wide quiet" name="decision" value="deny">Deny</button>
</form>
<p class="fine">Disconnect it any time on <a href="${CONNECTED}">your account page</a>.</p>`,
  { headers, formsLeave: true, under: signedInAs(who, asked) });
}

/** An authorization that cannot go on: why, said here, since the app that asked is not to be trusted with it. */
export function consentFailed(why: string, status = 400): Response {
  return cardPage("Not connected", html`<h1>This app was not connected</h1>
${notice(why)}
<p class="lead">Start again from the app.</p>`, { status });
}
