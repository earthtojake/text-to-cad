/** The sign-in pages: the ways to sign in, and the email code's. */

import { FOOTER, html, page, type Html } from "./page";

export interface SigninChoices {
  next: string;
  github: boolean;
  google: boolean;
  refusal?: string;
  email?: string;
  status?: number;
  headers?: HeadersInit;
}

function refusal(text: string | undefined): Html {
  return html`${text ? html`<p class="refusal" role="alert">${text}</p>` : ""}`;
}

/** The ways to sign in: GitHub and Google where they are set up, and an email code always ("Or" after either). */
export function signinPage(choices: SigninChoices): Response {
  const next = encodeURIComponent(choices.next);
  return page("Sign in", html`<h1>Sign in to cad.fun</h1>
${refusal(choices.refusal)}
${choices.github ? html`<p><a href="/signin/github?next=${next}">Sign in with GitHub</a></p>` : ""}
${choices.google ? html`<p><a href="/signin/google?next=${next}">Sign in with Google</a></p>` : ""}
<form method="post" action="/signin/email">
  <input type="hidden" name="next" value="${choices.next}">
  <label>${choices.github || choices.google ? "Or with" : "With"} a code mailed to <input type="email" name="email" required autocomplete="email" value="${choices.email ?? ""}"></label>
  <button>Mail me a code</button>
</form>
<p class="muted">By continuing you agree to the <a href="/terms">Terms</a> and acknowledge the <a href="/privacy">Privacy Policy</a>.</p>
${FOOTER}`, { status: choices.status, headers: choices.headers });
}

/** The page that takes the code mailed to `email`, in the browser that asked for it (its cookie names the code). */
export function codePage(email: string, next: string, refused?: string, status?: number, headers: HeadersInit = {}):
  Response {
  return page("Enter your code", html`<h1>Check your mail</h1>
${refusal(refused)}
<p>An 8-digit code is on its way to <strong>${email}</strong>. It works for 10 minutes, and only in this browser:
enter it here.</p>
<form method="post" action="/signin/email/verify">
  <input type="hidden" name="next" value="${next}">
  <label>Code <input name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]{8,9}"
    placeholder="12345678" required></label>
  <button>Sign in</button>
</form>
<p class="muted"><a href="/signin?next=${encodeURIComponent(next)}">Use another address</a></p>`, { status, headers });
}

/** A sign-in that ended without one: why, and the way back. */
export function signinFailed(why: string, next: string, status = 400, headers: HeadersInit = {}): Response {
  return page("Not signed in", html`<h1>Not signed in</h1>
<p class="refusal" role="alert">${why}</p>
<p><a href="/signin?next=${encodeURIComponent(next)}">Try again</a></p>`, { status, headers });
}
