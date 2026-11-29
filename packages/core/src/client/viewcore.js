// A kernel document's exports where no engine stands behind the page (a share's): the `ExportService` the viewer's
// Export asks, each file written in the page by the view core (`lib/xbf/viewCore.js`) as `cad export` writes it -- a
// STEP, an STL, a 3MF or a GLB of the whole document (`vc_step`, `vc_stl`, `vc_3mf`, `vc_glb`) -- or the `.xbf`
// itself. An engine's page exports by the engine's jobs (`exports.js`), the same code `cad export` runs.

import { xbfDigest } from '../lib/xbf/xbfDocument.js';
import { ExportRequestError } from './exports.js';

/** The formats the core writes a document as, by the viewer's names. */
export const VIEW_CORE_EXPORTS = Object.freeze(['step', 'stl', 'threemf', 'glb']);
const SUFFIX = Object.freeze({ step: '.step', stl: '.stl', threemf: '.3mf', glb: '.glb', xbf: '.xbf', original: '.xbf' });
const TYPE = Object.freeze({ step: 'model/step', stl: 'model/stl', threemf: 'model/3mf', glb: 'model/gltf-binary',
  xbf: 'application/octet-stream', original: 'application/octet-stream' });

/**
 * The exports of one document, made in the page: each job ready when it is made, its file a blob of this page,
 * named `export<suffix>` as the engine names a job's file. A format the core does not write is refused, saying so.
 * `formats` lists what it makes, so the viewer offers nothing else.
 * The step module is loaded only for what needs it: a STEP written, or any file of a document that is a STEP.
 * @param {{ coreOf: (variant: 'lean' | 'step') => ReturnType<typeof import('../lib/xbf/viewCore.js').createViewCore>,
 *   read: (options?: { signal?: AbortSignal }) => Promise<{ bytes: Uint8Array }>, stem?: string, format?: 'xbf' | 'step' }} options
 *   `read`: the document's file's bytes (an `.xbf`, or a STEP's own: `format`); `stem`, the name it is read under.
 * @returns {import('./types.js').ExportService & { formats: readonly string[], dispose(): void }}
 */
export function createViewCoreExports({ coreOf, read, stem = '', format: kind = 'xbf' }) {
  const files = new Map();
  let next = 1;
  // The document's own file: an `.xbf`'s (`xbf`, `original`), or a STEP's, which is its STEP export too.
  const formats = Object.freeze(kind === 'step' ? VIEW_CORE_EXPORTS : [...VIEW_CORE_EXPORTS, 'xbf', 'original']);
  return {
    formats,
    // The page's own: no server restarts under it.
    epoch: async () => 'page',
    async create(request, signal) {
      const format = request?.format;
      if (!formats.includes(format)) throw new ExportRequestError(`This page writes no ${format}: that needs CAD's engine.`, 400);
      const { bytes } = await read({ signal });
      let made = bytes;
      if (VIEW_CORE_EXPORTS.includes(format) && !(kind === 'step' && format === 'step')) {
        const core = coreOf(kind === 'step' || format === 'step' ? 'step' : 'lean');
        try {
          const opened = await core.open(bytes, { digest: await xbfDigest(bytes), stem, format: kind });
          try { made = await opened.exportBytes(format); } finally { opened.release(); }
        } catch (error) {
          // The reader's refusal (past this device's budget, a document it cannot read) is the export's answer, said
          // once and not asked again; anything else (an abort) is as it was.
          if (/^view-core-/.test(String(error?.code || ''))) throw new ExportRequestError(error.message, 422);
          throw error;
        }
      }
      if (signal?.aborted) throw signal.reason;
      const id = `page-${next++}`;
      const url = URL.createObjectURL(new Blob([made], { type: TYPE[format] }));
      const at = Date.now();
      const job = { id, requestId: request.requestId, epoch: request.epoch, filename: `export${SUFFIX[format]}`,
        state: 'ready', stage: 'ready', sequence: 1, createdAt: at, finishedAt: at, expiresAt: 0, bytes: made.byteLength };
      files.set(id, { job, url });
      return job;
    },
    async status(id) {
      const held = files.get(id);
      if (!held) throw Object.assign(new Error(`no export ${id}`), { status: 404 });
      return held.job;
    },
    fileUrl: (id) => files.get(id)?.url ?? '',
    /** Each export's file let go. */
    dispose() { for (const { url } of files.values()) URL.revokeObjectURL(url); files.clear(); },
  };
}
