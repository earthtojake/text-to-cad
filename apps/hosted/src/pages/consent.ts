/** The page that asks whether an app may act for the person signed in: what MCP's authorization asks it to show. */

import type { ConsentDescription } from "@cloudflare/workers-oauth-provider";

import { html, page, signedInAs } from "./page";

/** What each scope lets an app do, as the page says it. */
const SAYS: Record<string, string> = {
  "cad:read": "read your files: list, inspect, snapshot, export and check them, and show them",
  "cad:build": "change your files: build, upload, push, clone, share and delete",
};

/** The question: the account it is asked of (`email`, with a way to sign in as someone else, back to `asked`, the
 * authorization's own path), the app's name (and the domain that vouches for it), where access is sent, and the
 * scopes, each a box the person may untick. */
export function consentPage(details: ConsentDescription, handle: string, headers: Headers, email: string,
  asked: string): Response {
  const vouched = details.clientDomain
    ? html`Published by <strong>${details.clientDomain}</strong>.`
    : html`This app named itself: its name is not verified.`;
  return page(`Allow ${details.clientName}?`, html`<h1>Allow ${details.clientName} to use your cad.fun account?</h1>
${signedInAs(email, asked)}
<p>${vouched} Access is sent to <strong>${details.redirectHost}</strong>.</p>
${details.redirectIsLoopback ? html`<p><strong>This sends access to an app on your computer.</strong> Allow it only if you just started signing in from that app.</p>` : ""}
<form method="post" action="/oauth/authorize">
  <input type="hidden" name="handle" value="${handle}">
  ${details.scope.map((scope) => html`<p><label><input type="checkbox" name="scope" value="${scope}" checked> ${SAYS[scope] ?? scope}</label></p>`)}
  <p><button name="decision" value="allow">Allow</button> <button name="decision" value="deny">Deny</button></p>
</form>`, { headers, formsLeave: true });
}

/** An authorization that cannot go on: why, said here, since the app that asked is not to be trusted with it. */
export function consentFailed(why: string, status = 400): Response {
  return page("Not allowed", html`<h1>This app was not allowed</h1><p class="refusal" role="alert">${why}</p>
<p>Start again from the app.</p>`, { status });
}
