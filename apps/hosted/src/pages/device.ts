/** The device page: the code `cad login` shows, entered or followed by its link, and the question. */

import { html, page, signedInAs } from "./page";

export interface DeviceView {
  /** The code to answer; absent, the page asks for one. */
  code?: string;
  /** With a code: the address of the account it would sign in, and how long ago cad login asked, in milliseconds. */
  email?: string;
  ago?: number;
  refusal?: string;
  status?: number;
}

export function devicePage(view: DeviceView): Response {
  const refusal = view.refusal ? html`<p class="refusal" role="alert">${view.refusal}</p>` : "";
  if (!view.code) {
    return page("Sign in cad", html`<h1>Sign in cad on a computer</h1>${refusal}
<form method="get" action="/device">
  <label>The code cad login shows <input name="code" autocomplete="off" autocapitalize="characters" required></label>
  <button>Next</button>
</form>`, { status: view.status });
  }
  const minutes = Math.floor((view.ago ?? 0) / 60_000);
  const ago = minutes < 1 ? "less than a minute ago" : minutes === 1 ? "a minute ago" : `${minutes} minutes ago`;
  return page("Sign in cad", html`<h1>Sign in cad on a computer?</h1>${refusal}
${signedInAs(view.email ?? "", `/device?code=${view.code}`)}
<p>The code it shows:</p><p class="code">${view.code}</p>
<p>cad login asked for it ${ago}.</p>
<p>Allow it only if you have just run cad login yourself and this is the code on your own computer's screen.</p>
<form method="post" action="/device">
  <input type="hidden" name="code" value="${view.code}">
  <button name="decision" value="allow">Allow</button> <button name="decision" value="deny">Deny</button>
</form>`, { status: view.status });
}

/** The answer recorded. */
export function deviceDone(allowed: boolean): Response {
  return page(allowed ? "cad is signed in" : "Sign-in denied", allowed
    ? html`<h1>cad is signed in</h1><p>Go back to your terminal: cad carries on there. You can close this page.</p>`
    : html`<h1>Sign-in denied</h1><p>cad on that computer is not signed in. You can close this page.</p>`);
}
