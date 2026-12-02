// A local engine's documents (`CadDocuments`), over its document routes (`GET /api/documents/<id>`, `?path=`; its
// files at `GET /api/documents/<id>/file?name=`) with the fetch the host sends every request with (the CAD app's
// goes through its tunnel). A document is its read: its id, kind, name, files and version, and what only a live engine
// knows of it -- its build, its parameters while a worker holds its build (and the preview at other values), the
// formats its Export offers (the engine's export jobs, asked at the version read), what this computer knows of it.
// Its files' bytes go through the page's one memory of them (`fileCache.js`), by the document's id, the file's name
// and its version, with the host's store behind it where it gives one. It changes, and says so, through the host's
// events port (`CadEventsPort`: the web's stream, the CAD app's sync): `watch` hears its versions, its build and the
// engine going away and coming back. Nothing here parses an address: every one is made here, from an id or a path.

import { isEngineGone, requestViewerJson, serverErrorMessage, ViewerRequestError } from './request.js';
import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';
import { isDocumentId } from '../lib/cadRefs.js';
import { createExportService } from './exports.js';
import { createFileCache } from './fileCache.js';

/** The engine's document routes. */
export const DOCUMENTS = '/api/documents';
/** A read that found its file at another version than the one listed: the document moved, and is opened again. */
export const DOCUMENT_MOVED = 'cad-document-moved';
/** A document's files as the engine lists them (its read's, its `document` event's), its own first: each its name, size and version. */
function filesOf(listed) {
  return Object.freeze((Array.isArray(listed) ? listed : []).filter(file => typeof file?.name === 'string' && file.name)
    .map(file => Object.freeze({ name: file.name, size: Number(file.size) || 0, version: text(file.version) })));
}

/** A document that is not there (its file gone, an id nothing names). */
export const DOCUMENT_MISSING = 'cad-file-missing';

// A guarded JSON change: the engine refuses a POST without its header (no cross-site form can send one).
const JSON_POST = Object.freeze({ 'content-type': 'application/json', 'x-cad-viewer': '1' });
// The longest the engine may stay silent on a document's read, as on every read the page makes.
export const READ_TIMEOUT_MS = 10_000;

const record = value => (value && typeof value === 'object' && !Array.isArray(value) ? value : null);
const text = value => (typeof value === 'string' ? value : '');

/** This page's token, which keeps its previews apart from another page's (the engine holds each page's own). */
function pageToken() {
  const random = globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  return `page-${random}`.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 64);
}

/** A document the engine does not have, as every backend refuses one: `status` 404, `code`, and its file's `path`. */
export function missingDocument(detail, path = '', cause) {
  return Object.assign(new Error(detail || 'The document is not there.', cause ? { cause } : undefined),
    { status: 404, code: DOCUMENT_MISSING, path });
}

/** A file read at another version than its document listed: the document is opened again. */
export function movedDocument(name) {
  return Object.assign(new Error(`${name} changed while it was read.`), { code: DOCUMENT_MOVED });
}

/** A build as a read or a `build` event says it. */
function buildOf(value) {
  const found = record(value);
  if (!found) return null;
  const state = ['idle', 'building', 'failed'].includes(found.state) ? found.state : 'idle';
  return { state, progress: record(found.progress), failure: record(found.failure) };
}

/**
 * The documents of the engine at `origin`, each request made with `fetch`. `events`: the host's events port, without
 * which a document has no `watch`; `store`: the host's store of file bytes behind the page's memory of them; `given`:
 * the reads its host holds already (the CAD app's launch carries its document's), each taken by the first open of its
 * document instead of asking the engine, so that open's first request is for its bytes.
 * @param {{ origin?: string, fetch?: typeof fetch, events?: import('./types.js').CadEventsPort | null,
 *   store?: import('./types.js').CadFileStore | null, given?: { take(ref: string): object | null } | null,
 *   cache?: ReturnType<typeof createFileCache> }} [options]
 * @returns {import('./types.js').CadDocuments & { cache: ReturnType<typeof createFileCache> }}
 */
export function createEngineDocuments({ origin = '', fetch: fetchImpl = globalThis.fetch, events = null, store = null, given = null,
  cache = createFileCache({ store }) } = {}) {
  origin = normalizeViewerOrigin(origin);
  const at = path => viewerOriginUrl(origin, path);
  const page = pageToken();
  // The jobs every document's exports run as (`/api/exports`): one session, one epoch.
  const jobs = createExportService({ origin, fetch: fetchImpl });

  async function json(path, { signal, method = 'GET', body, operation = 'engine-document' } = {}) {
    return requestViewerJson(at(path), { method, signal, cache: 'no-store', ...(body === undefined ? {} : { headers: JSON_POST, body: JSON.stringify(body) }) },
      operation, { timeoutMs: method === 'GET' ? READ_TIMEOUT_MS : 0, fetch: fetchImpl });
  }

  /** One file's bytes as the engine sends them now, checked to be the version listed; `onProgress` as they come. */
  async function fetchFile(id, name, version, { signal, onProgress } = {}) {
    const url = at(`${DOCUMENTS}/${encodeURIComponent(id)}/file?name=${encodeURIComponent(name)}`);
    const context = { operation: 'engine-document', url, method: 'GET' };
    let response;
    try {
      response = await fetchImpl(url, { signal, cache: 'no-store' });
    } catch (cause) {
      if (signal?.aborted || cause?.name === 'AbortError') throw cause;
      throw new ViewerRequestError({ ...context, kind: 'network', detail: String(cause?.message || cause) }, cause);
    }
    if (!response.ok) {
      let payload = null;
      try { payload = await response.json(); } catch { /* not JSON */ }
      // A file the listing no longer holds, or a document gone: it is opened again, which says which.
      if (response.status === 404) throw movedDocument(name);
      throw new ViewerRequestError({ ...context, kind: 'http', status: response.status,
        detail: serverErrorMessage(payload) || `HTTP ${response.status} ${response.statusText}`.trim(), payload });
    }
    const sent = (response.headers.get('x-cad-version') || '').trim();
    if (version && sent && sent !== version) {
      void response.body?.cancel?.().catch(() => {});
      throw movedDocument(name);
    }
    const total = Number(response.headers.get('content-length')) || 0;
    const reader = onProgress && response.body?.getReader ? response.body.getReader() : null;
    if (!reader) return new Uint8Array(await response.arrayBuffer());
    // Read into one array of the length said, so the parts and the whole are never held twice; a body longer than said
    // (or with no length) grows it.
    let bytes = new Uint8Array(total);
    let done = 0;
    onProgress(0, total);
    for (;;) {
      const part = await reader.read();
      if (part.done) break;
      if (done + part.value.byteLength > bytes.byteLength) {
        const grown = new Uint8Array(Math.max(done + part.value.byteLength, bytes.byteLength * 2));
        grown.set(bytes.subarray(0, done));
        bytes = grown;
      }
      bytes.set(part.value, done);
      done += part.value.byteLength;
      onProgress(done, total);
    }
    return done === bytes.byteLength ? bytes : bytes.slice(0, done);
  }

  /** The document's changes, as its events say them: its versions after `version`, its build, the engine's comings and goings. */
  function watchOf(id, version) {
    return (onChange) => {
      let last = version;
      let gone = false;
      // The first event of it is its state now: a version other than the one read is a change, as any later one is.
      return events.subscribe({ documents: [id] }, ({ event, data } = {}) => {
        if (event === 'connection') { onChange({ type: 'connection', connected: Boolean(data?.connected) }); return; }
        if (event === 'refused') {
          if (data?.kind === 'watch' || (data?.kind === 'document' && data.name === id)) onChange({ type: 'refused', error: text(data.error) || `The engine would not watch ${id}.` });
          return;
        }
        if (data?.id !== id) return;
        if (event === 'document') {
          if (data.gone === true) {
            if (!gone) { gone = true; onChange({ type: 'gone' }); }
            return;
          }
          const next = text(data.version);
          if (!next || (next === last && !gone)) return;
          last = next;
          gone = false;
          onChange({ type: 'version', version: next, files: filesOf(data.files) });
        } else if (event === 'build') {
          const build = buildOf(data);
          if (build) onChange({ type: 'build', build });
        }
      });
    };
  }

  /** The model at other values of its parameters, built for this page alone: a document of its own id, or none. */
  async function preview(id, values, { signal } = {}) {
    const named = record(values) ? Object.entries(values) : null;
    if (!named || !named.every(([, value]) => typeof value === 'number' && Number.isFinite(value))) {
      throw new TypeError('A parameter takes a finite number.');
    }
    let answer;
    try {
      answer = await json(`${DOCUMENTS}/${encodeURIComponent(id)}/preview`, { method: 'POST', signal, operation: 'parameters-preview',
        body: { values: Object.fromEntries(named), page } });
    } catch (error) {
      // A refusal carries the engine's `code` (`lib/xbf/xbfParameters.js`'s `PARAMETER_REFUSALS`), with its `hint`,
      // the parameter's `reason` and a failed build's whole words (`detail`); its message is the engine's own.
      const refusal = error?.failure?.payload;
      if (typeof refusal?.code !== 'string' || !refusal.code) throw error;
      throw Object.assign(new Error(error.failure.detail, { cause: error }), { code: refusal.code, hint: text(refusal.hint),
        ...(typeof refusal.reason === 'string' ? { reason: refusal.reason } : {}),
        ...(typeof refusal.detail === 'string' ? { detail: refusal.detail } : {}) });
    }
    if (answer?.superseded === true) return { superseded: true };
    return { document: record(answer?.preview) ? documentOf(answer.preview, { preview: true }) : null };
  }

  /** A document as the engine read it (`GET /api/documents/<id>`): the page's `CadDocument`. */
  function documentOf(read, { preview: isPreview = false } = {}) {
    const id = text(read?.id);
    const files = filesOf(read?.files);
    if (!id || !files.length) throw new Error('The engine read a document with no file.');
    const versions = new Map(files.map(file => [file.name, file.version]));
    const version = text(read.version);
    const build = buildOf(read.build);
    const rows = Array.isArray(read.parameters) ? read.parameters.filter(row => typeof row?.name === 'string') : null;
    const formats = Array.isArray(read.exports) ? read.exports.filter(format => typeof format === 'string') : [];
    const local = record(read.local);
    return Object.freeze({
      id, kind: text(read.kind), name: text(read.name) || files[0].name, files: Object.freeze(files), version,
      read(name, { signal, onProgress } = {}) {
        if (!versions.has(name)) return Promise.reject(Object.assign(new Error(`${name} is no file of this document.`), { code: DOCUMENT_MISSING, status: 404 }));
        // A preview's files are never told to the host's store: they are this page's alone, and go with the preview.
        return cache.read(id, name, versions.get(name), () => fetchFile(id, name, versions.get(name), { signal, onProgress }),
          { signal, size: files.find(file => file.name === name).size, persist: !isPreview });
      },
      ...(events && !isPreview ? { watch: watchOf(id, version) } : {}),
      ...(record(read.facts) ? { facts: read.facts } : {}),
      ...(build ? { build } : {}),
      ...(rows && !isPreview ? { parameters: Object.freeze({ rows, preview: (values, options) => preview(id, values, options) }) } : {}),
      ...(formats.length && !isPreview ? { exports: Object.freeze({
        ...jobs, formats: Object.freeze(formats),
        // An export of this document at the version on screen: refused (409) where its files are not that version now.
        create: (request, signal) => jobs.create(request, signal, `${DOCUMENTS}/${encodeURIComponent(id)}/exports`),
        // Its job's state as the engine says it, each change (the first, its state now), where the host hears events.
        ...(events ? { follow: (job, onJob, onRefused) => events.subscribe({ exports: [job] }, ({ event, data } = {}) => {
          if (event === 'export' && data?.id === job) onJob(data);
          else if (event === 'refused' && (data?.kind === 'watch' || (data?.kind === 'export' && data.name === job))) onRefused?.(text(data.error));
        }) } : {}),
      }) } : {}),
      ...(local ? { local: Object.freeze({ path: text(local.path), project: record(local.project),
        producers: Array.isArray(local.producers) ? local.producers : [], sourcePresent: local.sourcePresent === true }) } : {}),
    });
  }

  // ONE read kept for the next open of its document (`keep`): the open that found a document (a view's file, by its id,
  // or a file chosen by its path) hands its read to the view's own first open of it, so a document is opened by ONE read.
  // The next `keep` replaces it, an open of any other document drops it, and it is served only within a read's timeout
  // of when it was read (handed on, it keeps that time): a read nobody took in time is never served later.
  let slot = null;
  const take = (asked) => {
    const held = slot;
    slot = null;
    const named = held && (held.read.id === asked || held.read.local?.path === asked.replace(/\\/g, '/'));
    return named && Date.now() - held.at <= READ_TIMEOUT_MS ? held : null;
  };

  return {
    cache,
    async open(ref, { signal, keep = false } = {}) {
      const asked = String(ref || '');
      if (!asked) throw new TypeError('A document is opened by its id or its absolute path.');
      const launched = given?.take(asked);
      const taken = take(asked);
      const held = launched ? { read: launched, at: Date.now() } : taken;
      if (held) {
        if (keep) slot = held;
        return documentOf(held.read);
      }
      const path = isDocumentId(asked) ? `${DOCUMENTS}/${encodeURIComponent(asked)}` : `${DOCUMENTS}?path=${encodeURIComponent(asked.replace(/\\/g, '/'))}`;
      let read;
      try {
        read = await json(path, { signal });
      } catch (error) {
        const failure = error?.failure;
        // Not there: the engine's words, and the file it was where it knows it.
        if (failure?.status === 404 && !isEngineGone(error)) {
          throw missingDocument(failure.detail, text(failure.payload?.path) || (isDocumentId(asked) ? '' : asked), error);
        }
        throw error;
      }
      const document = documentOf(read);
      if (keep) slot = { read, at: Date.now() };
      return document;
    },
  };
}
