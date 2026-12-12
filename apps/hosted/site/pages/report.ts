/** `/report`, the report form anyone may use with no account, and `/report-sent`, what a report sent is answered with.
 *
 * The form's page is the function's to serve (cad_fun/reports.py): it fills in each of its marks (`{{notice}}`, why
 * a report was not taken; `{{link}}`, `{{words}}`, `{{address}}`, what was given; `{{reason:<key>}}`, the reason
 * chosen), so the page written here holds them as they are. Its reasons are the rules' list (`rules.ts`), each by the
 * key the service keeps (cad_fun/moderation.py's `REASONS`, which a test holds them to). */

import { ABUSE_ADDRESS, FOOTER, html, page } from "./page";

/** Why a document is reported: the service's key, and what the form says of it. */
export const REASONS: readonly (readonly [string, string])[] = [
  ["illegal", "It is illegal, or helps someone break the law"],
  ["copyright", "It infringes my copyright, trademark or other rights, or someone else's"],
  ["malware", "It is malware, phishing, or made to deceive or harm whoever opens it"],
  ["harassment", "It harasses or threatens someone, or shares their personal data without consent"],
  ["csam", "It is child sexual abuse material, or sexualises a minor"],
  ["other", "Something else that breaks the rules"],
];

const MAIL = html`<a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a>`;
const STYLE = ".site-text form.report{display:block}.site-text form.report p{margin:1rem 0}"
  + ".site-text form.report label{display:block}.site-text form.report input:is([name=link],[name=address]){width:100%}"
  + ".site-text form.report fieldset label{display:flex;gap:.5rem;margin:.5rem 0}";

/** `GET /report`: the form, its marks for the function to fill in. */
export function reportPage(): Response {
  return page("Report a document", html`<h1>Report a document</h1>
<p>Tell us about a document shared on cad.fun that breaks the <a href="/acceptable-use">acceptable use rules</a>. You
need no account. A person reviews every report; we do not tell the document's owner who reported it.</p>
${"{{notice}}"}
<form class="report" method="post" action="/report">
<p><label for="link">The document's link</label>
<input id="link" name="link" type="url" required maxlength="500" placeholder="https://cad.fun/p/…" value="${"{{link}}"}"></p>
<fieldset><legend>Why are you reporting it?</legend>
${REASONS.map(([key, label]) => html`<label><input type="radio" name="reason" value="${key}" required ${"{{reason:" + key + "}}"}> ${label}</label>
`)}</fieldset>
<p><label for="words">What is wrong with it (optional)</label>
<textarea id="words" name="words" rows="6" maxlength="2000">${"{{words}}"}</textarea></p>
<p><label for="address">Your email address, if you want an answer (optional)</label>
<input id="address" name="address" type="email" maxlength="254" value="${"{{address}}"}"></p>
<p><button type="submit" class="primary">Send the report</button></p>
</form>
<p class="muted">A copyright notice needs more than this form asks for: see <a href="/acceptable-use#copyright">what
it must contain</a>, and send it to ${MAIL}. You can also write to ${MAIL} about anything else.</p>
${FOOTER}`, { style: STYLE });
}

/** `GET /report-sent`: a report taken. */
export function reportSentPage(): Response {
  return page("Report sent", html`<h1>Thank you</h1>
<p>Your report was sent. A person reviews every report; if you gave your address, we may write to you about it.</p>
<p><a href="/">Back to cad.fun</a></p>
${FOOTER}`);
}
