/** `/account`: the account signed in, its usage against its limits, its files and shares, deleted here, its personal
 * tokens, made and revoked here, and the account itself, deleted here. Each form posts to `/account`, which takes it
 * only from the service's own page (`signedIn`: the session answers for a change only where `Origin` is its own).
 *
 * Nothing is deleted or revoked by one click. A file's, a share's or a token's button leads to a page that names it and
 * says what goes with it (`GET /account?confirm=<action>&id=<id>`), whose "Delete" (or "Revoke") is the form that posts
 * the change, and whose "Cancel" leads back; the account is deleted only with its email typed in. A post of the change
 * itself (`action=delete-file`, ...) is done at once, as the signed-in home's own dialog sends it, having asked. */

import { accountOf, confirmsDeletion, deleteAccount } from "../api/account";
import { storageOf } from "../api/common";
import { filesPage, PAGE } from "../api/files";
import { removeShare, sharesOf } from "../api/shares";
import { fields } from "../auth/signin";
import { sessionCookie, signedIn } from "../auth/sessions";
import { DAYS, listTokens, makeToken, revokeToken } from "../auth/tokens";
import type { Context } from "../worker";
import { FOOTER, html, page, redirect, type Html } from "./page";

/** The changes a button on the page asks to confirm first: what each posts. */
const CONFIRMED = new Set(["delete-file", "delete-share", "revoke"]);

function size(bytes: number): string {
  if (bytes < 1 << 10) return `${bytes} B`;
  if (bytes < 1 << 20) return `${(bytes / (1 << 10)).toFixed(1)} KiB`;
  return bytes >= 1 << 30 ? `${(bytes / (1 << 30)).toFixed(1)} GiB` : `${(bytes / (1 << 20)).toFixed(1)} MiB`;
}

function hours(seconds: number): string {
  return `${(seconds / 3600).toFixed(1)} h`;
}

/** What a page shows beside the account: a notice above (a token just made, shown once, or what was deleted) or a
 * refusal, with its status; and the page of files from `files`, a list's own `next` (the first page where none). */
interface View {
  notice?: Html;
  status?: number;
  files?: string;
}

/** The page for `account`. */
async function accountPage(context: Context, account: string, view: View = {}): Promise<Response> {
  const { env, url } = context;
  const found = await accountOf(env, account);
  if (!found) return redirect("/signin?next=%2Faccount");
  const storage = storageOf(context);
  const [tokens, listed, shares] = await Promise.all([
    listTokens(env, account),
    filesPage(storage, account, { cursor: view.files || null }),
    sharesOf(env, url.origin, account),
  ]);
  // A cursor that is none shows the first page.
  const from = listed ? view.files || null : null;
  const files = listed ?? (await filesPage(storage, account, {}))!;
  const at = from ? html`<input type="hidden" name="files" value="${from}">` : "";
  const fileRows = files.files.map((file) => html`<tr>
<td>${file.link ? html`<a href="${file.link}">${file.name}</a>` : file.name}</td><td>${size(file.bytes)}</td>
<td>changed ${file.updated.slice(0, 10)}</td>
<td>${asking("delete-file", file.id, at, "Delete")}</td></tr>`);
  const shareRows = shares.map((share) => html`<tr><td>${share.name}, revision ${share.revision}</td>
<td><a href="${share.link}">${share.link}</a></td><td>shared ${share.updated.slice(0, 10)}</td>
<td>${asking("delete-share", share.id, at, "Delete")}</td></tr>`);
  const rows = tokens.map((token) => html`<tr><td>${token.name}</td><td>${token.scopes.join(" ")}</td>
<td>${token.expires ? `until ${token.expires.slice(0, 10)}` : "never expires"}</td>
<td>${token.used ? `used ${token.used.slice(0, 10)}` : "never used"}</td>
<td>${asking("revoke", token.id, at, "Revoke")}</td></tr>`);
  return page("Your account", html`<h1>${found.name || found.email}</h1>
<p>${found.email} · signs in with ${found.identities.join(", ") || "an email code"}</p>
${view.notice ?? ""}
<h2>This month (${found.usage.month})</h2>
<table>
<tr><td>Machine time</td><td>${hours(found.usage.builder_seconds)} of ${hours(found.limits.builder_seconds)}</td></tr>
<tr><td>Stored</td><td>${size(found.usage.stored_bytes)} of ${size(found.limits.stored_bytes)}</td></tr>
</table>
<h2>Files</h2>
<p class="muted">By name, ${PAGE} a page. Deleting a file deletes every revision of it and its share, and cannot be
undone.</p>
${fileRows.length ? html`<table>${fileRows}</table>` : html`<p>${from ? "No more files." : "None yet."}</p>`}
${from || files.next ? html`<p>${from ? html`<a href="/account">The first files</a>` : ""}
${files.next ? html`<a href="/account?files=${files.next}">The next files</a>` : ""}</p>` : ""}
<h2>Shares</h2>
<p class="muted">Anyone with a share's link sees the revision it pins, until the share or its file is deleted.</p>
${shareRows.length ? html`<table>${shareRows}</table>` : html`<p>None yet.</p>`}
<h2>Personal tokens</h2>
<p class="muted">For CI: set CAD_TOKEN to one, and cad uses it instead of cad login.</p>
${tokens.length ? html`<table>${rows}</table>` : html`<p>None yet.</p>`}
<form method="post" action="/account">
  <input type="hidden" name="action" value="make">
  <label>Name <input name="name" required maxlength="100"></label>
  <label>Expires <select name="days"><option value="">never</option>
  ${DAYS.map((days) => html`<option value="${days}">after ${days} days</option>`)}</select></label>
  <label><input type="checkbox" name="build" value="1" checked> may change files (cad:build)</label>
  <button>Make a token</button>
</form>
<form method="post" action="/signout"><button>Sign out</button></form>
<h2>Delete the account</h2>
<p>This deletes at once every file of it with every revision, every share (its link opens nothing after), its builds
and its personal tokens, and signs out every browser, computer and app signed in to it. The bytes its files kept are
erased by the next daily sweep, within a day. It cannot be undone.</p>
<form method="post" action="/account">
  <input type="hidden" name="action" value="delete-account">
  <label>Type its email, ${found.email}, to confirm <input name="confirm" required autocomplete="off"></label>
  <button>Delete the account</button>
</form>
${FOOTER}`, { status: view.status });
}

/** A row's button: it leads to the page that confirms `action` of `id` (a GET, which changes nothing). */
function asking(action: string, id: string, at: Html | string, label: string): Html {
  return html`<form method="get" action="/account"><input type="hidden" name="confirm" value="${action}">
<input type="hidden" name="id" value="${id}">${at}<button>${label}</button></form>`;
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

/** The page that confirms deleting a file or a share, or revoking a token: what it is and what goes with it, a
 * "Delete" (or "Revoke") that posts the change, and a "Cancel" back to the account page; the account page, saying so,
 * where it is already gone. */
async function confirmPage(context: Context, account: string, action: string, id: string,
                           files?: string): Promise<Response> {
  const { env, url } = context;
  const at = files ? html`<input type="hidden" name="files" value="${files}">` : "";
  const confirm = (title: string, what: Html, label: string) => page(title, html`<h1>${title}</h1>
${what}
<div style="display:flex;flex-wrap:wrap;gap:.5rem;margin:1rem 0">
<form method="post" action="/account" style="margin:0"><input type="hidden" name="action" value="${action}">
<input type="hidden" name="id" value="${id}">${at}<button>${label}</button></form>
<form method="get" action="/account" style="margin:0">${at}<button>Cancel</button></form>
</div>
${FOOTER}`);
  const gone = (what: string) => accountPage(context, account, { files,
    notice: html`<p class="refusal" role="alert">That ${what} was already gone.</p>` });
  if (action === "delete-file") {
    const row = await storageOf(context).fileById(account, id);
    if (!row) return gone("file");
    const share = row.share_id === null ? null : `${url.origin}/s/${row.share_id}`;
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
  const token = (await listTokens(env, account)).find((each) => each.id === id);
  if (!token) return gone("token");
  return confirm(`Revoke the token ${token.name}?`, html`<p>Whatever uses it is refused from then on; a new token is
a new secret to set where this one was. It cannot be undone.</p>`, "Revoke");
}

/** POST /account: make a token (`action=make`, `name`, `days`, `build`) or revoke one (`action=revoke`, `id`); delete
 * a file (`action=delete-file`, `id`) or a share (`action=delete-share`, `id`), the page of files shown again from
 * `files`; or delete the account (`action=delete-account`, `confirm`: its email, as `DELETE /v1/account` asks). */
export async function accountActionRoute(context: Context): Promise<Response> {
  const { request, env } = context;
  const session = await signedIn(request, env);
  if (!session) return redirect("/signin?next=%2Faccount");
  const account = session.account;
  const given = await fields(request);
  const shown = (notice: Html, status?: number) => accountPage(context, account, { notice, status, files: given.files });
  if (given.action === "revoke") {
    const done = await revokeToken(env, account, given.id ?? "");
    return shown(done ? html`<p>The token was revoked.</p>`
      : html`<p class="refusal" role="alert">That token was already gone.</p>`);
  }
  if (given.action === "delete-file") {
    const storage = storageOf(context);
    const row = await storage.fileById(account, given.id ?? "");
    if (!row) return shown(html`<p class="refusal" role="alert">That file was already gone.</p>`);
    const shares = await storage.deleteFile(account, row.id);
    return shown(html`<p>${row.name} was deleted${shares ? ", and its share with it" : ""}.</p>`);
  }
  if (given.action === "delete-share") {
    const done = await removeShare(env, account, given.id ?? "");
    return shown(done ? html`<p>The share was deleted: its link opens nothing now.</p>`
      : html`<p class="refusal" role="alert">That share was already gone.</p>`);
  }
  if (given.action === "delete-account") {
    const confirmed = await confirmsDeletion(env, account, given.confirm);
    if (confirmed === null) return redirect("/signin?next=%2Faccount");
    if (!confirmed) {
      return shown(html`<p class="refusal" role="alert">That is not this account's email: nothing was deleted.</p>`,
                   400);
    }
    await deleteAccount(env, account);
    return page("Account deleted", html`<h1>Your account was deleted</h1>
<p>Its files, shares, builds and personal tokens are gone, and every browser, computer and app signed in to it is
signed out. The bytes its files kept are erased by the next daily sweep, within a day.</p>`,
                { headers: { "Set-Cookie": sessionCookie(null) } });
  }
  const made = await makeToken(env, account, { name: given.name, days: given.days ? Number(given.days) : null,
    scopes: given.build ? ["cad:read", "cad:build"] : ["cad:read"] });
  if ("refusal" in made) {
    const { hint } = await made.refusal.json<{ hint: string }>();
    return shown(html`<p class="refusal" role="alert">${hint}</p>`, made.refusal.status);
  }
  return shown(html`<p><strong>Your new token, ${made.made.name}:</strong></p>
<p><code>${made.made.token}</code></p><p>Copy it now: it is not shown again.</p>`);
}
