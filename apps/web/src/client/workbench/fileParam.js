/**
 * The document a page shows, in its URL's path: `/<id>` -- a document's id (`cad.engine.ids`): a
 * model's, or a file's, which the server derives from its canonical path and registers when a
 * launcher or the page opens it -- and `/` for the home. A path that names no id is the home.
 *
 * Behind a deployment's own proxy the page is served under a sub-path (`/cad-viewer/<id>`), so the id
 * is the path's LAST segment and everything before it is the base the page's client asks under
 * (`host/basePath.js`, the page's own `<base href>`).
 */
import { underBase } from "../../host/basePath.js";

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

/** The id the URL's path names, or null: the home. */
export function readDocumentId(pathname = window.location.pathname) {
  const segments = String(pathname || "").split("/").filter(Boolean);
  const last = segments[segments.length - 1] ?? "";
  return ID.test(last) ? last : null;
}

/** The file a developer's build opens by default (`VIEWER_DEFAULT_FILE`, an absolute path), or null. */
export function readDefaultFileParam() {
  return String(import.meta.env?.VIEWER_DEFAULT_FILE ?? "").trim() || null;
}

/**
 * The address of the document `id` (`""` or null: the home, the base itself), keeping the query the
 * page carries: a link to it opens in a new tab as this page would show it (the navbar's logo, Home,
 * links to `documentHref("")`).
 */
export function documentHref(id) {
  const rest = new URLSearchParams(window.location.search).toString();
  return `${underBase(id || "")}${rest ? `?${rest}` : ""}`;
}

/**
 * Name the document `id` in the URL (`""` or null is none: the home, the base itself), as a new
 * history entry or in place of this one. The query the page carries is kept.
 */
export function writeDocumentId(id, { history = "push" } = {}) {
  const next = `${documentHref(id)}${readDocumentId() === (id || null) ? window.location.hash : ""}`;
  if (next === `${window.location.pathname}${window.location.search}${window.location.hash}`) return;
  if (history === "push") window.history.pushState({}, "", next);
  else window.history.replaceState({}, "", next);
}
