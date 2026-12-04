/** `/account`: the account signed in, its usage against its limits, and its personal tokens, made and revoked here. */

import { accountOf } from "../api/account";
import { fields } from "../auth/signin";
import { signedIn } from "../auth/sessions";
import { DAYS, listTokens, makeToken, revokeToken } from "../auth/tokens";
import type { Env } from "../env";
import type { Context } from "../worker";
import { html, page, redirect, type Html } from "./page";

function size(bytes: number): string {
  return bytes >= 1 << 30 ? `${(bytes / (1 << 30)).toFixed(1)} GiB` : `${(bytes / (1 << 20)).toFixed(1)} MiB`;
}

function hours(seconds: number): string {
  return `${(seconds / 3600).toFixed(1)} h`;
}

/** The page for `account`, with a notice above (a token just made, shown once) or a refusal. */
async function accountPage(env: Env, account: string, notice?: Html, status?: number): Promise<Response> {
  const found = await accountOf(env, account);
  if (!found) return redirect("/signin?next=%2Faccount");
  const tokens = await listTokens(env, account);
  const rows = tokens.map((token) => html`<tr><td>${token.name}</td><td>${token.scopes.join(" ")}</td>
<td>${token.expires ? `until ${token.expires.slice(0, 10)}` : "never expires"}</td>
<td>${token.used ? `used ${token.used.slice(0, 10)}` : "never used"}</td>
<td><form method="post" action="/account"><input type="hidden" name="action" value="revoke">
<input type="hidden" name="id" value="${token.id}"><button>Revoke</button></form></td></tr>`);
  return page("Your account", html`<h1>${found.name || found.email}</h1>
<p>${found.email} · signs in with ${found.identities.join(", ") || "an email code"}</p>
${notice ?? ""}
<h2>This month (${found.usage.month})</h2>
<table>
<tr><td>Machine time</td><td>${hours(found.usage.builder_seconds)} of ${hours(found.limits.builder_seconds)}</td></tr>
<tr><td>Stored</td><td>${size(found.usage.stored_bytes)} of ${size(found.limits.stored_bytes)}</td></tr>
</table>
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
<form method="post" action="/signout"><button>Sign out</button></form>`, { status });
}

/** GET /account. */
export async function accountPageRoute({ request, env }: Context): Promise<Response> {
  const session = await signedIn(request, env);
  if (!session) return redirect("/signin?next=%2Faccount");
  return accountPage(env, session.account);
}

/** POST /account: make a token (`action=make`, `name`, `days`, `build`) or revoke one (`action=revoke`, `id`). */
export async function accountActionRoute({ request, env }: Context): Promise<Response> {
  const session = await signedIn(request, env);
  if (!session) return redirect("/signin?next=%2Faccount");
  const given = await fields(request);
  if (given.action === "revoke") {
    const done = await revokeToken(env, session.account, given.id ?? "");
    return accountPage(env, session.account, done ? html`<p>The token was revoked.</p>`
      : html`<p class="refusal" role="alert">That token was already gone.</p>`);
  }
  const made = await makeToken(env, session.account, { name: given.name, days: given.days ? Number(given.days) : null,
    scopes: given.build ? ["cad:read", "cad:build"] : ["cad:read"] });
  if ("refusal" in made) {
    const { hint } = await made.refusal.json<{ hint: string }>();
    return accountPage(env, session.account, html`<p class="refusal" role="alert">${hint}</p>`, made.refusal.status);
  }
  return accountPage(env, session.account, html`<p><strong>Your new token, ${made.made.name}:</strong></p>
<p><code>${made.made.token}</code></p><p>Copy it now: it is not shown again.</p>`);
}
