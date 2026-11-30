import { createPersonSetting } from './personSetting.js';
import { DEFAULT_VIEWPORT_BACKGROUND, normalizeViewportBackground } from '../lib/viewportTheme.js';
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from '../lib/navigationGizmo.js';
import { createExportService } from './exports.js';
import { encodeBase64 } from './base64.js';
import { isEngineGone, isEngineRefused, requestViewerJson, ViewerRequestError } from "./request.js";
import { retainGlbMeshWorker } from '../lib/render/glbMeshWorkerClient.js';
import { retainStlMeshWorker } from '../lib/render/stlMeshWorkerClient.js';
import { applyViewerOriginToEntries, normalizeViewerOrigin, viewerOriginUrl } from './origin.js';
import { isDocumentId } from '../lib/cadRefs.js';
import { createHttpCadResourceProvider, scopeCadResources } from './resources.js';
import { createViewCore } from '../lib/xbf/viewCore.js';
import { createXbfCache } from '../lib/xbf/xbfCache.js';
import { xbfStem } from '../lib/xbf/xbfDocument.js';
import { engineKernelDocument, readXbfSource, waitForXbfVersion } from './engineDocument.js';
import { kicadDocument, KICAD_KINDS } from './kicadDocument.js';
import { robotDocument, ROBOT_KINDS } from './robotDocument.js';
export * from './origin.js';

/**
 * Where the view core's module is, beside the page every server of the viewer serves (the engine's, the share
 * service's, and the CAD app's through its tunnel): a manifest naming the module's file and its SHA-256 (`module`),
 * and the module, which reads an `.xbf` or a STEP and writes a STEP, an STL, a 3MF and a GLB, and draws a DXF. The engine serves them
 * from the cad-occt package (`cad_server/viewer/view_core.py`); the share service from the viewer's build, which puts
 * a copy there (`apps/web/scripts/viewcoreAssets.mjs`).
 */
export const VIEW_CORE_PATH = '/cad-occt/';

const hexOf = buffer => Array.from(new Uint8Array(buffer), byte => byte.toString(16).padStart(2, '0')).join('');

/**
 * The page's view core over `fetchImpl`, read under `origin`
 * (`VIEW_CORE_PATH`): the manifest when the first document opens, the module when the core is first asked something.
 * `keep`: the module's bytes are kept in the browser's store (`lib/xbf/xbfCache.js`), for a page whose fetch the
 * browser's HTTP cache does not see (the CAD app's, through its tunnel); a page that fetches it itself leaves that to
 * the browser, which keeps the module, and the code it compiled from it, by its immutable name.
 * @param {{ origin?: string, fetch?: typeof fetch, workers?: number, keep?: boolean }} options
 */
export function createViewCoreAt({ origin = '', fetch: fetchImpl = globalThis.fetch, workers, keep = false } = {}) {
  const at = path => viewerOriginUrl(normalizeViewerOrigin(origin), `${VIEW_CORE_PATH}${path}`);
  return createViewCore({
    ...(workers ? { workers } : {}),
    async load() {
      const response = await fetchImpl(at('manifest.json'), { cache: 'no-store' });
      if (!response.ok) throw new Error(`${VIEW_CORE_PATH}manifest.json answered ${response.status}: this build packages no view core`);
      const module = (await response.json())?.module;
      if (typeof module?.wasm !== 'string' || typeof module?.sha256 !== 'string') throw new Error('this build packages no view core module');
      // The module's digest names its build: a cache of what it derives is kept under it.
      const fetched = () => fetchImpl(at(module.wasm));
      if (!keep) return { id: module.sha256, wasm: fetched };
      return { id: module.sha256, async wasm() {
        const store = createXbfCache({ core: 'view-core-modules' });
        const held = await store.get('wasm', module.sha256).catch(() => undefined);
        // Kept bytes are taken only as the build the manifest names (a store torn or written by another page is not).
        if (held instanceof ArrayBuffer && hexOf(await crypto.subtle.digest('SHA-256', held)) === module.sha256) return held;
        const response = await fetched();
        if (!response.ok) return response;
        const bytes = await response.arrayBuffer();
        store.put('wasm', module.sha256, bytes);
        return bytes;
      } };
    },
  });
}

/**
 * @param {string} path
 * @param {{origin?: string, file?: string, params?: Record<string, string | number | boolean | null | undefined>}} options
 * @returns {string}
 */
export function cadApiUrl(path, { origin = '', file = '', params = {} } = {}) {
  const url = new URL(path, 'http://cad.local');
  if (file) url.searchParams.set('file', file);
  for (const [key, value] of Object.entries(params)) {
    if (value !== null && value !== undefined && String(value) !== '') url.searchParams.set(key, String(value));
  }
  return viewerOriginUrl(origin, `${url.pathname}${url.search}`);
}

function abortError() {
  return new DOMException('The operation was aborted.', 'AbortError');
}

// The longest an engine document's 202 (the engine still reading it) may have the client wait.
const ENGINE_RETRY_MAX_MS = 5000;
// How many times a KiCad project's files are listed and read before the page takes what it read: one changed as it was read.
const KICAD_READS = 3;

/** `ms` of waiting that `signal` ends early, as an AbortError. */
function pause(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(abortError()); return; }
    const done = () => { signal?.removeEventListener('abort', stop); resolve(); };
    const timer = setTimeout(done, ms);
    const stop = () => { clearTimeout(timer); reject(abortError()); };
    signal?.addEventListener('abort', stop, { once: true });
  });
}

// A file is named by its absolute path, `/`-separated on every platform; a document known by its id
// alone (a model's) by its id. A catalog row carries its document's id: rows join by it, so one
// file however its path is spelled (a symlink, a case variant) is one row.
const normalizedFile = (file) => String(file || '').replace(/\\/g, '/');
const entryKey = (entry) => entry.id || normalizedFile(entry.file);

/** Whether `error` says the file a view asked for is not there (`resolveEntry`). */
export function isMissingFileError(error) {
  return error?.code === 'cad-file-missing';
}

// A guarded JSON change: the viewer refuses a POST, PUT, PATCH or DELETE without its header (no
// cross-site form can send one).
const JSON_POST = Object.freeze({ 'content-type': 'application/json', 'x-cad-viewer': '1' });
// The engine's API (`cad_server/viewer/kinds.py`): every route the page calls is under it.
export const API = '/api/v1';

/**
 * Documents' envelopes (`GET /api/v1/documents/<id>`, `?path=`) as the catalog the client keeps: their
 * rows and, for the one asked for, its row's digest. A model's row carries the script that builds it
 * (the envelope's `source.path`) as `script`, and every row whether its source is on disk now
 * (`source.present`) as `sourcePresent`: a menu offers what acts on the source, disabled while it is gone.
 */
const scriptOf = (envelope) => (envelope?.source?.type === 'script' && typeof envelope.source.path === 'string' && envelope.source.path
  ? envelope.source.path : null);
const rowOfEnvelope = (envelope) => {
  if (!envelope?.entry) return envelope?.entry;
  const script = scriptOf(envelope);
  const present = envelope.source?.present;
  return script || typeof present === 'boolean'
    ? { ...envelope.entry, ...(script ? { script } : {}), ...(typeof present === 'boolean' ? { sourcePresent: present } : {}) }
    : envelope.entry;
};
const catalogOf = (envelopes) => ({ entries: envelopes.map(rowOfEnvelope).filter(Boolean),
  revision: envelopes.length === 1 ? envelopes[0]?.revision ?? '' : '' });
/**
 * A Recents row as the library reads it (`CadRecent`): the API names a row's document kind `kind`
 * and its record's (always `file`) `record`; the library's `kind` is the record's.
 */
export const libraryRow = (row) => ({ ...row, kind: row.record, documentKind: row.kind });
const libraryRows = (reply) => (Array.isArray(reply?.documents) ? reply.documents.map(libraryRow) : []);
/** Whether a change was refused because the engine holds no document by that name (`PATCH /api/v1/documents`' 400). */
const isNotHeld = (error) => error?.failure?.status === 400 && /^no document\b.*\bis held\b/i.test(String(error.failure.detail || ''));
const projectList = (reply) => (Array.isArray(reply?.projects) ? reply.projects : []);
/** One folder of a project as `GET /api/v1/projects/<id>` answers it, its documents' rows as the library reads them. */
const folderOf = (reply) => ({ project: reply?.project, path: typeof reply?.path === 'string' ? reply.path : '',
  folders: Array.isArray(reply?.folders) ? reply.folders : [], documents: libraryRows(reply), truncated: reply?.truncated === true });

/**
 * An explicit connection to a viewer, which serves files by absolute path. Its catalog holds
 * the files on screen, each read as it is asked for. Construction never starts requests.
 * @param {import("./types.js").CadClientOptions} options
 * @returns {import("./types.js").CadClient}
 */
export function createCadClient({ origin = '', fetch: fetchImpl = globalThis.fetch, pollIntervalMs = 2000, shouldPoll = () => true, resources: resourceProvider,
  viewCore = null, keepViewCore = false, kicadPlotter = null } = {}) {
  origin = normalizeViewerOrigin(origin);
  let disposed = false;
  // The view core every kernel document of this client is read by (made on its first document), its module beside the page.
  let core = viewCore;
  const coreOf = () => core || (core = createViewCoreAt({ origin, fetch: fetchImpl, keep: keepViewCore }));
  const resourceLifetime = new AbortController();
  const resources = scopeCadResources(resourceProvider || createHttpCadResourceProvider({ origin, fetch: fetchImpl }), resourceLifetime.signal);
  let snapshot = { entries: [], revision: 0, hydrated: false, refreshing: false, error: '', engineGone: false, engineRefused: false, catalogRevision: '' };
  const listeners = new Set();
  const requests = new Set();
  const sessions = new Set();
  let pollTimer = null;
  let refreshSequence = 0;
  // The newest answer applied for each file: an older one that lands later changes nothing.
  const publishedSequences = new Map();
  const activeFiles = new Map();
  // Each path a view asked for, and the id of the document the server answered it with.
  const aliases = new Map();
  // Why the server has no row for an id or a path it was asked for (the engine's words), and the path of the file
  // that is not there where it said one (`path`), by what was asked.
  const missing = new Map();
  let preferredFile = '';
  /** The key of the row `file` names: its document's id once the server said it. */
  const keyOf = (file) => (isDocumentId(file) ? file : aliases.get(normalizedFile(file)) || normalizedFile(file));
  /** The row of `file` in `entries`: by its document's id, else by the path it carries. */
  const rowOf = (entries, file) => entries.find((entry) => entryKey(entry) === keyOf(file))
    || entries.find((entry) => normalizedFile(entry.file) === normalizedFile(file));
  const pendingRefreshes = new Map();
  let server = null;

  function publish(patch) {
    if (disposed) return;
    snapshot = { ...snapshot, ...patch, revision: snapshot.revision + 1 };
    for (const listener of listeners) listener();
  }

  // One read of the person's settings, shared by all that read them (the language, the navigation, the grid,
  // the consent, What's new): kept until one of them changes or the person comes back to the page, when each reader
  // reads again -- this forgets it first, having listened first -- and they share the next. A read that fails
  // is not kept.
  let settingsRead = null;
  const forgetSettings = () => { settingsRead = null; };
  const page = typeof window !== 'undefined' ? window : null;
  // Display's Background, Navigation and Show grid, the person's for every CAD view: one live store each, read through the one
  // read above, on open and again as the person comes back to the page (`personSetting.js`).
  const background = createPersonSetting(readSettings, mode => changeSettings({ background: { mode } }, 'background'),
    settings => normalizeViewportBackground(settings.background?.mode), DEFAULT_VIEWPORT_BACKGROUND);
  const navigation = createPersonSetting(readSettings, gizmo => changeSettings({ navigation: { gizmo } }, 'navigation'),
    settings => normalizeNavigationGizmo(settings.navigation?.gizmo), DEFAULT_NAVIGATION_GIZMO);
  const grid = createPersonSetting(readSettings, show => changeSettings({ grid: { show } }, 'grid'),
    settings => settings.grid?.show !== false, true);
  function onSettingsFocus() {
    forgetSettings();
    background.refresh();
    navigation.refresh();
    grid.refresh();
  }
  page?.addEventListener?.('focus', onSettingsFocus);

  function readSettings() {
    if (settingsRead) return settingsRead;
    const read = request(`${API}/settings`, { operation: 'settings' });
    settingsRead = read;
    read.catch(() => { if (settingsRead === read) settingsRead = null; });
    return read;
  }

  /** A change of the person's settings: what any read sent before it said is over. */
  function changeSettings(body, operation) {
    forgetSettings();
    return request(`${API}/settings`, { method: 'PUT', headers: JSON_POST, body, operation }).finally(forgetSettings);
  }

  /**
   * A guarded POST of a model's parameters (`setModelParameters`, `previewModelParameters`): answered once the
   * engine's build has ended, so nothing bounds the wait. A refusal carries the engine's `code`
   * (`lib/xbf/xbfParameters.js`'s `PARAMETER_REFUSALS`) on the error raised, with its `hint`, the parameter's
   * `reason` and a failed build's whole words (`detail`); its message is the engine's own.
   */
  async function parameterRequest(path, body, signal, operation) {
    try {
      return await request(path, { method: 'POST', headers: JSON_POST, body, signal, operation });
    } catch (error) {
      const refusal = error?.failure?.payload;
      if (typeof refusal?.code !== 'string' || !refusal.code) throw error;
      throw Object.assign(new Error(error.failure.detail, { cause: error }), { code: refusal.code,
        hint: typeof refusal.hint === 'string' ? refusal.hint : '', ...(typeof refusal.reason === 'string' ? { reason: refusal.reason } : {}),
        ...(typeof refusal.detail === 'string' ? { detail: refusal.detail } : {}) });
    }
  }

  async function request(path, { signal, file = '', params = {}, method = 'GET', headers = {}, body, timeoutMs = 0, idempotent = false, operation = 'request' } = {}) {
    if (disposed || signal?.aborted) throw abortError();
    const controller = new AbortController();
    const abort = () => controller.abort(signal?.reason);
    signal?.addEventListener('abort', abort, { once: true });
    requests.add(controller);
    try {
      const payload = await requestViewerJson(cadApiUrl(path, { origin, file, params }), {
        method, headers, signal: controller.signal, cache: 'no-store',
        ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
      }, operation, { timeoutMs, idempotent, fetch: fetchImpl });
      if (disposed || controller.signal.aborted) throw abortError();
      return payload;
    } catch (error) {
      if (operation === 'catalog' && error?.failure?.kind === 'timeout') {
        throw new ViewerRequestError({ ...error.failure, detail: `Timed out loading CAD catalog after ${timeoutMs / 1000}s` }, error);
      }
      throw error;
    } finally {
      signal?.removeEventListener('abort', abort);
      requests.delete(controller);
    }
  }

  function publishCatalog(catalog, { sequence = ++refreshSequence, file = '' } = {}) {
    const asked = normalizedFile(file);
    if (sequence < (publishedSequences.get(asked) || 0)) return;
    publishedSequences.set(asked, sequence);
    const incoming = applyViewerOriginToEntries(catalog?.entries, origin);
    // The document the path asked for is the row the server answered: its id joins every spelling.
    if (asked && incoming.length === 1 && incoming[0].id && !isDocumentId(asked)) aliases.set(asked, incoming[0].id);
    // An id the engine no longer holds, or a path that answers no document (a file deleted or moved while it was on
    // screen): its row goes with it, so whatever shows it sees it gone.
    let gone = '';
    if (isDocumentId(asked)) {
      if (typeof catalog?.missing === 'string' && !incoming.length) {
        missing.set(asked, { detail: catalog.missing, path: typeof catalog.path === 'string' ? catalog.path : '' });
        gone = asked;
      } else missing.delete(asked);
    } else if (asked && Array.isArray(catalog?.entries)) {
      if (!incoming.length) {
        missing.set(asked, { detail: `File does not exist: ${asked}`, path: asked });
        gone = keyOf(asked);
      } else missing.delete(asked);
    }
    const answered = new Set(incoming.map(entryKey));
    // The catalog is the files on screen: an answer brings one, and keeps the others shown.
    const shown = new Set([...activeFiles.keys(), preferredFile].map(keyOf));
    const previous = new Map(snapshot.entries.map((entry) => [entryKey(entry), entry]));
    const entries = [
      ...snapshot.entries.filter((entry) => !answered.has(entryKey(entry)) && shown.has(entryKey(entry)) && entryKey(entry) !== gone
        && !(gone && !isDocumentId(asked) && normalizedFile(entry.file) === asked)),
      ...incoming.map((entry) => {
        const before = previous.get(entryKey(entry));
        return before && JSON.stringify(before) === JSON.stringify(entry) ? before : entry;
      }),
    ];
    // The server's digest of the catalog just applied: a host that watches for change compares it.
    const catalogRevision = typeof catalog?.revision === 'string' ? catalog.revision : snapshot.catalogRevision;
    const changed = entries.length !== snapshot.entries.length || entries.some((entry, index) => entry !== snapshot.entries[index]);
    if (changed || !snapshot.hydrated || snapshot.refreshing || snapshot.error || snapshot.engineGone || catalogRevision !== snapshot.catalogRevision) {
      publish({ entries: changed ? entries : snapshot.entries, hydrated: true, refreshing: false, error: '', engineGone: false, engineRefused: false, catalogRevision });
    }
  }

  async function refresh({ file = preferredFile, signal, markRefreshing = !snapshot.hydrated } = {}) {
    // A file-specific refresh must not inherit a different view's request or cancellation.
    if (!signal && pendingRefreshes.has(file)) return pendingRefreshes.get(file);
    const sequence = ++refreshSequence;
    if (markRefreshing) publish({ refreshing: true, error: '' });
    const work = (async () => {
      try {
        // A document named by its id is read by id (its envelope; an id no document has is a 404
        // saying why); a file by its path, which registers it.
        let catalog;
        if (isDocumentId(file)) {
          try {
            catalog = catalogOf([await request(`${API}/documents/${encodeURIComponent(file)}`, { signal, timeoutMs: 10_000, operation: 'catalog' })]);
          } catch (error) {
            const failure = error?.failure;
            if (failure?.status !== 404 || isEngineGone(error)) throw error;
            // The file the id named, where the server knows it: a page says that file is gone.
            catalog = { entries: [], revision: '', missing: failure.detail, path: failure.payload?.path };
          }
        } else {
          // The path rides in the query even empty: a page with no file asks the cheapest read there is.
          const reply = await request(`${API}/documents?path=${encodeURIComponent(file)}`, { signal, timeoutMs: 10_000, operation: 'catalog' });
          catalog = catalogOf(Array.isArray(reply?.documents) ? reply.documents : []);
        }
        publishCatalog(catalog, { sequence, file });
        return catalog;
      } catch (error) {
        if (!disposed && !signal?.aborted && error?.name !== 'AbortError' && sequence === refreshSequence) {
          publish({ hydrated: true, refreshing: false, error: error instanceof Error ? error.message : String(error),
            engineGone: isEngineGone(error), engineRefused: isEngineRefused(error) });
        }
        throw error;
      }
    })();
    if (!signal) {
      pendingRefreshes.set(file, work);
      void work.finally(() => { if (pendingRefreshes.get(file) === work) pendingRefreshes.delete(file); }).catch(() => {});
    }
    return work;
  }

  function stopPolling() {
    if (pollTimer !== null) clearTimeout(pollTimer);
    pollTimer = null;
  }
  function schedulePoll() {
    if (disposed || !listeners.size || pollTimer !== null || !(pollIntervalMs > 0)) return;
    pollTimer = setTimeout(async () => {
      pollTimer = null;
      // Keep the original interval cadence; a slow request is shared by refresh.
      schedulePoll();
      if (!shouldPoll()) return;
      // Read again the files on screen.
      const files = activeFiles.size ? [...activeFiles.keys()] : [preferredFile];
      for (const file of files) {
        if (disposed || !listeners.size) break;
        try { await refresh({ file, markRefreshing: false }); } catch { /* snapshot reports connection failures */ }
      }
    }, pollIntervalMs);
  }

  // Where each document a view reads is read (its kind's API, `/api/v1/documents/<kind>/<id>`), by
  // the path or the id the view names it by: the server's answer, once.
  const apis = new Map();
  // Each KiCad document's project files as last read, by its API: by name, the version and bytes, so a file the
  // engine lists at the version read before is not read again.
  const kicadFiles = new Map();
  // Each robot's descriptions as last read, by its API: by name, the version and bytes, so a description the engine
  // lists at the version read before is not read again.
  const robotFiles = new Map();

  /**
   * A KiCad document's project files as the engine has them now (`GET <api>/project`, then each file not held at its
   * version, `GET <api>/source?name=`), by their names relative to the document's folder: `{ path, files, version }`.
   * A file whose answer is not the version listed (it was written meanwhile) or that is gone has the listing asked
   * again; after `KICAD_READS` the files are taken as read, and the next version wait answers at once with the one
   * the engine has, which is read in turn.
   */
  async function readKicadProject(api, held, signal) {
    for (let reads = 1; ; reads += 1) {
      const listing = await request(`${api}/project`, { signal, timeoutMs: 10_000, operation: 'plotting' });
      const listed = Array.isArray(listing?.files) ? listing.files.filter(entry => typeof entry?.name === 'string' && entry.name) : [];
      if (!listed.length || typeof listing.document !== 'string') throw new Error('The engine listed no file of this document.');
      const files = new Map();
      let moved = false;
      for (const entry of listed) {
        const name = entry.name;
        const version = String(entry.version || '');
        const kept = held.get(name);
        if (kept && version && kept.version === version) { files.set(name, kept.bytes); continue; }
        const response = await fetchImpl(viewerOriginUrl(origin, `${api}/source?name=${encodeURIComponent(name)}`), { signal, cache: 'no-store' });
        if (!response.ok) {
          if (response.status === 404 && reads < KICAD_READS) { moved = true; break; }
          let said = '';
          try { said = (await response.json())?.error || ''; } catch { /* not JSON */ }
          throw Object.assign(new Error(`${name} could not be read: the engine answered ${response.status}${said ? ` (${said})` : ''}`), { status: response.status });
        }
        const bytes = new Uint8Array(await response.arrayBuffer());
        const sent = (response.headers.get('x-cad-version') || '').trim().replace(/^"|"$/g, '');
        if (sent && sent !== version) moved = true;
        held.set(name, { version: sent || version, bytes });
        files.set(name, bytes);
      }
      if (moved && reads < KICAD_READS) continue;
      for (const name of [...held.keys()]) if (!files.has(name)) held.delete(name);
      return { path: listing.document, files, version: String(listing.version || '') };
    }
  }
  /**
   * A robot's files as the engine has them now (`GET <api>/project`: every file the engine reads of it, wherever it
   * is on this computer, by its name from the description's folder, with its version, and what the page needs beside
   * them to find each file its description names), as a robot document
   * reads them (`robotDocument.js`): a file's bytes (`GET <api>/source?name=`) are read when the resolver asks for
   * them (a description), and a mesh file is named by its URL with its version in it, which its view reads when it
   * draws it. A description the engine lists at the version read before is not read again.
   */
  async function readRobotFiles(api, held, signal) {
    const listing = await request(`${api}/project`, { signal, timeoutMs: 10_000, operation: 'robot' });
    const listed = Array.isArray(listing?.files) ? listing.files.filter(entry => typeof entry?.name === 'string' && entry.name) : [];
    if (!listed.length || typeof listing.document !== 'string') throw new Error('The engine listed no file of this robot.');
    const versions = new Map(listed.map(entry => [entry.name, String(entry.version || '')]));
    for (const name of [...held.keys()]) if (!versions.has(name)) held.delete(name);
    const sourceOf = name => `${api}/source?name=${encodeURIComponent(name)}`;
    return {
      path: listing.document,
      version: String(listing.version || ''),
      names: [...versions.keys()],
      urdf: typeof listing.urdf === 'string' ? listing.urdf : null,
      packages: listing.packages && typeof listing.packages === 'object' ? listing.packages : null,
      references: listing.references && typeof listing.references === 'object' ? listing.references : null,
      unsent: Array.isArray(listing.unsent) ? listing.unsent.filter(name => typeof name === 'string') : [],
      async bytes(name, { signal: stop } = {}) {
        const version = versions.get(name);
        const kept = held.get(name);
        if (kept && version && kept.version === version) return kept.bytes;
        const response = await fetchImpl(viewerOriginUrl(origin, sourceOf(name)), { signal: stop, cache: 'no-store' });
        if (response.status === 404) return null;
        if (!response.ok) {
          let said = '';
          try { said = (await response.json())?.error || ''; } catch { /* not JSON */ }
          throw Object.assign(new Error(`${name} could not be read: the engine answered ${response.status}${said ? ` (${said})` : ''}`), { status: response.status });
        }
        const bytes = new Uint8Array(await response.arrayBuffer());
        const sent = (response.headers.get('x-cad-version') || '').trim().replace(/^"|"$/g, '');
        held.set(name, { version: sent || version, bytes });
        return bytes;
      },
      // A mesh file by its URL, its version in it: a mesh changed on disk is another URL, so it is read and decoded anew.
      url: name => `${sourceOf(name)}&version=${encodeURIComponent(versions.get(name) || '')}`,
    };
  }
  /** The API of the document `file` names: a file opened by its path (`POST /api/v1/documents`), an id's envelope. */
  async function documentApi(file, { signal, operation }) {
    const key = isDocumentId(file) ? file : normalizedFile(file);
    if (apis.has(key)) return apis.get(key);
    const reply = isDocumentId(file)
      ? await request(`${API}/documents/${encodeURIComponent(file)}`, { signal, timeoutMs: 10_000, operation })
      // An open is safe to give up on and ask again: its 10 s is the time the server may stay silent.
      : await request(`${API}/documents`, { method: 'POST', headers: JSON_POST, body: { path: file }, signal, operation,
        timeoutMs: 10_000, idempotent: true });
    apis.set(key, reply.api);
    return reply.api;
  }

  const client = {
    // An export is made by its document's route (`POST /api/v1/documents/<id>/exports`): a file
    // shown by its path is its row's document.
    exports: createExportService({ origin, fetch: fetchImpl,
      documentOf: (doc) => (isDocumentId(doc) ? doc : rowOf(snapshot.entries, doc)?.id || '') }),
    origin,
    resources,
    getSnapshot: () => snapshot,
    subscribe(listener) {
      if (disposed) throw new Error('This CAD client has been disposed.');
      listeners.add(listener);
      if (listeners.size === 1) {
        void refresh().catch(() => {});
        schedulePoll();
      }
      return () => { listeners.delete(listener); if (!listeners.size) stopPolling(); };
    },
    refresh,
    async resolveEntry(path, { signal } = {}) {
      preferredFile = path;
      let entry = rowOf(snapshot.entries, path);
      if (!entry) {
        await refresh({ file: path, signal });
        entry = rowOf(snapshot.entries, path);
      }
      if (signal?.aborted || disposed) throw abortError();
      if (!entry) {
        // An id the engine does not hold says why, in the engine's words.
        // The file that is not there, by its path, where the server named one (`path`: '' for an id nothing here knows).
        const gone = missing.get(path);
        throw Object.assign(new Error(gone?.detail || `File does not exist: ${path}`),
          { code: 'cad-file-missing', path: gone ? gone.path : isDocumentId(path) ? '' : normalizedFile(path) });
      }
      return entry;
    },
    // The row of the document `path` names (its path, or its id), joined by its document's id.
    entryOf(path) {
      return path ? rowOf(snapshot.entries, path) ?? null : null;
    },
    async serverInfo({ signal, fresh = false } = {}) {
      if (!server || fresh) {
        const next = await request(`${API}/server`, { signal, operation: 'server' });
        if (server && server.identityToken !== next.identityToken) {
          resources.invalidate();
          publish({});
        }
        server = next;
      }
      return server;
    },
    // What every CAD view on this machine shares, and the host's own effects, through this client's
    // fetch: the web page's own server, or the CAD app's through its tunnel. The home's library of
    // models and their pictures, the projects, Import with the desktop's chooser, Reveal, the person's
    // analytics answer and language, and whether a newer text-to-cad is out.
    recents({ signal } = {}) {
      return request(`${API}/documents`, { signal, operation: 'recents' }).then(libraryRows);
    },
    // A change to a document the engine holds no more (its file is gone: a 400, `no document <id> is held`) changes
    // nothing and is no failure to tell: the answer is the library as it now is, which lists the file no longer.
    changeRecents(change) {
      return request(`${API}/documents`, { method: 'PATCH', headers: JSON_POST, body: change, operation: 'recents' }).then(libraryRows, (error) => {
        if (!isNotHeld(error)) throw error;
        return client.recents();
      });
    },
    async keepThumbnail(png, path) {
      return client.changeRecents({ action: 'thumbnail', path, png: encodeBase64(new Uint8Array(await png.arrayBuffer())) });
    },
    async thumbnail(model, { signal } = {}) {
      // A document's picture, by its id; the picture's name (its content's) keeps an older one out of any cache.
      const response = await fetchImpl(client.thumbnailUrl(model), { signal, cache: 'no-store' });
      if (!response.ok) return null;
      return `data:image/png;base64,${encodeBase64(new Uint8Array(await response.arrayBuffer()))}`;
    },
    thumbnailUrl(model) {
      // Its one picture, the light viewport's, which the home shows in both themes.
      return cadApiUrl(`${API}/documents/${encodeURIComponent(model.id)}/thumbnail`, { origin, params: { v: model.thumbnail } });
    },
    pick({ folder = false, start = null, any = false } = {}) {
      // A file, or a folder (opening in `start` where one is named): the person's answer, or null. With `any`, the one
      // chooser of either where the server's computer has one (its `pickAny`): whichever was chosen, `{ path, folder }`.
      const body = any ? { any: true } : folder ? { folder: true, ...(start ? { start } : {}) } : {};
      return request(`${API}/local/pick`, { method: 'POST', headers: JSON_POST, body, operation: 'pick' })
        .then((reply) => !reply.path ? null : any ? { path: reply.path, folder: reply.folder === true } : reply.path);
    },
    // The projects (`GET /api/v1/projects`): folders a person opened as one, the latest activity first.
    projects({ signal } = {}) {
      return request(`${API}/projects`, { signal, operation: 'projects' }).then(projectList);
    },
    // One folder of a project (`GET /api/v1/projects/<id>?path=`, below its root; the root with none): its subfolders
    // and every file in it (rows as the library's, `libraryRow`; one that is no document has no `documentKind`); with
    // words (`q`), every file below it that holds them all. Each sent only when it says something.
    projectFolder(id, { signal, path = '', q = '' } = {}) {
      return request(`${API}/projects/${encodeURIComponent(id)}`, { signal, params: { path, q: q ? String(q).trim() : '' }, operation: 'projects' })
        .then(folderOf);
    },
    // A folder opened as a project, by its absolute path: `{ project, made }` (`made` false: it was one
    // already, or is inside one, which is the project answered).
    openProject(path) {
      return request(`${API}/projects`, { method: 'POST', headers: JSON_POST, body: { path }, operation: 'projects' })
        .then((reply) => ({ project: reply.project, made: reply.made === true }));
    },
    // A project forgotten (nothing in its folder changes): the projects as they now are.
    removeProject(id) {
      return request(`${API}/projects/${encodeURIComponent(id)}`, { method: 'DELETE', headers: { 'x-cad-viewer': '1' }, operation: 'projects' })
        .then(projectList);
    },
    async reveal(path) {
      const response = await fetchImpl(cadApiUrl(`${API}/local/reveal`, { origin }), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ path }) });
      if (!response.ok) {
        const detail = await response.json().catch(() => null);
        throw new Error(detail?.error || 'Could not reveal this file in the file manager.');
      }
    },
    // Open in: the files of a document (its source, a model's recorded exports) and the apps this
    // computer has for each (`GET /api/v1/local/open-in`), and one opened in one of them, or in the
    // OS's default for it (`POST /api/v1/local/open`, `app: "default"`). The server opens only a file it
    // knows for that document with an app of its own table.
    openInApps(id, { signal } = {}) {
      return request(`${API}/local/open-in`, { params: { id }, signal, timeoutMs: 10_000, operation: 'open-in' });
    },
    async openIn(id, target, app) {
      const response = await fetchImpl(cadApiUrl(`${API}/local/open`, { origin }), { method: 'POST', headers: JSON_POST, body: JSON.stringify({ id, target, app }) });
      if (!response.ok) {
        // The server's refusal, and what it says to do about it (`hint`) where it says so.
        const detail = await response.json().catch(() => null);
        // The engine's sentences rarely end in a stop: one that does not is parted from its hint by a semicolon.
        const said = [detail?.error, detail?.hint].filter((part) => typeof part === 'string' && part);
        throw new Error(said.reduce((whole, part) => `${whole}${/[.!?:;]$/.test(whole) ? ' ' : '; '}${part}`, said.shift() ?? '') || 'Could not open this file.');
      }
    },
    // The person's settings (`/api/v1/settings`): whether usage stats are shared, and the language.
    consent(share) {
      return (share === undefined ? readSettings() : changeSettings({ telemetry: { share } }, 'consent'))
        .then((settings) => settings.telemetry);
    },
    // The model area's Background, System (the default: the app's theme), Light or Dark: a live store (`personSetting.js`).
    background,
    language(locale) {
      return (locale === undefined ? readSettings() : changeSettings({ language: { locale } }, 'language'))
        .then((settings) => settings.language);
    },
    // How the person turns the camera: the control a 3D view's corner draws, the axis balls ("axes") or the
    // view cube ("cube"), a live store as the Background is. A server before it answers none: the axis balls.
    navigation,
    // Whether the person's 3D views show the floor grid (Display's Show grid), a live store as the Navigation is. A server
    // before it answers none: the grid shown.
    grid,
    // What's new: the releases whose notes the person has seen and the one the engine runs; with
    // `seen`, the releases to add (the server adds, never takes away). A server before it answers none.
    whatsNew(seen) {
      return (seen === undefined ? readSettings() : changeSettings({ whats_new: { seen } }, 'whats-new'))
        .then((settings) => settings.whats_new ?? null);
    },
    // A fresh link for the page's own address (`GET /api/v1/local/link`): `{ link, expires }`.
    link() {
      return request(`${API}/local/link`, { operation: 'link' });
    },
    // The update button (`POST /api/v1/local/update`): a person's update of cad, as `cad update` asks it, and a failure
    // put away for every page (`{dismiss: at}`, the attempt's start); each answers what `GET /api/v1/server` says of it.
    startUpdate() {
      return request(`${API}/local/update`, { method: 'POST', headers: JSON_POST, body: {}, operation: 'update' });
    },
    dismissUpdate(at) {
      return request(`${API}/local/update`, { method: 'POST', headers: JSON_POST, body: { dismiss: at }, operation: 'update' });
    },
    reportActivity(activity) {
      void Promise.resolve(fetchImpl(cadApiUrl(`${API}/local/activity`, { origin }), { method: 'POST', headers: JSON_POST, body: JSON.stringify(activity) })).catch(() => {});
    },
    async kicadDocument(file, { signal } = {}) {
      // A `.kicad_pcb` or a `.kicad_sch`, drawn in the PAGE from its project's files (`kicadDocument.js`): the
      // engine lists the files of the document's project the page may read (`GET <api>/project`: each by its name
      // relative to the document's folder, its version and size, and the version they are together) and sends each
      // (`GET <api>/source?name=`), and the page's KiCad reader plots them. A file whose version is the one read
      // before is not read again. Its next version is waited on as a kernel document's is (`next`: the document's
      // version route, which the engine answers for a KiCad document with that combined version), so a sibling's
      // change -- the `.kicad_pro`, a sheet -- is the page's too.
      if (!file) throw new Error('Missing file');
      const api = await documentApi(file, { signal, operation: 'plotting' });
      const where = /\/api\/v1\/documents\/([a-z_0-9]+)\/([^/?#]+)$/.exec(String(api));
      const kind = where?.[1] || '';
      if (!KICAD_KINDS.includes(kind)) throw new Error(`${String(file).split('/').pop()} is no KiCad board or schematic.`);
      let held = kicadFiles.get(api);
      if (!held) kicadFiles.set(api, held = new Map());
      const read = ({ signal: stop } = {}) => readKicadProject(api, held, stop);
      const doc = decodeURIComponent(where[2]);
      return kicadDocument({ doc, kind, name: String(file).split('/').pop() || doc, read, plotter: kicadPlotter,
        next: (after, { signal: stop, wait, progress } = {}) => waitForXbfVersion(viewerOriginUrl(origin, api), after,
          { fetch: fetchImpl, signal: stop, wait, progress }) });
    },
    async plotPayload(file, { signal, sheet, index } = {}) {
      // The plot payload of a board or of a schematic's sheet (`sheet`; `index: false` without the hierarchy's
      // index), made in the page from the project's files (`kicadDocument`).
      return (await (await client.kicadDocument(file, { signal })).plot({ signal, sheet, index })).payload;
    },
    async boardModels(file, { signal } = {}) {
      // A `.kicad_pcb`'s 3D models table (`GET <board>/models`): each model its footprints name, answered by the
      // SERVER as this computer has it now -- `{ file, document, api, stamp }`, a STEP the engine serves by that
      // document id (`engineDocument`), or `{ file, missing }` with the reason. The page names no path.
      if (!file) throw new Error('Missing file');
      const api = await documentApi(file, { signal, operation: 'board-models' });
      const reply = await request(`${api}/models`, { signal, timeoutMs: 10_000, operation: 'board-models' });
      return reply?.models && typeof reply.models === 'object' ? reply.models : {};
    },
    async robotDocument(file, { signal } = {}) {
      // A `.urdf` or an `.srdf`, resolved in the PAGE from its files (`robotDocument.js`): the engine lists the
      // robot's files the page may read (`GET <api>/project`: every file the engine reads of it, a mesh outside its
      // project and a GLB's buffers among them, each by its name, and the version they are together) and sends each
      // (`GET <api>/source?name=`), and the page's
      // resolver makes the robot of them. Its next version is waited on as a kernel document's is (`next`: the
      // document's version route, which the engine answers for a robot with that combined version), so a mesh
      // file's change is the page's too.
      if (!file) throw new Error('Missing file');
      const api = await documentApi(file, { signal, operation: 'robot' });
      const where = /\/api\/v1\/documents\/([a-z_0-9]+)\/([^/?#]+)$/.exec(String(api));
      const kind = where?.[1] || '';
      if (!ROBOT_KINDS.includes(kind)) throw new Error(`${String(file).split('/').pop()} is no robot description.`);
      let held = robotFiles.get(api);
      if (!held) robotFiles.set(api, held = new Map());
      const doc = decodeURIComponent(where[2]);
      return robotDocument({ doc, kind, name: String(file).split('/').pop() || doc,
        read: ({ signal: stop } = {}) => readRobotFiles(api, held, stop),
        next: (after, { signal: stop, wait, progress } = {}) => waitForXbfVersion(viewerOriginUrl(origin, api), after,
          { fetch: fetchImpl, signal: stop, wait, progress }) });
    },
    async engineDocument(file, { signal, onProgress } = {}) {
      // A document the cadgen ENGINE reads -- an `.xbf`, or a STEP, or a model it holds -- is served
      // by the engine, and a DXF, which the page draws, by its server alike: the client opens it
      // (`POST /api/v1/documents`, `cad_server.viewer.documents`)
      // and answers its source (`engineKernelDocument`): its bytes and its next version, read at its kind's API
      // through this server (`/api/v1/documents/<kind>/<id>`) with this client's fetch, so the reads travel as
      // every request does (over the CAD app's tunnel too). The engine's first read of a
      // large STEP takes a while: the server answers 202 { state: 'reading', retryMs, building }
      // until the engine holds it -- `building` the last frame of its import, where the engine says
      // one (its reader parsing the file, then collecting its parts, counted), handed to
      // `onProgress` -- and the client asks again after `retryMs`; each request's 10 s is the time the
      // server may stay silent (an open is safe to give up on and ask again).
      if (!file) throw new Error('Missing file');
      for (;;) {
        const reply = await request(`${API}/documents`, { method: 'POST', headers: JSON_POST, signal, operation: 'engine-document',
          body: isDocumentId(file) ? { id: file } : { path: file }, timeoutMs: 10_000, idempotent: true });
        if (reply?.state !== 'reading') {
          // The name it is read under: the engine's (its open answer's `name`, its stem rule's), else, for a file, that
          // rule applied to its path here (`xbfStem`: a STEP's unnamed roots are named by it); a model names its own.
          const stem = typeof reply.name === 'string' && reply.name ? reply.name : isDocumentId(file) ? '' : xbfStem(file);
          return engineKernelDocument({ url: viewerOriginUrl(origin, reply.api), fetch: fetchImpl, doc: reply.id, kind: reply.kind,
            name: stem, core: coreOf() });
        }
        if (reply.building && typeof reply.building === 'object' && typeof onProgress === 'function') onProgress(reply.building);
        await pause(Math.min(Math.max(Number(reply.retryMs) || 0, 0), ENGINE_RETRY_MAX_MS), signal);
        if (disposed) throw abortError();
      }
    },
    async setModelParameters(id, values, { signal } = {}) {
      // New values for a model's declared parameters (`POST /api/v1/documents/xbf/<id>/parameters`):
      // the ENGINE rewrites those numbers in the model's script, where its last run recorded them, and
      // builds it again; the page then reads the rebuilt document as it reads any new version. The
      // request names the model by its id and the parameters by name, each value a number: never a
      // path, never text. Guarded as every change is. Answered once the build has ended, so nothing
      // bounds the wait. A refusal carries the engine's `code` (`lib/xbf/xbfParameters.js`'s
      // `PARAMETER_REFUSALS`) on the error raised, with its `hint`; its message is the engine's own.
      if (!isDocumentId(id)) throw new TypeError('A model is named by its document id.');
      const named = values && typeof values === 'object' && !Array.isArray(values) ? Object.entries(values) : [];
      if (!named.length || !named.every(([, value]) => typeof value === 'number' && Number.isFinite(value))) {
        throw new TypeError('A parameter takes a finite number.');
      }
      return parameterRequest(`${API}/documents/xbf/${encodeURIComponent(id)}/parameters`,
        { values: Object.fromEntries(named) }, signal, 'parameters');
    },
    async previewModelParameters(id, values, { page, signal } = {}) {
      // A model at other values of its declared parameters, for this page alone
      // (`POST /api/v1/documents/xbf/<id>/preview`): the ENGINE builds it in the model's worker and holds
      // it for the page that asked, writing nothing -- not the script, not the document. Answered once that
      // build has ended with the preview's own id, and its bytes' read (`read`: `/api/v1/documents/xbf/<preview
      // id>/source`, through this client's fetch), which the page reads as it reads a document's; `preview: null` for values that
      // are the document's (the page's previews let go: `{}` is Reset); `superseded: true` for a request a
      // newer one of the same document replaced before it built. `page` is the page's own token, which keeps
      // its previews from another page's. Refused as `setModelParameters` is, by the same codes.
      if (!isDocumentId(id)) throw new TypeError('A model is named by its document id.');
      if (typeof page !== 'string' || !/^[A-Za-z0-9_-]{1,64}$/.test(page)) throw new TypeError('A preview names its page by a token.');
      const named = values && typeof values === 'object' && !Array.isArray(values) ? Object.entries(values) : null;
      if (!named || !named.every(([, value]) => typeof value === 'number' && Number.isFinite(value))) {
        throw new TypeError('A parameter takes a finite number.');
      }
      const answer = await parameterRequest(`${API}/documents/xbf/${encodeURIComponent(id)}/preview`,
        { values: Object.fromEntries(named), page }, signal, 'parameters-preview');
      const held = answer?.preview;
      if (!held || typeof held.id !== 'string') return answer;
      const url = viewerOriginUrl(origin, `${API}/documents/xbf/${encodeURIComponent(held.id)}`);
      return { ...answer, preview: { ...held, read: ({ signal: stop } = {}) => readXbfSource(url, { fetch: fetchImpl, signal: stop }) } };
    },
    async engineHolds(file, { signal } = {}) {
      // Whether the engine holds a read of the document now (its envelope's `held`), asked without starting one.
      if (!file) throw new Error('Missing file');
      const envelope = isDocumentId(file)
        ? await request(`${API}/documents/${encodeURIComponent(file)}`, { signal, timeoutMs: 10_000, operation: 'engine-document' })
        : (await request(`${API}/documents`, { params: { path: file }, signal, timeoutMs: 10_000, operation: 'engine-document' }))?.documents?.[0];
      return envelope?.held === true;
    },
    createRenderSession({ file = '' } = {}) {
      if (disposed) throw new Error('This CAD client has been disposed.');
      if (file) activeFiles.set(file, (activeFiles.get(file) || 0) + 1);
      const controller = new AbortController();
      const releases = [retainGlbMeshWorker(), retainStlMeshWorker()];
      let sessionDisposed = false;
      const session = { resources, signal: controller.signal, dispose() {
        if (sessionDisposed) return;
        sessionDisposed = true;
        if (file) {
          const remaining = (activeFiles.get(file) || 0) - 1;
          if (remaining > 0) activeFiles.set(file, remaining); else activeFiles.delete(file);
        }
        controller.abort();
        for (const release of releases) release();
        sessions.delete(session);
      } };
      sessions.add(session);
      return session;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      resourceLifetime.abort();
      refreshSequence += 1;
      stopPolling();
      for (const request of requests) request.abort();
      requests.clear();
      page?.removeEventListener?.('focus', onSettingsFocus);
      for (const session of [...sessions]) session.dispose();
      pendingRefreshes.clear();
      listeners.clear();
      if (core && core !== viewCore) core.dispose();
    }
  };
  return client;
}
