/**
 * The hosted service's home, as the viewer's home reads it: its `/home` page, the documents of the account the browser
 * is signed in to, flat and the last changed first (no projects: an account's files are in no folders), each opening
 * at its own page (`/d/<id>`); the account itself (`/v1/account`), for the panel's foot; and what the home does to a
 * document, through the service's own routes for the browser. Everything is read from the page's own origin with the
 * session's cookie, the only credential the page has, on the routes that take it for a read (`GET /v1/documents`,
 * `GET /v1/account`).
 *
 * A change is the browser's to make only where the service takes the session for one: its account page's forms
 * (`POST /account`, a file's or a share's delete) and signing out (`POST /signout`), each answered for the session only
 * where the request's `Origin` is the service's own. The viewer's page sends no referrer (`Referrer-Policy:
 * no-referrer`), under which a browser sends such a request with `Origin: null`; each is sent with the referrer policy
 * `same-origin`, which keeps the page's own origin in it and tells no other site anything. The home asks before either
 * delete (`LibraryAction.confirm`), and reads its list again after.
 */
import { serverErrorMessage } from "@cad/core/client";
import { SIGNED_OUT } from "./hosted.js";

/** The home's address on the service. */
export const HOME_PATH = "/home";
/** How often a home in view asks whether its list changed (a model built or pushed meanwhile). */
export const HOME_POLL_MS = 30_000;

/**
 * Whether this page is the hosted service's home: its `/home`, which the service marks (`<meta name="cad-page"
 * content="home">`), since an engine serves its own page at any path of one segment.
 */
export function isHostedHome(location = window.location, page = document) {
  return location.pathname === HOME_PATH && Boolean(page.querySelector('meta[name="cad-page"][content="home"]'));
}

/** Where the home sends a browser no longer signed in: the sign-in page, which comes back to `next`. */
export function signinFor(next, origin = window.location.origin) {
  const url = new URL("/signin", origin);
  url.searchParams.set("next", next);
  return url.href;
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

const signedOut = () => Object.assign(new Error("Sign in to see your models."), { code: SIGNED_OUT, status: 401 });

/** Seconds since the epoch of the service's time (`2026-01-01T00:00:00Z`); null for none. */
const seconds = value => {
  const time = Date.parse(value ?? "");
  return Number.isFinite(time) ? Math.floor(time / 1000) : null;
};

/**
 * A row of the home (`HomeRow`) of an entry of `GET /v1/documents`: a document by its id, named by its name's last part
 * (its whole name its path), in no project, its revision its version, its size, and when it last changed; nothing the
 * service does not keep (when it was opened, a star, a picture, its parts).
 */
export function homeRowOf(entry) {
  return {
    id: entry.id, kind: entry.kind, name: String(entry.name).split("/").pop() || entry.name, path: entry.name, project: null,
    folder: false, gone: false, version: String(entry.revision), size: typeof entry.bytes === "number" ? entry.bytes : null,
    updated: seconds(entry.updated), opened: null, starred: false, picture: null, parts: null,
  };
}

/** What the list says, as one word: it moves whenever a document is made, changed, shared or deleted. */
function revisionOf(entries, more) {
  const text = JSON.stringify([more, entries.map(entry => [entry.id, entry.revision, entry.updated, entry.share?.id ?? null])]);
  let hash = 0x811c9dc5;
  for (let index = 0; index < text.length; index += 1) hash = Math.imul(hash ^ text.charCodeAt(index), 0x01000193) >>> 0;
  return `${entries.length}.${hash.toString(36)}`;
}

/** The page's own visibility, for a home that asks after its list only while it is seen. */
function pageVisibility() {
  const page = globalThis.document;
  if (typeof page?.addEventListener !== "function") return { visible: () => true, onChange: () => () => {} };
  return {
    visible: () => page.visibilityState !== "hidden",
    onChange(listener) { page.addEventListener("visibilitychange", listener); return () => page.removeEventListener("visibilitychange", listener); },
  };
}

const NONE = Object.freeze({ pick: false, pickAny: false, reveal: false, link: false, activity: false });
/** The service as a workspace's server: no engine of this computer behind it, and nothing of one offered. */
const SERVER = Object.freeze({ instance: "", identityToken: "", release: "", update: null, notices: [], platform: "linux", home: "", start: "", capabilities: NONE });
const refuse = what => async () => { throw new Error(`${what} is not offered here.`); };

/**
 * The viewer's workspace (`@cad/core/client`'s `Workspace`) over the hosted service's account: its home is one place,
 * Recents' read, the account's documents (`GET /v1/documents`: its first page, the newest 200, `truncated` where more
 * follow), each a row of `homeRowOf`; Starred and the projects are empty, and nothing on this computer is reached (no
 * chooser, no file manager, no link). While a watch names Recents and the page is seen, the list is asked for every
 * `every` ms and as soon as the page is seen again, and a new revision of it is said; `changed()` says one at once,
 * after the home changed it. A 401 is the browser signed out: `onSignedOut` is told, and the read fails with SIGNED_OUT.
 * `entry(id)`: the service's own entry of a listed document (its share among it).
 * @param {{ fetch?: typeof globalThis.fetch, origin?: string, every?: number,
 *   visibility?: { visible(): boolean, onChange(listener: () => void): () => void }, onSignedOut?: () => void }} [options]
 */
export function hostedWorkspace({ fetch: fetchImpl = globalThis.fetch, origin = window.location.origin, every = HOME_POLL_MS,
  visibility = pageVisibility(), onSignedOut = () => {} } = {}) {
  const entries = new Map();
  let changes = 0;
  const watchers = new Set();
  let timer = null;
  let stopSeeing = null;

  async function list({ signal } = {}) {
    const response = await fetchImpl(new URL("/v1/documents", origin).href, { credentials: "same-origin", cache: "no-store",
      referrerPolicy: "no-referrer", signal });
    if (response.status === 401) { onSignedOut(); throw signedOut(); }
    if (!response.ok) throw await refusal(response, "the list of your models");
    const { documents = [], next = null } = await response.json();
    entries.clear();
    for (const entry of documents) entries.set(entry.id, entry);
    return { rows: documents.map(homeRowOf), truncated: next !== null, revision: revisionOf(documents, next !== null) };
  }
  const empty = (place, q = null) => ({ place, q, rows: [], recent: [], projects: [], truncated: false, revision: q ? null : "none" });
  const tell = revision => { for (const watcher of [...watchers]) watcher({ type: "home", place: "recents", revision }); };
  async function poll() {
    timer = null;
    if (!watchers.size || !visibility.visible()) return;
    try { tell((await list()).revision); } catch { /* said by the next read */ }
    schedule();
  }
  function schedule() {
    if (timer === null && watchers.size && visibility.visible()) timer = setTimeout(() => { void poll(); }, every);
  }

  return {
    server: SERVER,
    async home(place, { signal, q } = {}) {
      if (place !== "recents") return empty(place, q || null);
      const read = await list({ signal });
      const words = String(q ?? "").trim().toLowerCase().split(/\s+/).filter(Boolean);
      const rows = words.length ? read.rows.filter(row => words.every(word => row.path.toLowerCase().includes(word))) : read.rows;
      return { place, q: words.length ? q : null, rows, recent: [], projects: [], truncated: read.truncated, revision: words.length ? null : read.revision };
    },
    picture: async () => null,
    // Nothing is kept of what the page did: the service keeps no picture, count or time a page opened a document.
    opened: refuse("Keeping when it was opened"),
    keepPicture: refuse("Keeping a picture"),
    count: refuse("Keeping a count"),
    star: refuse("Starring"),
    projects: { add: refuse("A project"), remove: refuse("A project") },
    pick: async () => null,
    reveal: refuse("Reveal"),
    openIn: { apps: refuse("Open in"), open: refuse("Open in") },
    link: refuse("A link"),
    settings: { read: refuse("Settings"), write: refuse("Settings") },
    engine: { read: async () => SERVER, update: refuse("An update"), dismissUpdate: refuse("An update") },
    activity() {},
    /**
     * @param {{ places?: readonly string[] }} watched
     * @param {(change: import("@cad/core/client").WorkspaceChange) => void} onChange
     */
    watch({ places = [] } = {}, onChange) {
      if (!places.includes("recents")) return () => {};
      watchers.add(onChange);
      if (!stopSeeing) {
        stopSeeing = visibility.onChange(() => {
          clearTimeout(timer);
          timer = null;
          if (visibility.visible()) void poll();
        });
      }
      schedule();
      return () => {
        watchers.delete(onChange);
        if (watchers.size) return;
        clearTimeout(timer);
        timer = null;
        stopSeeing?.();
        stopSeeing = null;
      };
    },
    /** The list changed (the home deleted a document, or a share): it is read again. */
    changed() { changes += 1; tell(`changed.${changes}`); },
    entry: id => entries.get(id) ?? null,
  };
}

/**
 * The account the browser is signed in to (`GET /v1/account`), as the panel's foot shows it (`AccountPort`): its
 * name and email, this month's machine time and what it keeps against its plan's limits, and its own page; signing out
 * is `signOut`'s. A 401 is SIGNED_OUT.
 */
/**
 * @param {{ fetch?: typeof globalThis.fetch, origin?: string, signal?: AbortSignal }} [options]
 * @returns {Promise<Omit<import("@cad/ui/host").AccountPort, "signOut">>}
 */
export async function readAccount({ fetch: fetchImpl = globalThis.fetch, origin = window.location.origin, signal } = {}) {
  const response = await fetchImpl(new URL("/v1/account", origin).href, { credentials: "same-origin", cache: "no-store",
    referrerPolicy: "no-referrer", signal });
  if (response.status === 401) throw signedOut();
  if (!response.ok) throw await refusal(response, "the account's request");
  const account = await response.json();
  return {
    name: typeof account.name === "string" ? account.name : "", email: String(account.email ?? ""),
    usage: [
      { id: /** @type {const} */ ("time"), used: Number(account.usage?.builder_seconds) || 0, limit: Number(account.limits?.builder_seconds) || 0 },
      { id: /** @type {const} */ ("storage"), used: Number(account.usage?.stored_bytes) || 0, limit: Number(account.limits?.stored_bytes) || 0 },
    ],
    manage: "/account",
  };
}

/** A change posted as the service's own page posts it (see the module): its fields, from this page's origin. */
function posted(fetchImpl, origin, path, fields = {}) {
  return fetchImpl(new URL(path, origin).href, { method: "POST", credentials: "same-origin", referrerPolicy: "same-origin",
    headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams(fields).toString() });
}

/**
 * Signs out as the account page's Sign out does (`POST /signout`), then goes to the sign-in page (`go`).
 */
export async function signOut({ fetch: fetchImpl = globalThis.fetch, origin = window.location.origin, go = href => window.location.assign(href) } = {}) {
  const response = await posted(fetchImpl, origin, "/signout");
  if (!response.ok) throw await refusal(response, "signing out");
  go(new URL("/signin", origin).href);
}

/**
 * What the home does to a document of the account, as the account page's forms do it (`POST /account`): delete the
 * document (`delete-file`, every revision and its share) or its share (`delete-share`). The service answers either with
 * its page; sent back to sign in instead (the session gone), it is SIGNED_OUT.
 */
export function hostedChanges({ fetch: fetchImpl = globalThis.fetch, origin = window.location.origin } = {}) {
  const change = async fields => {
    const response = await posted(fetchImpl, origin, "/account", fields);
    if (response.redirected && new URL(response.url).pathname === "/signin") throw signedOut();
    if (!response.ok) throw await refusal(response, "the change");
  };
  return {
    deleteDocument: id => change({ action: "delete-file", id }),
    deleteShare: id => change({ action: "delete-share", id }),
  };
}
