/**
 * The page on a service whose documents are a signed-in account's (`GET /api/server`'s `capabilities.account`: a hosted
 * service, `docs/design/wire-format.md`): what it does there beside what it does on a computer's, each over the
 * service's own routes on this page's origin, with the session's cookie (sent with a request of the page's own origin,
 * never across one; a change carries the `x-cad-viewer` header the service asks of every change, and comes from this
 * origin, which the session's rule holds it to).
 *
 * - The home is the account's, at `/home` (`HOME_PATH`: the service's own front page is at `/`).
 * - A read the service answers 401 (a session that ended, a document no longer shared) sends the browser to sign in,
 *   and back to the address it was at; from the home, to the home's address again, which the service answers a
 *   browser signed in to no one with its front page (`signinOnRefusal`): what decides it is the answer, not the page.
 * - The account the browser is signed in to (`GET /v1/account`), as the navbar shows it, with its own page
 *   (`/account`) and Sign out (`POST /signout`).
 * - A document's share, from its home's row (`POST /api/documents/<id>/share`), and its deletion
 *   (`DELETE /api/documents/<id>`), each answered by the event socket as any change is.
 * - The guide to connecting an agent, which the home with nothing in it shows: the static site's
 *   (`/site/connect.json`), made by the deploy for this origin.
 */

import { serverErrorMessage } from "@cad/core/client";

/** The account's home. */
export const HOME_PATH = "/home";
/** The account's own page: its tokens, the apps connected, deleting it. */
export const ACCOUNT_PATH = "/account";
/** The page on how to connect an agent. */
export const INSTALL_PATH = "/install";
/** The guide to connecting an agent, as the static site keeps it. */
export const GUIDE_PATH = "/site/connect.json";
/** Where a takedown is contested, and abuse reported by mail: the service's own address (the static site's rules). */
export const CONTACT_ADDRESS = "contact@cad.fun";
/** The report form (the service's `/report`, anyone's, no account needed). */
export const REPORT_PATH = "/report";

/** The report form's address for the document of `id`, its page's link filled in: `/report?link=<origin>/p/<id>`. */
export function reportFor(id, origin = globalThis.location?.origin ?? "") {
  return `${REPORT_PATH}?${new URLSearchParams({ link: `${origin}/p/${encodeURIComponent(id)}` })}`;
}
/** What a change sends, as the page's every change does. */
const CHANGE = { "x-cad-viewer": "1" };

/** Where a browser no longer signed in goes: the sign-in page, which comes back to `next` (a path of this origin). */
export function signinFor(next, origin = globalThis.location?.origin ?? "") {
  const url = new URL("/signin", origin);
  url.searchParams.set("next", next);
  return url.href;
}

/** The address the page is at, as sign-in comes back to it: its path and query (never its hash). */
export function hereAddress(location = globalThis.location) {
  return `${location.pathname}${location.search}`;
}

// The reads whose 401 means the browser is signed in to no one the page may show: the home's, and a document's own.
const ACCOUNT_READ = /^\/api\/(?:home|documents\/[^/?]+)$/;

/**
 * `fetch`, but a read of the home or of a document the service answers 401 sends the browser to sign in and back
 * (`go(signinFor(where()))`), or from the home to the home again (`go(HOME_PATH)`, where the service shows a browser
 * signed in to no one its front page), the page staying as it is until it leaves. Every other answer, a visitor's refused
 * settings among them, is the caller's.
 * @param {typeof globalThis.fetch} fetchImpl
 * @param {{ go?: (href: string) => void, where?: () => string, origin?: string }} [options]
 * @returns {typeof globalThis.fetch}
 */
export function signinOnRefusal(fetchImpl, { go = href => globalThis.location.assign(href), where = () => hereAddress(),
  origin = globalThis.location?.origin ?? "" } = {}) {
  let going = false;
  return async (input, init) => {
    const response = await fetchImpl(input, init);
    if (response.status !== 401 || going || (init?.method && init.method.toUpperCase() !== "GET")) return response;
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, origin || "http://page.invalid");
    if (ACCOUNT_READ.test(url.pathname)) {
      going = true;
      const here = where();
      go(here.split("?")[0] === HOME_PATH ? HOME_PATH : signinFor(here, origin || undefined));
    }
    return response;
  };
}

/** A refusal the service answered, in its own words where it said any. */
async function refusal(response, what) {
  let said = "";
  try {
    const payload = await response.json();
    said = typeof payload?.hint === "string" && payload.hint.trim() ? payload.hint.trim() : serverErrorMessage(payload);
  } catch { said = ""; }
  return Object.assign(new Error(`The service answered ${response.status} to ${what}${said ? `: ${said}` : "."}`), { status: response.status });
}

/**
 * The account the browser is signed in to (`GET /v1/account`), as the navbar shows it (`AccountPort` but its
 * Sign out): its name and email, its own page, and what it used against its limits where the service says them. Null
 * for a browser signed in to no one (a visitor of a shared document).
 * @param {{ fetch?: typeof globalThis.fetch, signal?: AbortSignal }} [options]
 * @returns {Promise<Omit<import("@cad/ui/host").AccountPort, "signOut"> | null>}
 */
export async function readAccount({ fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const response = await fetchImpl("/v1/account", { credentials: "same-origin", cache: "no-store", referrerPolicy: "no-referrer", signal });
  if (response.status === 401) return null;
  if (!response.ok) throw await refusal(response, "the account's request");
  const account = await response.json();
  const usage = account.usage && account.limits ? [
    { id: /** @type {const} */ ("time"), used: Number(account.usage.builder_seconds) || 0, limit: Number(account.limits.builder_seconds) || 0 },
    { id: /** @type {const} */ ("storage"), used: Number(account.usage.stored_bytes) || 0, limit: Number(account.limits.stored_bytes) || 0 },
  ] : undefined;
  return { name: typeof account.name === "string" ? account.name : "", email: String(account.email ?? ""), ...(usage ? { usage } : {}),
    manage: ACCOUNT_PATH };
}

/** Signs out (`POST /signout`, from this origin), then goes to the sign-in page, which says it signed out (`go`). */
export async function signOut({ fetch: fetchImpl = globalThis.fetch, go = href => globalThis.location.assign(href) } = {}) {
  const response = await fetchImpl("/signout", { method: "POST", credentials: "same-origin", referrerPolicy: "same-origin",
    headers: { "content-type": "application/x-www-form-urlencoded", ...CHANGE }, body: "" });
  if (!response.ok && !response.redirected) throw await refusal(response, "signing out");
  go("/signin");
}

/**
 * What the home does to a document of the account: share it or stop (`POST /api/documents/<id>/share`, answered with
 * its read: its `link` and `shared`), and delete it (`DELETE /api/documents/<id>`).
 * @param {{ fetch?: typeof globalThis.fetch }} [options]
 */
export function accountChanges({ fetch: fetchImpl = globalThis.fetch } = {}) {
  const at = id => `/api/documents/${encodeURIComponent(id)}`;
  return {
    /** @returns {Promise<{ link: string, shared: boolean }>} */
    async share(id, shared) {
      const response = await fetchImpl(`${at(id)}/share`, { method: "POST", credentials: "same-origin",
        headers: { "content-type": "application/json", ...CHANGE }, body: JSON.stringify({ shared }) });
      if (!response.ok) throw await refusal(response, shared ? "sharing it" : "stopping its share");
      const read = await response.json();
      return { link: String(read.link ?? ""), shared: read.shared === true };
    },
    async remove(id) {
      const response = await fetchImpl(at(id), { method: "DELETE", credentials: "same-origin", headers: CHANGE });
      if (!response.ok) throw await refusal(response, "deleting it");
    },
  };
}

/**
 * The guide to connecting an agent the static site keeps (`/site/connect.json`), as its text, or null where the
 * service keeps none.
 * @param {{ fetch?: typeof globalThis.fetch, signal?: AbortSignal }} [options]
 */
export async function readGuideText({ fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const response = await fetchImpl(GUIDE_PATH, { credentials: "same-origin", signal });
  return response.ok ? response.text() : null;
}
