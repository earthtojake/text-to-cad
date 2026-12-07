/**
 * The hosted service this page was served by, at its page `/p/<id>` (a document of the account the browser is signed
 * in to, or a share, as the service marks the page), read at its API on the page's own origin and nowhere else: what `@cad/core/client`'s
 * `openHosted` reads a revision with (`hostedService`). A document's reads carry the browser's session cookie, the
 * only credential the page has (`/v1/documents/<id>/manifest` and its packs); a share's carry none
 * (`/v1/shares/<id>` and its packs). A manifest is asked for never from a cache and, where the page holds a revision,
 * with that revision (`If-None-Match`), which the service answers 304 while it is current; a pack as the browser's cache
 * keeps it, as a pack never changes under its name. What the bytes are, and how they open, is `openHosted`'s.
 */
import { createDerivedClient, readHostedAddress, serverErrorMessage } from "@cad/core/client";

/** A document or share the service has none of: its answer was 404. */
export const SHARE_GONE = "share-gone";

/** The service's own mark, which its pages' navbar draws as its logo (`ViewerHost.mark`, 16px), and the icon its pages
 * name for a browser's tab: files the service serves (`/brand/`). */
export const HOSTED_MARK = "/brand/cadfun-mark-small.svg";
export const HOSTED_ICON = "/brand/favicon.svg";

/** A document's read the service refused for want of a session (401): the browser is not signed in, or no longer. */
export const SIGNED_OUT = "hosted-signed-out";

/**
 * The hosted service's document or share this page is (`{ kind, id }`), or null for any other page: its address,
 * `/p/<id>`, as the kind the service marked the page (`<meta name="cad-page" content="document">`, `content="share"`,
 * which it writes in the page's head: `readHostedAddress`). An engine serves its own page of a document at `/p/<id>`
 * too, and marks none: the mark tells them apart, never the address or the form of an id.
 */
export function readHostedPage(location = window.location, page = document) {
  return readHostedAddress(location.href, page.querySelector('meta[name="cad-page"]')?.getAttribute("content"));
}

/** The page of `address` (`{ id }`, a document's or a share's) on `origin` (the page's own): `<origin>/p/<id>`. */
export function hostedLink({ id }, origin = window.location.origin) {
  return new URL(`/p/${encodeURIComponent(id)}`, origin).href;
}

/** The API of `address` on `origin`: a document's `/v1/documents/<id>`, a share's `/v1/shares/<id>`. */
export function hostedApiUrl({ kind, id }, origin = window.location.origin) {
  return new URL(`/v1/${kind === "share" ? "shares" : "documents"}/${encodeURIComponent(id)}`, origin).href;
}

/** The files' zip of `address` on `origin`: a share's `/p/<id>.zip`, a document's `/v1/documents/<id>/zip` (its
 * current revision's, read with the session). */
export function hostedFilesUrl({ kind, id }, origin = window.location.origin) {
  return kind === "share" ? new URL(`/p/${encodeURIComponent(id)}.zip`, origin).href : `${hostedApiUrl({ kind, id }, origin)}/zip`;
}

/** Where a document's page sends a browser not signed in: the sign-in page, which comes back to it. */
export function signinUrl(address, origin = window.location.origin) {
  const url = new URL("/signin", origin);
  url.searchParams.set("next", new URL(hostedLink(address, origin)).pathname);
  return url.href;
}

/**
 * What a prompt from the page names the model by, as the viewer host's `promptSubject`: its page's link, which `cad
 * clone` takes (a share's from anyone, a document's from its owner, signed in), never the page's own name for it.
 * @returns {import("@cad/ui/host").PromptSubject}
 */
export function hostedPromptSubject(address, origin = window.location.origin) {
  return { resource: { kind: "url", url: hostedLink(address, origin) } };
}

/** A refusal the service answered, in its own words where it said any: its `hint` (`{"error": <word>, "hint"}`). */
async function refusal(response, what) {
  let said = "";
  try {
    const payload = await response.json();
    said = typeof payload?.hint === "string" && payload.hint.trim() ? payload.hint.trim() : serverErrorMessage(payload);
  } catch { said = ""; }
  return Object.assign(new Error(`The service answered ${response.status} to ${what}${said ? `: ${said}` : "."}`), { status: response.status });
}

/**
 * The service's reads of `address` (`HostedService`): the current revision's manifest, its bytes and the revision it
 * is (`Cad-Revision`, else the `ETag`'s), or null where it is `revision`, the one the page holds (304); a 404 is
 * SHARE_GONE (deleted, or a document no account of this browser's owns), a document's 401 SIGNED_OUT; one pack; and
 * the store of a revision's pieces, what a page reads of its .xbf (`<api>/pieces?revision=`, read-only).
 * Any other refusal is an error with its `status`, and a network failure is the fetch's own.
 * @param {import("@cad/core/client").HostedAddress} address
 * @param {{ fetch?: typeof globalThis.fetch, origin?: string }} [options]
 * @returns {import("@cad/core/client").HostedService}
 */
export function hostedService(address, { fetch: fetchImpl = globalThis.fetch, origin } = {}) {
  const api = hostedApiUrl(address, origin);
  const document = address.kind === "document";
  // A document's reads are the account's: the session's cookie, on this origin alone. A share's carry nothing. Neither
  // tells anyone the page's address.
  const quiet = { credentials: document ? "same-origin" : "omit", referrerPolicy: "no-referrer" };
  const what = document ? "the document's request" : "the shared model's request";
  return {
    async manifest({ signal, revision } = {}) {
      const response = await fetchImpl(document ? `${api}/manifest` : api, { ...quiet, cache: "no-store", signal,
        ...(revision ? { headers: { "If-None-Match": `"${revision}"` } } : {}) });
      if (response.status === 304) return null;
      if (response.status === 404) {
        throw Object.assign(new Error(document ? "This file is not in your account." : "This shared model was deleted."),
          { code: SHARE_GONE, status: 404 });
      }
      if (document && response.status === 401) throw Object.assign(new Error("Sign in to see this file."), { code: SIGNED_OUT, status: 401 });
      if (!response.ok) throw await refusal(response, what);
      const named = response.headers.get("Cad-Revision") || /^(?:W\/)?"([^"]+)"$/.exec(response.headers.get("ETag") || "")?.[1] || "";
      if (!named) throw new Error(`The service named no revision in its answer to ${what}.`);
      return { revision: named, manifest: await response.arrayBuffer() };
    },
    async pack(pack, { signal } = {}) {
      const response = await fetchImpl(`${api}/packs/${encodeURIComponent(pack)}`, { ...quiet, signal });
      if (!response.ok) throw await refusal(response, `the request for a pack of ${document ? "the document" : "the shared model"}`);
      return response.arrayBuffer();
    },
    derived: (revision) => createDerivedClient({ url: `${api}/pieces?revision=${encodeURIComponent(revision)}`,
      fetch: fetchImpl, init: quiet, name: "service" }),
  };
}
