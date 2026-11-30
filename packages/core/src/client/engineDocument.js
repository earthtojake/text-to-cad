// A kernel document as an engine serves it (`engineDocument`): the source the page reads it by (`CadEngineDocument`),
// over the engine's routes for it. Its bytes are `<url>/source` (a STEP's the file itself, a model's its `.xbf`), read
// with the fetch the client sends every request with (the CAD app's goes over its tunnel, a range at a time); its next
// version is waited on at `<base>/api/v1/documents/<id>/version`, whose answer also says what only a live engine knows
// of that version (whether each parameter can be written back). Nothing else of the document is asked of an engine.

// `<base>/api/v1/documents/<kind>/<id>`: a document of one of the engine's kinds (`xbf`, `step`; a KiCad board's or
// schematic's, whose version is waited on alike: `kicadDocument.js`).
const DOC_PATH = /^((.*)\/api\/v1\/documents\/([a-z0-9_]+)\/([^/?#]+))\/?$/;
// How long a version request waits on the engine for a new version, in seconds (the engine caps it at 60).
export const XBF_VERSION_WAIT_SECONDS = 25;
// How many times a document's file is read before the page takes what it read: it changed while it was read.
const SOURCE_READS = 3;

/**
 * Where an engine's document is read: its kind's API URL -- on the engine's own port,
 * `http://127.0.0.1:<port>/api/v1/documents/<kind>/<id>`, or the page's origin,
 * `/api/v1/documents/<kind>/<id>` (resolved against the page) -- and the base every other read of
 * that engine is made under (`base`: the URL before `/api/v1`, the document's version at
 * `<base>/api/v1/documents/<id>/version`).
 * @param {string | { url: string }} value
 * @returns {{ url: string, origin: string, base: string, doc: string, kind: string }}
 */
export function xbfDocumentSource(value) {
  const text = String(typeof value === "string" ? value : value?.url || "").trim();
  const match = DOC_PATH.exec(text.split(/[?#]/)[0]);
  let parsed = null;
  try { parsed = match ? new URL(match[1], globalThis.location?.href) : null; } catch { /* not a URL here */ }
  if (!parsed) throw new Error(`an engine document is read from its API URL (…/api/v1/documents/<kind>/<id>), not ${JSON.stringify(text)}`);
  const url = parsed.href.replace(/\/$/, "");
  const at = url.lastIndexOf("/api/v1/documents/");
  const [kind, doc] = url.slice(at + "/api/v1/documents/".length).split("/");
  return { url, origin: parsed.origin, base: url.slice(0, at), doc: decodeURIComponent(doc), kind };
}

async function failure(response, what) {
  let detail = "";
  try { detail = (await response.json())?.error || ""; } catch { /* not JSON */ }
  // The engine's status rides on the error (`status`): a 404 is a document the engine no longer holds.
  return Object.assign(new Error(`${what}: the engine answered ${response.status}${detail ? ` (${detail})` : ""}`),
    { status: response.status });
}

/**
 * A served document's file's bytes, as its engine answers `GET <url>/source` (an `.xbf`, or a STEP's own), the version
 * they are of (its `x-cad-version`, what the engine's version route answers for them, and nothing else: the version is
 * never read off the validator) and their validator (its `etag`, which names the bytes themselves: what a ranged read
 * is assembled by, the CAD app's tunnel's, and what says whether they changed).
 * @returns {Promise<{ bytes: Uint8Array, version: string, validator: string }>}
 */
export async function readXbfSource(url, { fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const where = xbfDocumentSource(url);
  const response = await fetchImpl(`${where.url}/source`, { signal, cache: "no-store" });
  if (!response.ok) throw await failure(response, "the document's file");
  const version = (response.headers.get("x-cad-version") || "").trim().replace(/^"|"$/g, "");
  return { bytes: new Uint8Array(await response.arrayBuffer()), version, validator: response.headers.get("etag") || "" };
}

/**
 * An engine's document as the page reads it: its bytes and their version (`readXbfSource`), and what only the engine
 * knows of that version, which its version route answers at once (`parameters`: whether each can be written back).
 *
 * The bytes are the version their answer names (its `x-cad-version`, the file's as it was opened) only if the file was
 * not written while they were read: so the engine's version is asked after them, and bytes it does not name (the file
 * rewritten meanwhile, which may have torn them) are read again, as is a read the transport broke off (the CAD app's
 * tunnel ends one whose parts are of two bodies, by their `etag`, which names the bytes). The engine's version is its
 * file's time and size: a replacement that keeps both keeps the version, which this cannot see (nor does the version
 * wait wake for it). After `SOURCE_READS` the last bytes are taken without the facts: the next wait answers at once
 * with the version the engine has, which is read in turn.
 * @returns {Promise<{ bytes: Uint8Array, version: string, live: { parameters: object[] | null } | null, reads: number }>}
 */
export async function readEngineXbf(url, { fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  for (let reads = 1; ; reads += 1) {
    let source;
    try {
      source = await readXbfSource(url, { fetch: fetchImpl, signal });
    } catch (error) {
      // A body the transport broke off (it is not an answer of the engine's, which has a status) is read again.
      if (signal?.aborted || error?.status || !(error instanceof TypeError) || reads >= SOURCE_READS) throw error;
      continue;
    }
    const answer = await waitForXbfVersion(url, "", { wait: 0, fetch: fetchImpl, signal });
    const named = !source.version || !answer.version || answer.version === source.version;
    if (named || reads >= SOURCE_READS) {
      const version = source.version || answer.version;
      // (`stale`: the facts were of another version, so none are taken.)
      return { ...source, version, live: answer.version === version ? { parameters: answer.parameters } : { parameters: null, stale: true }, reads };
    }
  }
}

/**
 * Wait on the engine for a version of the document other than `after`: the engine answers at
 * once when it has one, else when one comes (a model built again, a file's bytes rewritten), else
 * after `wait` seconds with the same version. Given `progress` (the count of the document's build last heard), it answers too
 * when that count moves: a build writing the document reports its stage, or fails.
 * @returns {Promise<import("./types.js").CadVersionAnswer>}
 *   `building`: the last progress frame of the build of a model's document now (`progress.py`'s;
 *   a file's is always null: a file names no model);
 *   `failed`: the last build of it that failed, until one succeeds or another begins; `progress`:
 *   the count to wait past next; `parameters`: what the engine knows of each parameter of that version (whether it can
 *   write it back: `writable`, else `reason`; the file that declares it, `source`), null for a document with none.
 */
export async function waitForXbfVersion(source, after, { wait = XBF_VERSION_WAIT_SECONDS, progress = null, fetch: fetchImpl = globalThis.fetch, signal } = {}) {
  const where = xbfDocumentSource(source);
  const counted = Number.isInteger(progress) && progress >= 0 ? `&progress=${progress}` : "";
  const query = `after=${encodeURIComponent(after || "")}&wait=${encodeURIComponent(wait)}${counted}`;
  const response = await fetchImpl(`${where.base}/api/v1/documents/${encodeURIComponent(where.doc)}/version?${query}`,
    { signal, cache: "no-store" });
  if (!response.ok) throw await failure(response, "the document's version");
  const answer = await response.json();
  const record = value => (value && typeof value === "object" && !Array.isArray(value) ? value : null);
  return { version: String(answer?.version || ""), building: record(answer?.building),
    failed: record(answer?.failed), progress: Number.isInteger(answer?.progress) ? answer.progress : null,
    parameters: Array.isArray(answer?.parameters) ? answer.parameters : null };
}

/**
 * The source of an engine's document at `url` (its kind's API URL), every read of it made with `fetch`: `read` its
 * bytes with what the engine knows live of their version (`readEngineXbf`; with `live: false`, the bytes and their
 * version alone, for a reader that draws only the triangles), `next` the wait for the version after one
 * (`waitForXbfVersion`).
 * @param {{ url: string, fetch?: typeof fetch, core: object, name?: string, doc?: string, kind?: string }} options
 *   `doc` and `kind` as the engine named them, else as `url` spells them.
 * @returns {import("./types.js").CadEngineDocument}
 */
export function engineKernelDocument({ url, fetch: fetchImpl = globalThis.fetch, core, name = "", doc, kind }) {
  const where = xbfDocumentSource(url);
  return {
    doc: doc || where.doc,
    kind: kind || where.kind,
    name,
    core,
    read: ({ signal, live = true } = {}) => (live ? readEngineXbf(where.url, { fetch: fetchImpl, signal })
      : readXbfSource(where.url, { fetch: fetchImpl, signal })),
    next: (after, { signal, wait, progress } = {}) => waitForXbfVersion(where.url, after, { fetch: fetchImpl, signal, wait, progress }),
  };
}
