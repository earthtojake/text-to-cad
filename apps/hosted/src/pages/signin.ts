/** The sign-in pages, each one card: the ways to sign in, the email code's two (the code asked for, and a code that
 * no longer works), and a sign-in that ended without one. */

import { cardPage, GOOGLE_MARK, notice } from "./card";
import { FOOTER, GITHUB_MARK, html, mark, type Html } from "./page";

export interface SigninChoices {
  next: string;
  github: boolean;
  google: boolean;
  /** Why the page is shown again: said as the card's one notice. */
  refusal?: string;
  /** A plain line in its place ("Signed out.", why a provider's sign-in goes on by email); a refusal wins. */
  note?: string;
  /** The email step alone: no provider is offered, and a link leads back to all the ways. */
  emailOnly?: boolean;
  email?: string;
  status?: number;
  headers?: HeadersInit;
}

/** The ways to sign in: GitHub and Google where they are set up, each a button in its own colours, then an email
 * code, always. The email's button is the page's filled one only where it is the only way. */
export function signinPage(choices: SigninChoices): Response {
  const next = encodeURIComponent(choices.next);
  const github = choices.github && !choices.emailOnly;
  const google = choices.google && !choices.emailOnly;
  const providers = github || google ? html`<div class="stack">
${github ? html`<a class="btn wide github" href="/signin/github?next=${next}">${mark(GITHUB_MARK)}Continue with GitHub</a>` : ""}
${google ? html`<a class="btn wide google" href="/signin/google?next=${next}">${GOOGLE_MARK}Continue with Google</a>` : ""}
</div><hr>` : "";
  return cardPage("Sign in", html`<h1>Sign in</h1>
${notice(choices.refusal) || notice(choices.note, "note")}
${providers}
<form method="post" action="/signin/email">
  <input type="hidden" name="next" value="${choices.next}">
  <div class="field"><label for="email">Email</label>
  <input id="email" type="email" name="email" required autocomplete="email" placeholder="you@example.com" value="${choices.email ?? ""}"></div>
  <button class="btn wide${providers ? "" : " primary"}">Email me a code</button>
</form>
${choices.emailOnly ? html`<p class="others"><a href="/signin?next=${next}">Sign in another way</a></p>` : ""}
<p class="fine">By continuing you agree to the <a href="/terms">Terms</a> and acknowledge the <a href="/privacy">Privacy Policy</a>.</p>`,
  { status: choices.status, headers: choices.headers, under: html`<div class="card-under">${FOOTER}</div>` });
}

/** The form that asks for a new code for `email`: the sign-in page's own post (`POST /signin/email`), so it is taken
 * and counted as a first request is. */
function another(email: string, next: string, button: string): Html {
  return html`<form method="post" action="/signin/email"><input type="hidden" name="email" value="${email}">
<input type="hidden" name="next" value="${next}"><button class="${button}">Send a new code</button></form>`;
}

/** The page that takes the code mailed to `email`, in the browser that asked for it (its cookie names the code). */
export function codePage(email: string, next: string, refused?: string, status?: number, headers: HeadersInit = {}):
  Response {
  return cardPage("Check your email", html`<h1>Check your email</h1>
<p class="lead">Enter the code sent to <strong>${email}</strong></p>
${notice(refused)}
<form method="post" action="/signin/email/verify">
  <input type="hidden" name="next" value="${next}">
  <div class="field"><label for="code">Code</label>
  <input id="code" class="digits" name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9 ]{8,9}"
    maxlength="9" placeholder="12345678" required autofocus></div>
  <button class="btn wide primary">Sign in</button>
</form>
<div class="others">${another(email, next, "btn quiet")}<a href="/signin?next=${encodeURIComponent(next)}">Use another email</a></div>
<p class="fine">The code works for 10 minutes, and only in this browser.</p>`, { status, headers });
}

/** A code that no longer works (its 10 minutes are out, or its tries): why, and one button for a new one. */
export function deadCodePage(email: string, next: string, why: string, status = 400, headers: HeadersInit = {}):
  Response {
  return cardPage("That code no longer works", html`<h1>That code no longer works</h1>
${notice(why)}
<p class="lead">A new one goes to <strong>${email}</strong></p>
${another(email, next, "btn wide primary")}
<p class="others"><a href="/signin?next=${encodeURIComponent(next)}">Use another email</a></p>`, { status, headers });
}

/** A sign-in that ended without one: why, and the way back. */
export function signinFailed(why: string, next: string, status = 400, headers: HeadersInit = {}): Response {
  return cardPage("Not signed in", html`<h1>Not signed in</h1>
${notice(why)}
<a class="btn wide primary" href="/signin?next=${encodeURIComponent(next)}">Try again</a>`, { status, headers });
}
