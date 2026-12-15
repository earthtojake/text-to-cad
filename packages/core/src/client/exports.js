import { DOCUMENT_TYPE_REGISTRY } from '../lib/documentTypes.generated.js';

/** An export refused, in one line: `status` 400 for a format it is not written as, else its backend's own (422 a
 * document it cannot write, 409 a version gone, 503 none written there). */
export class ExportRequestError extends Error {
  /** @param {string} message @param {number} status */
  constructor(message, status) { super(message); this.name = 'ExportRequestError'; this.status = status; }
}

// A format is the id of the document type it is written as (`cad.registry`): its file's suffix and its media type are
// that type's.
const WRITTEN = new Map(DOCUMENT_TYPE_REGISTRY.documentTypes.map(type => [type.id, type]));
/** The format that is the document's own file as it is, by the page's name: asked as the format it is (`own`). */
const ORIGINAL = 'original';

/** How long a backend that says it is still writing an export is asked again for, in milliseconds. */
const EXPORT_PATIENCE_MS = 10 * 60 * 1000;

function pause(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) { reject(signal.reason); return; }
    const timer = setTimeout(() => { signal?.removeEventListener?.('abort', stop); resolve(); }, ms);
    function stop() { clearTimeout(timer); reject(signal.reason); }
    signal?.addEventListener?.('abort', stop, { once: true });
  });
}

/**
 * A stored document's exports, written by its backend: each the bytes `cad export` writes of the version of the file
 * the page holds (`GET <url>?format=<format>&version=<version>`, asked with the viewer's header), read into a blob of
 * this page, named `export<suffix>`. It writes the formats its document's read says (`formats`), and the one of
 * them that is the document's own file as it is (`own`: an `.xbf`'s `xbf`, a STEP's `step`) also by the page's name
 * for that, `original`. The page writes nothing: a
 * refusal is the backend's own, in its words (`ExportRequestError`: 400 a format it does not write, 409 a version
 * the file is no longer in, 422 a document it cannot write). A backend still writing the file says so (503 with
 * `Retry-After`: a hosted service, whose answer cannot wait as long as a large file takes): it is asked again after
 * the seconds it names, for as long as it says so, up to `patience` milliseconds, then refused in its words.
 * `bytes(format)` answers the bytes alone.
 * @param {{ url: string, fetch?: typeof fetch, formats: readonly string[], own?: string, version: string,
 *   patience?: number, wait?: (ms: number, signal?: AbortSignal) => Promise<void> }} options
 *   `url`: the document's export route; `version`: its own file's version, as the page read it.
 * @returns {import('./types.js').ExportService & { formats: readonly string[], own: string, bytes(format: string, options?: { signal?: AbortSignal }): Promise<Uint8Array>, dispose(): void }}
 */
export function createBackendExports({ url, fetch: fetchImpl = globalThis.fetch, formats: said, own = '', version,
  patience = EXPORT_PATIENCE_MS, wait = pause }) {
  const mine = own && said.includes(own) ? own : '';
  const formats = Object.freeze([...said, ...(mine ? [ORIGINAL] : [])]);
  const written = format => WRITTEN.get(format === ORIGINAL ? mine : format);
  const files = new Map();
  let next = 1;

  async function bytes(format, { signal } = {}) {
    if (!formats.includes(format)) throw new ExportRequestError(`This document is not written as ${format}.`, 400);
    const asked = format === ORIGINAL ? mine : format;
    const until = Date.now() + patience;
    let response;
    for (;;) {
      response = await fetchImpl(`${url}?format=${encodeURIComponent(asked)}&version=${encodeURIComponent(version)}`,
        { signal, cache: 'no-store', headers: { 'x-cad-viewer': '1' } });
      // Still being written: asked again when the backend says to, never sooner than a second or later than ten.
      const said = (response.headers.get('retry-after') || '').trim();
      const after = said ? Number(said) : NaN;
      if (response.status !== 503 || !Number.isFinite(after) || Date.now() >= until) break;
      void response.body?.cancel?.().catch(() => {});
      await wait(Math.min(Math.max(after, 1), 10) * 1000, signal);
    }
    if (!response.ok) {
      let said = null;
      try { said = await response.json(); } catch { /* not JSON */ }
      throw new ExportRequestError(typeof said?.error === 'string' && said.error ? said.error
        : `The export failed: HTTP ${response.status}.`, response.status);
    }
    const sent = (response.headers.get('x-cad-version') || '').trim();
    if (sent && sent !== version) {
      void response.body?.cancel?.().catch(() => {});
      throw new ExportRequestError('The file changed while it was written: export it again.', 409);
    }
    return new Uint8Array(await response.arrayBuffer());
  }

  return {
    formats,
    own: mine,
    bytes,
    async create(request, signal) {
      const format = request?.format;
      const made = await bytes(format, { signal });
      if (signal?.aborted) throw signal.reason;
      const id = `backend-${next++}`;
      const fileUrl = URL.createObjectURL(new Blob([made], { type: written(format)?.mime || 'application/octet-stream' }));
      const job = { id, requestId: request.requestId, filename: `export${written(format)?.extensions[0] || ''}`, bytes: made.byteLength };
      files.set(id, { job, url: fileUrl });
      return job;
    },
    fileUrl: (id) => files.get(id)?.url ?? '',
    /** Each export's file let go. */
    dispose() { for (const { url: held } of files.values()) URL.revokeObjectURL(held); files.clear(); },
  };
}
