// A local engine's documents (`CadDocuments`), over its document routes (`GET /api/documents/<id>`, `?path=`; its
// files at `GET /api/documents/<id>/file?name=`) with the fetch the host sends every request with (the CAD app's
// goes through its tunnel). A document is its read: its id, kind, name, files and version, and what only a live engine
// knows of it -- a file's import under way, its parameters while a live worker holds the model (and the preview at
// other values), what this computer knows of it. Its exports are the engine's: each file written by it, of the
// version of the file the page holds (`exports.js`), and read here.
// Its files' bytes go through the page's one memory of them (`fileCache.js`), by the document's id, the file's name
// and its version, with the host's store behind it where it gives one. It changes, and says so, through the host's
// events port (`CadEventsPort`: the web's stream, the CAD app's sync): `watch` hears its versions and the
// engine going away and coming back. A GSL model's field is the engine's too: compiled by gsl, read by its own route
// (`field`). Nothing here parses an address: every one is made here, from an id or a path.

import { requestViewerJson, serverErrorMessage, ViewerRequestError } from './request.js';
import { normalizeViewerOrigin, viewerOriginUrl } from '../lib/origin.js';
import { isDocumentId } from '../lib/cadRefs.js';
import { createFileCache } from './fileCache.js';
import { createBackendExports } from './exports.js';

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

// The longest a field still compiling is waited on before it is asked again, whatever the engine says.
const FIELD_RETRY_MAX_MS = 5000;

// A guarded JSON change: the engine refuses a POST without its header (no cross-site form can send one).
const JSON_POST = Object.freeze({ 'content-type': 'application/json', 'x-cad-viewer': '1' });
// The longest the engine may stay silent on a document's read, as on every read the page makes.
export const READ_TIMEOUT_MS = 10_000;

const record = value => (value && typeof value === 'object' && !Array.isArray(value) ? value : null);
// A wait that ends with `signal` too.
const pause = (ms, signal) => new Promise((resolve, reject) => {
  if (signal?.aborted) { reject(signal.reason); return; }
  const stop = () => { clearTimeout(timer); reject(signal.reason); };
  const timer = setTimeout(() => { signal?.removeEventListener('abort', stop); resolve(); }, ms);
  signal?.addEventListener('abort', stop, { once: true });
});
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

/**
 * The documents of the engine at `origin`, each request made with `fetch`. `events`: the host's events port, without
 * which a document has no `watch`; `store`: the host's store of file bytes behind the page's memory of them; `given`:
 * the reads its host holds already (the CAD app's launch carries its document's), each taken by the first open of its
 * document instead of asking the engine, so that open's first request is for its bytes; `derived`: the host's store of
 * what pages derive of kernel documents (`lib/derivedClient.js`), which each document that is one carries, a preview
 * too: the engine makes what it lacks of a preview as of any document, of the file it holds the preview in, while it
 * holds it.
 * @param {{ origin?: string, fetch?: typeof fetch, events?: import('./types.js').CadEventsPort | null,
 *   store?: import('./types.js').CadFileStore | null, given?: { take(ref: string): object | null } | null,
 *   derived?: import('./types.js').CadDerivedStore | null, cache?: ReturnType<typeof createFileCache> }} [options]
 * @returns {import('./types.js').CadDocuments & { cache: ReturnType<typeof createFileCache> }}
 */
export function createEngineDocuments({ origin = '', fetch: fetchImpl = globalThis.fetch, events = null, store = null, given = null,
  derived = null, cache = createFileCache({ store }) } = {}) {
  origin = normalizeViewerOrigin(origin);
  const at = path => viewerOriginUrl(origin, path);
  const page = pageToken();

  async function json(path, { signal, method = 'GET', body, headers, operation = 'engine-document' } = {}) {
    return requestViewerJson(at(path), { method, signal, cache: 'no-store',
      ...(body === undefined ? (headers ? { headers } : {}) : { headers: JSON_POST, body: JSON.stringify(body) }) },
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

  /** The document's changes, as its events say them: its versions after `version`, the engine's comings and goings. */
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
        }
      });
    };
  }

  /**
   * A GSL model's field (`GET /api/documents/<id>/field`): what the page marches it with, the shader library gsl writes
   * of the model, compiled by the engine off the request and kept by the model's bytes. Bytes it has not compiled yet
   * it answers 202 `{ state: 'compiling', retryMs }` until it has, and the field is asked again after `retryMs`.
   * `etag`: the key of the field the page holds (a payload's `key`), which the engine answers 304 for while the model
   * compiles to it: `{ unchanged: true }`. A model gsl does not compile is refused in gsl's words (400 `{ error, hint }`),
   * a gsl that cannot run on this computer as such (503, `code` `gsl_unavailable`); a document gone is missing.
   */
  function fieldOf(id) {
    const route = `${DOCUMENTS}/${encodeURIComponent(id)}/field`;
    return Object.freeze({
      async payload({ signal, etag = '' } = {}) {
        for (;;) {
          let answer;
          try {
            answer = await json(route, { signal, operation: 'compiling', headers: etag ? { 'if-none-match': `"${etag}"` } : undefined });
          } catch (error) {
            const failure = error?.failure;
            if (failure?.status === 304) return { unchanged: true };
            if (failure?.status === 404) throw missingDocument(failure.detail, '', error);
            throw error;
          }
          if (answer?.state !== 'compiling') return answer;
          await pause(Math.min(Math.max(Number(answer.retryMs) || 0, 0), FIELD_RETRY_MAX_MS), signal);
        }
      },
      /** One texture the field names (`GET .../field/textures/<name>`), as its raw texels. */
      async texture(name, { signal } = {}) {
        const url = at(`${route}/textures/${encodeURIComponent(name)}`);
        let response;
        try {
          response = await fetchImpl(url, { signal, cache: 'no-store' });
        } catch (cause) {
          if (signal?.aborted || cause?.name === 'AbortError') throw cause;
          throw new ViewerRequestError({ operation: 'compiling', url, method: 'GET', kind: 'network', detail: String(cause?.message || cause) }, cause);
        }
        // A texture the field no longer names: the model changed since its field was read, and is read again.
        if (response.status === 404) throw movedDocument(name);
        if (!response.ok) {
          throw new ViewerRequestError({ operation: 'compiling', url, method: 'GET', kind: 'http', status: response.status,
            detail: `The field's texture ${name} could not be read (HTTP ${response.status}).` });
        }
        return response.arrayBuffer();
      },
    });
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

  /**
   * Whether a read is of a document its reader may watch: a computer's (its read says what this computer knows of it,
   * `local`) or an account's own (its owner's read carries its `link`). Any other is a share read by an account that
   * is not its owner, which a service lets it read and never watch: it is read once, as a share is.
   */
  const watchable = read => record(read?.local) !== null || typeof read?.link === 'string';

  /** A document as the engine read it (`GET /api/documents/<id>`): the page's `CadDocument`. */
  function documentOf(read, { preview: isPreview = false } = {}) {
    const id = text(read?.id);
    const files = filesOf(read?.files);
    if (!id || !files.length) throw new Error('The engine read a document with no file.');
    const versions = new Map(files.map(file => [file.name, file.version]));
    const version = text(read.version);
    const rows = Array.isArray(read.parameters) ? read.parameters.filter(row => typeof row?.name === 'string') : null;
    const kind = text(read.kind);
    const name = text(read.name) || files[0].name;
    const local = record(read.local);
    const readFile = (file, { signal, onProgress } = {}) => {
      if (!versions.has(file)) return Promise.reject(Object.assign(new Error(`${file} is no file of this document.`), { code: DOCUMENT_MISSING, status: 404 }));
      // A preview's files are never told to the host's store: they are this page's alone, and go with the preview.
      return cache.read(id, file, versions.get(file), () => fetchFile(id, file, versions.get(file), { signal, onProgress }),
        { signal, size: files.find(each => each.name === file).size, persist: !isPreview });
    };
    const exports = exportsOf(id, kind, files[0].version);
    return Object.freeze({
      id, kind, name, files: Object.freeze(files), version,
      read: readFile,
      ...(events && !isPreview && watchable(read) ? { watch: watchOf(id, version) } : {}),
      ...(record(read.facts) ? { facts: read.facts } : {}),
      ...(rows && !isPreview ? { parameters: Object.freeze({ rows, preview: (values, options) => preview(id, values, options) }) } : {}),
      ...(exports ? { exports } : {}),
      ...(local ? { local: Object.freeze({ path: text(local.path), project: record(local.project) }) } : {}),
      // A GSL model's field is compiled by gsl on the computer that holds the model: a local engine's alone.
      ...(kind === 'gsl' && local && !isPreview ? { field: fieldOf(id) } : {}),
      // A local viewer's pieces are of this document's version: it makes what it lacks of it (`derived.of`), a
      // preview's as any other's.
      ...(derived && (kind === 'xbf' || kind === 'step' || kind === 'dxf') ? { derived: derived.of ? derived.of(id, files[0].version) : derived } : {}),
    });
  }

  /**
   * A document's exports, written by the engine of the version of its own file the page read (`GET
   * /api/documents/<id>/export`, `createBackendExports`): a kernel document's (an `.xbf`, a STEP) as a STEP, an STL, a
   * 3MF, a GLB and an `.xbf`, a mesh file's as the other two mesh kinds; none for any other kind.
   */
  function exportsOf(id, kind, version) {
    if (!['xbf', 'step', 'stl', '3mf', 'glb'].includes(kind)) return null;
    return createBackendExports({ url: at(`${DOCUMENTS}/${encodeURIComponent(id)}/export`), fetch: fetchImpl, kind, version });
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
        if (failure?.status === 404) {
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
