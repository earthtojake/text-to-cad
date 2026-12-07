/** `/account`: the account signed in, its usage against its limits, its files and shares, deleted here, the computers
 * and apps connected to it, disconnected here, its personal tokens, made and revoked here, and the account itself,
 * deleted here. Each form posts to `/account`, which takes it only from the service's own page (`signedIn`: the
 * session answers for a change only where `Origin` is its own).
 *
 * Nothing is deleted, disconnected or revoked by one click. A file's, a share's, an app's or a token's button leads to
 * a page that names it and says what goes with it (`GET /account?confirm=<action>&id=<id>`), whose "Delete" (or
 * "Disconnect", "Revoke") is the form that posts the change, and whose "Cancel" leads back; the account is deleted
 * only with its email typed in. A post of the change itself (`action=delete-file`, ...) is done at once, as the
 * signed-in home's own dialog sends it, having asked. */

import { accountOf, confirmsDeletion, deleteAccount } from "../api/account";
import { storageOf } from "../api/common";
import { filesPage, PAGE } from "../api/files";
import { removeShare, sharesOf } from "../api/shares";
import { connectedTo, disconnect } from "../auth/provider";
import { fields } from "../auth/signin";
import { sessionCookie, signedIn } from "../auth/sessions";
import { DAYS, listTokens, makeToken, revokeToken } from "../auth/tokens";
import type { Context } from "../worker";
import { cardPage, notice, PARTS } from "./card";
import { FOOTER, html, page, redirect, type Html } from "./page";

/** The changes a button on the page asks to confirm first: what each posts. */
const CONFIRMED = new Set(["delete-file", "delete-share", "disconnect", "revoke"]);

/** A measure of use as the home's account menu says it (the viewer's `usageAmount`, the same rule): machine time
 * in minutes under an hour, else in hours; bytes in the largest unit they fill (kB, MB, GB, each 1024 of the next,
 * as the limits are set), to one decimal at most, and under a kilobyte in bytes, the word whole. */
export function amount(of: "time" | "storage", value: number): string {
  const count = Math.max(0, Number(value) || 0);
  const said = (unit: string, scaled: number) => new Intl.NumberFormat("en", { style: "unit", unit,
    unitDisplay: unit === "byte" ? "long" : "short", maximumFractionDigits: 1 }).format(scaled);
  if (of === "time") return count < 3600 ? said("minute", Math.round(count / 60)) : said("hour", count / 3600);
  const units: [string, number][] = [["gigabyte", 1024 ** 3], ["megabyte", 1024 ** 2], ["kilobyte", 1024]];
  const [unit, size] = units.find(([, each]) => count >= each) ?? ["byte", 1];
  return said(unit, count / size);
}

// The page's sections, each a card on the frame's column, over the parts every page of the service shares. What a
// section lists is rows of two sides: what it is, its details under it, and its one button, which a phone's width
// still fits whole.
const STYLE = `${PARTS}
body:has(.panel){background:var(--sidebar)}
.site-text .account-head{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;
gap:.75rem 1rem;margin:0 0 1.5rem}
.site-text .account-head h1{margin:0 0 .125rem;overflow-wrap:anywhere}
.site-text .account-head p,.site-text .account-head form{margin:0}
.site-text .panel{margin:0 0 1.25rem;padding:1.25rem;border:1px solid var(--border);
border-radius:calc(var(--radius) + 4px);background:var(--card);color:var(--card-foreground)}
.site-text .panel h2{margin:0 0 .5rem;padding:0;border:0;font-size:1.05rem;line-height:1.4}
.site-text .panel>:last-child{margin-bottom:0}
.site-text .panel p{line-height:1.6}
.site-text .panel table{margin:0}.site-text .panel tr:last-child td{border-bottom:0;padding-bottom:0}
.site-text .rows{list-style:none;margin:0 0 1rem;padding:0}
.site-text .rows li{display:flex;align-items:center;justify-content:space-between;gap:.5rem 1rem;margin:0;
padding:.625rem 0;border-top:1px solid var(--border)}
.site-text .rows li>div{display:flex;flex-direction:column;min-width:0;font-size:.875rem;line-height:1.5;
overflow-wrap:anywhere}
.site-text .rows li>div>:first-child{font-weight:500}
.site-text .rows form{flex:none;margin:0}
.site-text .make{align-items:flex-end;gap:.75rem;margin:1rem 0 0;padding-top:1rem;border-top:1px solid var(--border)}
.site-text .make label:not(:has(input[type=checkbox])){flex-direction:column;align-items:stretch;gap:.25rem;
font-size:.8125rem;font-weight:500}
.site-text .make label:has(input[type=checkbox]){height:2.25rem;align-items:center;font-size:.875rem}
.site-text .make input[name=name]{width:12rem}
.site-text .panel.danger{border-color:var(--border-error)}
.site-text .panel.danger form{align-items:flex-end;gap:.75rem;margin:1rem 0 0}
.site-text .panel.danger label{flex-direction:column;align-items:stretch;gap:.25rem;flex:1 1 16rem;font-size:.875rem}`;

/** What a page shows beside the account: a notice above (a token just made, shown once, or what was deleted) or a
 * refusal, with its status; and the page of files from `files`, a list's own `next` (the first page where none). */
interface View {
  notice?: Html | "";
  status?: number;
  files?: string;
}

/** The page for `account`. */
async function accountPage(context: Context, account: string, view: View = {}): Promise<Response> {
  const { env, url } = context;
  const found = await accountOf(env, account);
  if (!found) return redirect("/signin?next=%2Faccount");
  const storage = storageOf(context);
  const [tokens, listed, shares, connected] = await Promise.all([
    listTokens(env, account),
    filesPage(storage, account, { cursor: view.files || null }),
    sharesOf(env, url.origin, account),
    connectedTo(env, account),
  ]);
  // A cursor that is none shows the first page.
  const from = listed ? view.files || null : null;
  const files = listed ?? (await filesPage(storage, account, {}))!;
  const at = from ? html`<input type="hidden" name="files" value="${from}">` : "";
  const row = (what: Html | string, details: (Html | string)[], button: Html) => html`<li><div>
<span>${what}</span>${details.map((detail) => html`<span class="muted">${detail}</span>`)}</div>${button}</li>`;
  const fileRows = files.files.map((file) => row(file.link ? html`<a href="${file.link}">${file.name}</a>` : file.name,
    [`${amount("storage", file.bytes)} · changed ${file.updated.slice(0, 10)}`],
    asking("delete-file", file.id, at, "Delete")));
  const shareRows = shares.map((share) => row(`${share.name}, revision ${share.revision}`,
    [html`<a href="${share.link}">${share.link}</a>`, `shared ${share.updated.slice(0, 10)}`],
    asking("delete-share", share.id, at, "Delete")));
  const appRows = connected.apps.map((app) => row(app.name,
    [...(app.claimed ? ["its own name for itself"] : []),
     `${app.scopes.join(" ")} · connected ${new Date(app.since).toISOString().slice(0, 10)}`],
    asking("disconnect", app.id, at, "Disconnect")));
  const rows = tokens.map((token) => row(token.name,
    [`${token.scopes.join(" ")} · ${token.expires ? `until ${token.expires.slice(0, 10)}` : "never expires"} · ${
      token.used ? `used ${token.used.slice(0, 10)}` : "never used"}`],
    asking("revoke", token.id, at, "Revoke")));
  return page("Your account", html`<div class="account-head"><div><h1>${found.name || found.email}</h1>
<p class="muted">${found.email} · signs in with ${found.identities.join(", ") || "an email code"}</p></div>
<form method="post" action="/signout"><button class="btn">Sign out</button></form></div>
${view.notice ?? ""}
<section class="panel"><h2>This month (${found.usage.month})</h2>
<table>
<tr><td>Machine time</td><td>${amount("time", found.usage.builder_seconds)} of ${amount("time", found.limits.builder_seconds)}</td></tr>
<tr><td>Storage</td><td>${amount("storage", found.usage.stored_bytes)} of ${amount("storage", found.limits.stored_bytes)}</td></tr>
</table>
<p class="muted">Storage counts every revision kept, compressed: its files and, for a model a build made, what a page
reads of it to draw it at once.</p></section>
<section class="panel"><h2>Files</h2>
<p class="muted">By name, ${PAGE} a page. Deleting a file deletes every revision of it and its share, and cannot be
undone.</p>
${fileRows.length ? html`<ul class="rows">${fileRows}</ul>` : html`<p>${from ? "No more files." : "None yet."}</p>`}
${from || files.next ? html`<p>${from ? html`<a href="/account">The first files</a>` : ""}
${files.next ? html`<a href="/account?files=${files.next}">The next files</a>` : ""}</p>` : ""}</section>
<section class="panel"><h2>Shares</h2>
<p class="muted">Anyone with a share's link sees the revision it pins, until the share or its file is deleted.</p>
${shareRows.length ? html`<ul class="rows">${shareRows}</ul>` : html`<p>None yet.</p>`}</section>
<section class="panel" id="apps"><h2>Connected apps</h2>
<p class="muted">Each computer signed in by cad login (cad), and each app you allowed to use this account. One that
is disconnected is signed out at once, and asks you again to connect.</p>
${appRows.length ? html`<ul class="rows">${appRows}</ul>` : html`<p>None yet.</p>`}
${connected.more ? html`<p class="muted">Only ${connected.apps.length} are listed.</p>` : ""}</section>
<section class="panel"><h2>Personal tokens</h2>
<p class="muted">For CI: set CAD_TOKEN to one, and cad uses it instead of cad login.</p>
${tokens.length ? html`<ul class="rows">${rows}</ul>` : html`<p>None yet.</p>`}
<form method="post" action="/account" class="make">
  <input type="hidden" name="action" value="make">
  <label>Name <input name="name" required maxlength="100"></label>
  <label>Expires <select name="days"><option value="">never</option>
  ${DAYS.map((days) => html`<option value="${days}">after ${days} days</option>`)}</select></label>
  <label><input type="checkbox" name="build" value="1" checked> may change files (cad:build)</label>
  <button class="btn">Make a token</button>
</form></section>
<section class="panel danger"><h2>Delete the account</h2>
<p>This deletes at once every file of it with every revision, every share (its link opens nothing after), its builds
and its personal tokens, and signs out every browser, computer and app signed in to it. The bytes its files kept are
erased by the next daily sweep, within a day. It cannot be undone.</p>
<form method="post" action="/account">
  <input type="hidden" name="action" value="delete-account">
  <label>Type its email, ${found.email}, to confirm <input name="confirm" required autocomplete="off"></label>
  <button class="btn danger">Delete the account</button>
</form></section>
${FOOTER}`, { status: view.status, style: STYLE });
}

/** A row's button: it leads to the page that confirms `action` of `id` (a GET, which changes nothing). */
function asking(action: string, id: string, at: Html | string, label: string): Html {
  return html`<form method="get" action="/account"><input type="hidden" name="confirm" value="${action}">
<input type="hidden" name="id" value="${id}">${at}<button class="btn danger">${label}</button></form>`;
}

/** GET /account[?files=<a list's next>], or with `confirm=<action>&id=<id>` the page that confirms that change. */
export async function accountPageRoute(context: Context): Promise<Response> {
  const session = await signedIn(context.request, context.env);
  if (!session) return redirect("/signin?next=%2Faccount");
  const asked = context.url.searchParams;
  const files = asked.get("files") ?? undefined;
  const action = asked.get("confirm");
  if (action !== null && CONFIRMED.has(action)) {
    return confirmPage(context, session.account, action, asked.get("id") ?? "", files);
  }
  return accountPage(context, session.account, { files });
}

/** The page that confirms deleting a file or a share, disconnecting an app, or revoking a token, one card: what it
 * is and what goes with it, a "Delete" (or "Disconnect", "Revoke") that posts the change, and a "Cancel" back to the
 * account page; the account page, saying so, where it is already gone. */
async function confirmPage(context: Context, account: string, action: string, id: string,
                           files?: string): Promise<Response> {
  const { env, url } = context;
  const at = files ? html`<input type="hidden" name="files" value="${files}">` : "";
  const confirm = (title: string, what: Html, label: string) => cardPage(title, html`<h1>${title}</h1>
${what}
<div class="stack">
<form method="post" action="/account"><input type="hidden" name="action" value="${action}">
<input type="hidden" name="id" value="${id}">${at}<button class="btn wide danger">${label}</button></form>
<form method="get" action="/account">${at}<button class="btn wide quiet">Cancel</button></form>
</div>`);
  const gone = (what: string) => accountPage(context, account, { files, notice: notice(`That ${what} was already gone.`) });
  if (action === "delete-file") {
    const row = await storageOf(context).fileById(account, id);
    if (!row) return gone("file");
    const share = row.share_id === null ? null : `${url.origin}/p/${row.share_id}`;
    return confirm(`Delete ${row.name}?`, html`<p>This deletes ${row.name} with every revision of it${share
      ? html`, and its share: its link, <a href="${share}">${share}</a>, opens nothing after` : ""}. It cannot be
undone.</p>`, "Delete");
  }
  if (action === "delete-share") {
    const share = (await sharesOf(env, url.origin, account)).find((each) => each.id === id);
    if (!share) return gone("share");
    return confirm(`Delete the share of ${share.name}?`, html`<p>Its link, <a href="${share.link}">${share.link}</a>,
opens nothing after, and sharing ${share.name} again makes a new link. The file itself is kept.</p>`, "Delete");
  }
  if (action === "disconnect") {
    const app = (await connectedTo(env, account)).apps.find((each) => each.id === id);
    if (!app) return gone("app");
    return confirm(`Disconnect ${app.name}?`, html`<p>It is signed out at once, and can do nothing more with this
account until you connect it again, which asks you again. Nothing of the account is deleted.</p>`, "Disconnect");
  }
  const token = (await listTokens(env, account)).find((each) => each.id === id);
  if (!token) return gone("token");
  return confirm(`Revoke the token ${token.name}?`, html`<p>Whatever uses it is refused from then on; a new token is
a new secret to set where this one was. It cannot be undone.</p>`, "Revoke");
}

/** POST /account: make a token (`action=make`, `name`, `days`, `build`) or revoke one (`action=revoke`, `id`); delete
 * a file (`action=delete-file`, `id`) or a share (`action=delete-share`, `id`), the page of files shown again from
 * `files`; disconnect a computer or an app (`action=disconnect`, `id`: its grant's); or delete the account
 * (`action=delete-account`, `confirm`: its email, as `DELETE /v1/account` asks). */
export async function accountActionRoute(context: Context): Promise<Response> {
  const { request, env } = context;
  const session = await signedIn(request, env);
  if (!session) return redirect("/signin?next=%2Faccount");
  const account = session.account;
  const given = await fields(request);
  const shown = (said: Html | "", status?: number) => accountPage(context, account, { notice: said, status, files: given.files });
  const done = (text: string) => shown(notice(text, "note"));
  const refused = (text: string | Html, status?: number) => shown(notice(text), status);
  if (given.action === "revoke") {
    return await revokeToken(env, account, given.id ?? "") ? done("The token was revoked.")
      : refused("That token was already gone.");
  }
  if (given.action === "delete-file") {
    const storage = storageOf(context);
    const row = await storage.fileById(account, given.id ?? "");
    if (!row) return refused("That file was already gone.");
    const shares = await storage.deleteFile(account, row.id);
    return done(`${row.name} was deleted${shares ? ", and its share with it" : ""}.`);
  }
  if (given.action === "delete-share") {
    return await removeShare(env, account, given.id ?? "") ? done("The share was deleted: its link opens nothing now.")
      : refused("That share was already gone.");
  }
  if (given.action === "disconnect") {
    return await disconnect(env, account, given.id ?? "") ? done("It was disconnected, and is signed out.")
      : refused("That app was already gone.");
  }
  if (given.action === "delete-account") {
    const confirmed = await confirmsDeletion(env, account, given.confirm);
    if (confirmed === null) return redirect("/signin?next=%2Faccount");
    if (!confirmed) return refused(html`That is not this account's email: nothing was deleted.`, 400);
    await deleteAccount(env, account);
    return cardPage("Account deleted", html`<h1>Your account was deleted</h1>
<p class="lead">Its files, shares, builds and personal tokens are gone, and every browser, computer and app signed in
to it is signed out. The bytes its files kept are erased by the next daily sweep, within a day.</p>`,
                    { headers: { "Set-Cookie": sessionCookie(null) } });
  }
  const made = await makeToken(env, account, { name: given.name, days: given.days ? Number(given.days) : null,
    scopes: given.build ? ["cad:read", "cad:build"] : ["cad:read"] });
  if ("refusal" in made) {
    const { hint } = await made.refusal.json<{ hint: string }>();
    return refused(hint, made.refusal.status);
  }
  return shown(notice(html`<strong>Your new token, ${made.made.name}:</strong> <code>${made.made.token}</code><br>
Copy it now: it is not shown again.`, "note"));
}
