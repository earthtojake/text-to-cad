/**
 * `/report`: the form anyone uses to report a share, no sign-in needed (docs/design/hosted.md, "Reports and
 * takedowns"). Every page of a share links here with the share's path (`/report?share=/s/<id>`), which the form shows
 * as its link. A report keeps the share's id, a reason of `REASONS`, the reporter's words, an address to answer where
 * one is given, and the time: never the address it came from. It is taken only from the form itself (its `Origin` is
 * the service's own), counts in `LIMIT_PUBLIC` by the client's address, and is refused past `PER_SHARE_DAY` reports
 * of one share, or `PER_DAY` of all, in a day: past those, the reporter is pointed to the abuse address.
 */

import { ABUSE_ADDRESS } from "../abuse";
import { plausibleEmail } from "../auth/accounts";
import { sameOrigin } from "../auth/sessions";
import { newId } from "../auth/secrets";
import { clientAddress, lengthOf, readAtMost } from "../http";
import { legacyHeld } from "../legacy/share";
import type { Context } from "../worker";
import { FOOTER, html, page } from "./page";

/** Why a share is reported: the word kept, and what the form says. */
export const REASONS = {
  illegal: "Illegal content (child sexual abuse material among it)",
  copyright: "Copyright infringement",
  malware: "Malware or phishing",
  harassment: "Harassment or someone's personal data",
  other: "Something else",
} as const;

export type Reason = keyof typeof REASONS;

/** The most reports of one share a day, and of all shares. */
export const PER_SHARE_DAY = 10;
export const PER_DAY = 1000;
/** The most characters of the reporter's words. */
export const MOST_DETAILS = 4000;
/** The most bytes of a report's form. */
const MOST_BYTES = 32 * 1024;
const DAY_MS = 24 * 3600 * 1000;

/** What the form was given, shown again when it is refused. */
interface Given {
  share?: string;
  reason?: string;
  details?: string;
  contact?: string;
}

/** The share a link names: `<origin>/s/<id>` (or its zip), the earlier service's `<origin>/<id>`, either path alone,
 * or a bare id (this service's). Its id, and the path its page is at. */
export function reportedShare(text: string): { id: string; path: string } | null {
  const given = text.trim();
  const ours = /^(?:https?:\/\/[^/\s]+)?\/s\/([A-Za-z0-9_-]{22})(?:\.zip)?\/?(?:[?#]\S*)?$/.exec(given);
  if (ours) return { id: ours[1], path: `/s/${ours[1]}` };
  const earlier = /^(?:https?:\/\/[^/\s]+)?\/([A-Za-z0-9_-]{22})(?:\.zip)?\/?(?:[?#]\S*)?$/.exec(given);
  if (earlier) return { id: earlier[1], path: `/${earlier[1]}` };
  return /^[A-Za-z0-9_-]{22}$/.test(given) ? { id: given, path: `/s/${given}` } : null;
}

/** The form, filled with `given`; with a refusal above it, and its status. */
function reportForm(given: Given, refusal?: string, status = 200): Response {
  const reasons = (Object.keys(REASONS) as Reason[]).map((reason) => html`<p><label><input type="radio" name="reason"
value="${reason}" required${given.reason === reason ? html` checked` : ""}> ${REASONS[reason]}</label></p>`);
  return page("Report a share", html`<h1>Report a share</h1>
${refusal ? html`<p class="refusal" role="alert">${refusal}</p>` : ""}
<p>Tell us what is wrong with something shared on cad.fun. A person reviews every report, under the
<a href="/acceptable-use">acceptable use rules</a>.</p>
<form method="post" action="/report">
  <p><label>The share's link<br><input name="share" required maxlength="300" size="40" value="${given.share ?? ""}"></label></p>
  <fieldset><legend>Why</legend>${reasons}</fieldset>
  <p><label>What is wrong with it<br><textarea name="details" required maxlength="${MOST_DETAILS}" rows="6">${given.details ?? ""}</textarea></label></p>
  <p><label>Your email address, if you want an answer (optional)<br><input type="email" name="contact" maxlength="254"
  autocomplete="email" value="${given.contact ?? ""}"></label></p>
  <button>Send the report</button>
</form>
<p class="muted">What we keep: the share, the reason, what you write and the email address you give, if you give one,
with the time. Not your IP address. A report is deleted a year after it is resolved.</p>
<p class="muted">A copyright notice, or anything this form does not fit, can be sent to
<a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a>.</p>
${FOOTER}`, { status });
}

/** `GET /report[?share=<a share's link or path>]`: the form, its link filled in. */
export function reportPageRoute(context: Context): Response {
  const asked = context.url.searchParams.get("share") ?? "";
  const found = reportedShare(asked);
  return reportForm({ share: found ? `${context.url.origin}${found.path}` : asked.slice(0, 300) });
}

/** `POST /report`: the report kept, and its reference shown; or the form again, saying what to change. */
export async function reportRoute(context: Context): Promise<Response> {
  const { request, env, url } = context;
  if (!sameOrigin(request)) {
    return page("Not sent", html`<h1>Not sent</h1><p class="refusal" role="alert">Send a report from the form at
<a href="/report">/report</a>.</p>${FOOTER}`, { status: 403 });
  }
  const declared = lengthOf(request);
  const body = await readAtMost(request, Math.min(declared ?? MOST_BYTES, MOST_BYTES), MOST_BYTES);
  if (body === null) return reportForm({}, "That report is too long.", 413);
  const form = new URLSearchParams(new TextDecoder().decode(body));
  const given: Given = {
    share: (form.get("share") ?? "").slice(0, 300),
    reason: form.get("reason") ?? "",
    details: (form.get("details") ?? "").replace(/\r\n/g, "\n").trim(),
    contact: (form.get("contact") ?? "").trim(),
  };
  const refused = (why: string, status = 400) => reportForm(given, why, status);

  if (!(await env.LIMIT_PUBLIC.limit({ key: clientAddress(request) })).success) {
    return refused("Too many requests from this address. Wait a minute, then send it again.", 429);
  }
  const share = reportedShare(given.share!);
  if (!share) return refused("That is not a share's link: it looks like https://cad.fun/s/<id>.");
  if (!Object.hasOwn(REASONS, given.reason!)) return refused("Choose why you report it.");
  if (!given.details) return refused("Say what is wrong with it.");
  if (given.details.length > MOST_DETAILS) return refused(`Say it in ${MOST_DETAILS} characters at most.`);
  if (given.contact && !plausibleEmail(given.contact)) return refused("That is not an email address: leave it empty, or give one.");
  const known = await env.DB.prepare("SELECT EXISTS (SELECT 1 FROM shares WHERE id = ?1) "
    + "OR EXISTS (SELECT 1 FROM takedowns WHERE share = ?1) AS known").bind(share.id).first<number>("known");
  if (known !== 1 && !(await legacyHeld(env, share.id))) return refused("No share is at that link.");

  const now = Date.now();
  const since = new Date(now - DAY_MS).toISOString();
  const [ofShare, ofAll] = await env.DB.batch([
    env.DB.prepare("SELECT count(*) AS n FROM reports WHERE share = ?1 AND created > ?2").bind(share.id, since),
    env.DB.prepare("SELECT count(*) AS n FROM reports WHERE created > ?1").bind(since),
  ]);
  if ((ofShare.results[0] as { n: number }).n >= PER_SHARE_DAY) {
    return refused("This form takes no more reports of this share today: it has been reported, and will be reviewed. "
      + `To add something, write to ${ABUSE_ADDRESS}.`, 429);
  }
  if ((ofAll.results[0] as { n: number }).n >= PER_DAY) {
    return refused(`This form takes no more reports today: write to ${ABUSE_ADDRESS} instead.`, 429);
  }
  const id = newId();
  await env.DB.prepare("INSERT INTO reports (id, share, reason, details, contact, created) VALUES (?1, ?2, ?3, ?4, ?5, ?6)")
    .bind(id, share.id, given.reason, given.details, given.contact || null, new Date(now).toISOString()).run();
  return page("Report received", html`<h1>Report received</h1>
<p>Thank you. Its reference is <code>${id}</code>.</p>
<p>A person will review it under the <a href="/acceptable-use">acceptable use rules</a>.${given.contact
    ? " If we need to know more, or once it is resolved, we may write to the address you gave." : ""}
To add anything, write to <a href="mailto:${ABUSE_ADDRESS}">${ABUSE_ADDRESS}</a> with the reference.</p>
${FOOTER}`);
}
