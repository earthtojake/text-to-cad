/** The device page: the code `cad login` shows, entered or followed by its link, the question, and its answer. */

import type { Asked } from "../auth/device";
import { cardPage, notice, pair, signedInAs, TERMINAL } from "./card";
import { html } from "./page";

export interface DeviceView {
  /** The code to answer; absent, the page asks for one. */
  code?: string;
  /** With a code: whose account it would sign in, how long ago cad login asked, in milliseconds, and what it said
   * of its computer. */
  who?: { email: string; name: string };
  ago?: number;
  asked?: Asked;
  refusal?: string;
  status?: number;
}

/** How long ago, to the minute. */
function since(milliseconds: number): string {
  const minutes = Math.floor(milliseconds / 60_000);
  return minutes < 1 ? "less than a minute ago" : minutes === 1 ? "a minute ago" : `${minutes} minutes ago`;
}

export function devicePage(view: DeviceView): Response {
  if (!view.code) {
    return cardPage("Sign in to the CLI", html`${pair(TERMINAL)}<h1>Sign in to the CLI</h1>
<p class="lead">Enter the code <code>cad login</code> shows in your terminal.</p>
${notice(view.refusal)}
<form method="get" action="/device">
  <div class="field"><label for="code">Code</label>
  <input id="code" class="letters" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false"
    placeholder="XXXX-XXXX" required autofocus></div>
  <button class="btn wide primary">Continue</button>
</form>`, { status: view.status });
  }
  const asked = view.asked ?? {};
  const said = (text: string | undefined) => text ?? html`<span class="muted">not given</span>`;
  return cardPage("Sign in to the CLI?", html`${pair(TERMINAL)}<h1>Sign in to the CLI?</h1>
<p class="lead">Approve only if your terminal shows this code</p>
${notice(view.refusal)}
<p class="shown">${view.code}</p>
<div class="inset"><table>
<tr><th scope="row">Machine</th><td>${said(asked.machine)}</td></tr>
<tr><th scope="row">Program</th><td>${said(asked.program)}</td></tr>
<tr><th scope="row">From</th><td>${said(asked.from)}</td></tr>
<tr><th scope="row">Started</th><td>${since(view.ago ?? 0)}</td></tr>
</table></div>
<form method="post" action="/device" class="stack">
  <input type="hidden" name="code" value="${view.code}">
  <button class="btn wide primary" name="decision" value="allow">Approve</button>
  <button class="btn wide quiet" name="decision" value="deny">Cancel</button>
</form>`, { status: view.status, under: view.who ? signedInAs(view.who, `/device?code=${view.code}`) : "" });
}

/** The answer recorded: the last page of the browser's side. */
export function deviceDone(allowed: boolean): Response {
  return allowed
    ? cardPage("Approved", html`${pair(TERMINAL)}<h1>Approved</h1>
<p class="lead">Return to your terminal: <code>cad login</code> carries on there. You can close this page.</p>`)
    : cardPage("Cancelled", html`${pair(TERMINAL)}<h1>Cancelled</h1>
<p class="lead">Nothing was signed in. You can close this page.</p>`);
}
