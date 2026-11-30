// Resolving a file's relative reference (a GLB's texture or buffer) against the URL the file
// came from.
//
// The Viewer serves a file as `/api/v1/local/files?path=<absolute path>`, so the file the reference
// is relative to lives in the QUERY, not the path. Resolving `textures/skin.png` against that URL
// the ordinary way gives `/api/v1/local/textures/skin.png`, which the backend does not serve. The
// reference has to be resolved against the `path` parameter and written back into a fresh
// `/api/v1/local/files` URL. (A robot's link meshes are named by the URLs cadgen minted for them and
// never resolved here.)

/** Where the viewer's engine serves a CAD file by its absolute path (`?path=`). */
export const FILES_ROUTE = "/api/v1/local/files";

function normalizeAbsoluteUrl(url) {
  if (url instanceof URL) {
    return url.toString();
  }
  return new URL(String(url || "/"), globalThis.window?.location?.href || "http://localhost/").toString();
}

// Collapse `.` and `..` by hand: these are filesystem refs carried in a query parameter, not
// URL path segments, so the URL parser never sees them.
function normalizeFileRefSegments(value) {
  const rawValue = String(value || "").replace(/\\/g, "/");
  const absolute = rawValue.startsWith("/");
  const parts = [];
  for (const part of rawValue.split("/")) {
    if (!part || part === ".") {
      continue;
    }
    if (part === "..") {
      if (parts.length && parts[parts.length - 1] !== "..") {
        parts.pop();
      } else if (!absolute) {
        parts.push(part);
      }
      continue;
    }
    parts.push(part);
  }
  return `${absolute ? "/" : ""}${parts.join("/")}`;
}

function dirnameFileRef(value) {
  const normalized = String(value || "").replace(/\\/g, "/");
  const index = normalized.lastIndexOf("/");
  return index >= 0 ? normalized.slice(0, index + 1) : "";
}

function decoded(value) {
  try {
    return decodeURIComponent(value);
  } catch {
    return value;
  }
}

// `package://NAME/rest` names a file of ROS package NAME, and a package is a folder named for
// it: the nearest folder of that name above the description is the package root. That is how a
// description inside its own package (`NAME/urdf/robot.urdf` beside `NAME/meshes/`) finds its
// meshes. "" when no folder above it has that name.
function packageFileRef(sourceFileRef, reference) {
  const match = /^package:\/\/([^/]+)\/(.+)$/i.exec(reference);
  if (!match) {
    return "";
  }
  const folders = dirnameFileRef(String(sourceFileRef || "").replace(/\\/g, "/")).split("/");
  const at = folders.lastIndexOf(decoded(match[1]));
  if (at < 0) {
    return "";
  }
  const root = normalizeFileRefSegments(folders.slice(0, at + 1).join("/"));
  const resolved = normalizeFileRefSegments(`${root}/${decoded(match[2])}`);
  // `..` in the rest may not climb out of the package.
  return resolved.startsWith(`${root}/`) ? resolved : "";
}

// `file:///abs/path` is that absolute path; `file:///C:/abs/path` is `C:/abs/path`.
function fileUriFileRef(reference) {
  const match = /^file:\/\/(?:localhost)?(\/[^?#]*)$/i.exec(reference);
  if (!match) {
    return "";
  }
  const path = decoded(match[1]);
  return normalizeFileRefSegments(/^\/[a-z]:\//i.test(path) ? path.slice(1) : path);
}

export function resolveLocalAssetFileRef(sourceFileRef, reference) {
  const rawReference = String(reference || "").trim();
  if (/^package:\/\//i.test(rawReference)) {
    return packageFileRef(sourceFileRef, rawReference);
  }
  if (/^file:/i.test(rawReference)) {
    return fileUriFileRef(rawReference);
  }
  if (!rawReference || /^[a-z][a-z0-9+.-]*:/i.test(rawReference)) {
    return "";
  }
  if (rawReference.startsWith("/")) {
    return normalizeFileRefSegments(rawReference);
  }
  return normalizeFileRefSegments(`${dirnameFileRef(sourceFileRef)}${rawReference}`);
}

// A robot's file an engine sends by its name in the robot's listing (`<api>/source?name=<name>`): the name, a path from
// the description's folder, is in the query too.
const ROBOT_SOURCE = /^\/api\/v1\/documents\/(?:urdf|srdf)\/[^/]+\/source$/;

/** The same route's URL for the file `reference` names beside a robot's file the engine sends by its name, or "" for
 * a reference that leaves that file's folder or names another host: the engine sends only the names it lists. */
function robotSourceUrl(reference, source, sourceUrl) {
  const name = source.searchParams.get("name") || "";
  const rawReference = String(reference || "").trim();
  if (!rawReference || /^[a-z][a-z0-9+.-]*:/i.test(rawReference) || rawReference.startsWith("/")) return "";
  const folder = dirnameFileRef(name);
  const joined = normalizeFileRefSegments(`${folder}${decoded(rawReference.split(/[?#]/)[0])}`);
  if (!joined || (folder && !joined.startsWith(normalizeFileRefSegments(folder) + "/")) || (!folder && joined.startsWith(".."))) return "";
  const route = `${source.pathname}?name=${encodeURIComponent(joined)}`;
  return /^[a-z][a-z0-9+.-]*:\/\//i.test(String(sourceUrl)) ? `${source.origin}${route}` : route;
}

/** The files route's URL (`FILES_ROUTE`) for a file named relative to one served from it, or "" when
 * the source did not come from it (a plain static host, a test fixture). A robot's file sent by its name
 * (`<api>/source?name=`) names a file beside it by the same route. */
export function resolveCadAssetMeshUrl(reference, sourceUrl) {
  const source = new URL(normalizeAbsoluteUrl(sourceUrl));
  if (ROBOT_SOURCE.test(source.pathname) && source.searchParams.has("name")) {
    return robotSourceUrl(reference, source, sourceUrl);
  }
  if (source.pathname !== FILES_ROUTE) {
    return "";
  }
  const sourceFileRef = source.searchParams.get("path") || "";
  const meshFileRef = resolveLocalAssetFileRef(sourceFileRef, reference);
  const rawReference = String(reference || "").trim();
  if (!meshFileRef && /^package:\/\//i.test(rawReference)) {
    // Resolved against the server's root instead, the request fetched the page itself, and the
    // robot failed as a corrupt mesh ("Invalid typed array length"), naming nothing.
    const name = decoded(rawReference.slice("package://".length).split("/")[0]);
    throw new Error(`Mesh ${rawReference}: no folder named “${name}” holds ${sourceFileRef}, so its package `
      + "cannot be found. Keep the description inside its package folder, or name the mesh by a path relative to the description.");
  }
  if (!meshFileRef) {
    return "";
  }
  const resolved = new URL(FILES_ROUTE, source);
  resolved.searchParams.set("path", meshFileRef);
  // Carry the cache-busting `v` (and anything else) so a mesh is versioned with its robot.
  for (const [key, value] of source.searchParams.entries()) {
    if (key !== "path") {
      resolved.searchParams.set(key, value);
    }
  }
  return /^[a-z][a-z0-9+.-]*:\/\//i.test(String(sourceUrl)) ? resolved.href : `${resolved.pathname}${resolved.search}`;
}
