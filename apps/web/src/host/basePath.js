/**
 * The path the viewer is served under, with its trailing `/`: `/` where it is served at the origin's
 * root, `/cad-viewer/` where a deployment's own proxy serves it under a sub-path.
 *
 * The server writes it into the page as `<base href>` (`cad_server.viewer.http_app._serve_page`),
 * which is the one thing a build cannot know: the same bundle is served at `/` on a person's machine
 * and at `/cad-viewer/` behind a proxy. Every address the page's client builds starts here, so the
 * proxy forwards what the page asks for instead of rewriting the bundle it serves.
 *
 * Read from the element, never from `document.baseURI`: that is the page's own address when no
 * `<base>` is set, so a document at `/<id>` would name its own id as the base.
 */
const ROOT = "/";

/** @param {Document} [page] @returns {string} */
export function viewerBase(page = globalThis.document) {
  try {
    const declared = page?.querySelector?.("base[href]")?.getAttribute?.("href");
    if (!declared) return ROOT;
    const path = new URL(declared, page.baseURI || "http://cad.local/").pathname;
    return path.endsWith("/") ? path : `${path}/`;
  } catch {
    return ROOT;
  }
}

/**
 * `path` under the viewer's base: the root-relative address the page asks for. An already-absolute
 * URL is returned as it is, so applying the base twice is a no-op.
 *
 * @param {string} path @param {string} [base] @returns {string}
 */
export function underBase(path, base = viewerBase()) {
  const target = String(path ?? "").trim();
  if (!target) return base && base !== ROOT ? base.replace(/\/+$/u, "") || ROOT : ROOT;
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//u.test(target)) return target;
  const prefix = base && base !== ROOT ? base.replace(/\/+$/u, "") : "";
  return `${prefix}/${target.replace(/^\/+/u, "")}`;
}
