// THE origin of the viewer backend this surface talks to.
//
// The standalone app is served BY that backend, so every call it makes is a
// root-relative `/api/v1/...` URL and the origin is the
// empty string — same origin, exactly what shipped before this module existed.
// A host that embeds the viewer (one that spawns `cad viewer --api-only`
// per project root, say) is served from somewhere else
// entirely, so it hands the surface an absolute origin
// ("http://127.0.0.1:3250") and every backend URL is built against it.
//
// One value, one join. Nothing downstream concatenates an origin by hand:
// worker fetches included, a URL is either produced here or produced by
// resolving against a URL that was.

const ABSOLUTE_URL_PATTERN = /^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//u;

/** @param {unknown} value @returns {string} */
export function normalizeViewerOrigin(value) {
  const text = String(value ?? "").trim();
  if (!text) {
    return "";
  }
  return text.replace(/\/+$/u, "");
}

/** @param {unknown} value @returns {boolean} */
export function isAbsoluteViewerUrl(value) {
  return ABSOLUTE_URL_PATTERN.test(String(value ?? "").trim());
}

// Join a root-relative backend path onto the origin. An empty origin returns
// the path untouched (the standalone app's every URL), and an already-absolute
// URL is returned as-is so applying the origin twice is a no-op.
/** @param {unknown} origin @param {unknown} path @returns {string} */
export function viewerOriginUrl(origin, path) {
  const normalizedOrigin = normalizeViewerOrigin(origin);
  const normalizedPath = String(path ?? "").trim();
  if (!normalizedOrigin || !normalizedPath || isAbsoluteViewerUrl(normalizedPath)) {
    return normalizedPath;
  }
  return `${normalizedOrigin}${normalizedPath.startsWith("/") ? "" : "/"}${normalizedPath}`;
}
