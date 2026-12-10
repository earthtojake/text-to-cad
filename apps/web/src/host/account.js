/**
 * The page on a service whose documents are a signed-in account's (its workspace has an `account`: `GET /api/server`'s
 * `features.account`, `docs/design/wire-format.md`). What the page does there is the workspace's member
 * (`@cad/core/client`'s `Workspace.account`: who is signed in, its addresses, a document's share); what is the
 * browser's own is here: a read the service answers 401 (a session that ended, a document no longer shared) sends the
 * browser to sign in, and back to the address it was at; from the account's home, to the home's address again, which
 * the service answers a browser signed in to no one with its front page (`signinOnRefusal`): what decides it is the
 * answer, not the page.
 */

/** The address the page is at, as sign-in comes back to it: its path and query (never its hash). */
export function hereAddress(location = globalThis.location) {
  return `${location.pathname}${location.search}`;
}

// The reads whose 401 means the browser is signed in to no one the page may show: the home's, and a document's own.
const ACCOUNT_READ = /^\/api\/(?:home|documents\/[^/?]+)$/;

/**
 * `fetch`, but where the service's documents are an account's (`account()` answers the workspace's member, once the
 * service has said what it is; null on a computer's, where every answer is the caller's), a read of the home or of a
 * document the service answers 401 sends the browser to sign in and back (`go(account.signin(where()))`), or from the
 * account's home to the home again (`go(account.home)`, where the service shows a browser signed in to no one its
 * front page), the page staying as it is until it leaves. Every other answer, a visitor's refused settings among
 * them, is the caller's.
 * @param {typeof globalThis.fetch} fetchImpl
 * @param {{ account?: () => (import("@cad/core/client").WorkspaceAccount | null) | Promise<import("@cad/core/client").WorkspaceAccount | null>,
 *   go?: (href: string) => void, where?: () => string, origin?: string }} [options]
 * @returns {typeof globalThis.fetch}
 */
export function signinOnRefusal(fetchImpl, { account = () => null, go = href => globalThis.location.assign(href), where = () => hereAddress(),
  origin = globalThis.location?.origin ?? "" } = {}) {
  let going = false;
  return async (input, init) => {
    const response = await fetchImpl(input, init);
    if (response.status !== 401 || going || (init?.method && init.method.toUpperCase() !== "GET")) return response;
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, origin || "http://page.invalid");
    if (!ACCOUNT_READ.test(url.pathname)) return response;
    const of = await Promise.resolve(account()).catch(() => null);
    if (of && !going) {
      going = true;
      const here = where();
      go(here.split("?")[0] === of.home ? of.home : of.signin(here));
    }
    return response;
  };
}
