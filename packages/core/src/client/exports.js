/** An export refused, in one line: `status` 400 for a format it is not written as, else its backend's own (422 a
 * document it cannot write, 409 a version gone, 503 none written there). */
export class ExportRequestError extends Error {
  /** @param {string} message @param {number} status */
  constructor(message, status) { super(message); this.name = 'ExportRequestError'; this.status = status; }
}

/** The formats a backend writes a stored document of each kind as, by the viewer's names (`original`: an `.xbf`'s own file). */
const BACKEND_FORMATS = Object.freeze({
  xbf: Object.freeze(['step', 'stl', 'threemf', 'glb', 'xbf', 'original']),
  step: Object.freeze(['step', 'stl', 'threemf', 'glb', 'xbf']),
  stl: Object.freeze(['threemf', 'glb']),
  '3mf': Object.freeze(['stl', 'glb']),
  glb: Object.freeze(['stl', 'threemf']),
});
const SUFFIX = Object.freeze({ step: '.step', stl: '.stl', threemf: '.3mf', glb: '.glb', xbf: '.xbf', original: '.xbf' });
const TYPE = Object.freeze({ step: 'model/step', stl: 'model/stl', threemf: 'model/3mf', glb: 'model/gltf-binary',
  xbf: 'application/octet-stream', original: 'application/octet-stream' });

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

/** The formats a backend writes a stored document of `kind` as, by the viewer's names; none for another kind. */
export function backendExportFormats(kind) {
  return BACKEND_FORMATS[kind] || Object.freeze([]);
}

/**
 * A stored document's exports, written by its backend: each the bytes `cad export` writes of the version of the file
 * the page holds (`GET <url>?format=<format>&version=<version>`, asked with the viewer's header), read into a blob of
 * this page, named `export<suffix>`. An `.xbf`'s `original` is its `xbf`, its own file. The page writes nothing: a
 * refusal is the backend's own, in its words (`ExportRequestError`: 400 a format it does not write, 409 a version
 * the file is no longer in, 422 a document it cannot write). A backend still writing the file says so (503 with
 * `Retry-After`: a hosted service, whose answer cannot wait as long as a large file takes): it is asked again after
 * the seconds it names, for as long as it says so, up to `patience` milliseconds, then refused in its words.
 * `bytes(format)` answers the bytes alone.
 * @param {{ url: string, fetch?: typeof fetch, kind: string, version: string, patience?: number,
 *   wait?: (ms: number, signal?: AbortSignal) => Promise<void> }} options
 *   `url`: the document's export route; `version`: its own file's version, as the page read it.
 * @returns {import('./types.js').ExportService & { formats: readonly string[], bytes(format: string, options?: { signal?: AbortSignal }): Promise<Uint8Array>, dispose(): void }}
 */
export function createBackendExports({ url, fetch: fetchImpl = globalThis.fetch, kind, version,
  patience = EXPORT_PATIENCE_MS, wait = pause }) {
  const formats = backendExportFormats(kind);
  const files = new Map();
  let next = 1;

  async function bytes(format, { signal } = {}) {
    if (!formats.includes(format)) throw new ExportRequestError(`A ${kind} is not written as ${format}.`, 400);
    const asked = format === 'original' ? 'xbf' : format;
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
    bytes,
    async create(request, signal) {
      const format = request?.format;
      const made = await bytes(format, { signal });
      if (signal?.aborted) throw signal.reason;
      const id = `backend-${next++}`;
      const fileUrl = URL.createObjectURL(new Blob([made], { type: TYPE[format] }));
      const job = { id, requestId: request.requestId, filename: `export${SUFFIX[format]}`, bytes: made.byteLength };
      files.set(id, { job, url: fileUrl });
      return job;
    },
    fileUrl: (id) => files.get(id)?.url ?? '',
    /** Each export's file let go. */
    dispose() { for (const { url: held } of files.values()) URL.revokeObjectURL(held); files.clear(); },
  };
}
