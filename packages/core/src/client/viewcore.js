// A document's exports, every page's (a share's, a local file's, the viewer's): the `ExportService` the viewer's
// Export asks, each file written in the page by the view core (`lib/xbf/viewCore.js`) as `cad export` writes it. A
// kernel document's: a STEP, an STL, a 3MF or a GLB of the whole document (`vc_step`, `vc_stl`, `vc_3mf`, `vc_glb`),
// a STEP's `.xbf` (`vc_xbf`), or an `.xbf` itself. A mesh file's (an STL, a 3MF, a GLB): each of the other two mesh
// kinds (`vc_convert_mesh`, by `lib/xbf/meshConversion.js`'s `convertMesh` in the core's Worker).

import { xbfDigest } from '../lib/xbf/xbfDocument.js';
import { ExportRequestError } from './exports.js';

/** The formats the core writes a kernel document as, by the viewer's names. */
export const VIEW_CORE_EXPORTS = Object.freeze(['step', 'stl', 'threemf', 'glb']);
/** The mesh files the core converts between, by the viewer's names of them (an export's format). */
export const MESH_EXPORTS = Object.freeze(['stl', 'threemf', 'glb']);
// A mesh file's kind, as a document's `kind` and the core name it, by the viewer's export format.
const MESH_KIND = Object.freeze({ stl: 'stl', threemf: '3mf', glb: 'glb' });
const SUFFIX = Object.freeze({ step: '.step', stl: '.stl', threemf: '.3mf', glb: '.glb', xbf: '.xbf', original: '.xbf' });
const TYPE = Object.freeze({ step: 'model/step', stl: 'model/stl', threemf: 'model/3mf', glb: 'model/gltf-binary',
  xbf: 'application/octet-stream', original: 'application/octet-stream' });

/** The formats a document of `kind` is written as in the page, by the viewer's names. */
export function pageExportFormats(kind) {
  if (kind === 'xbf') return Object.freeze([...VIEW_CORE_EXPORTS, 'xbf', 'original']);
  if (kind === 'step') return Object.freeze([...VIEW_CORE_EXPORTS, 'xbf']);
  const mesh = Object.entries(MESH_KIND).find(([, named]) => named === kind)?.[0];
  return mesh ? Object.freeze(MESH_EXPORTS.filter(format => format !== mesh)) : Object.freeze([]);
}

/**
 * The exports of one document, made in the page: each job ready when it is made, its file a blob of this page,
 * named `export<suffix>` as the engine names a job's file. A format the core does not write is refused, saying so.
 * `formats` lists what it makes, so the viewer offers nothing else. `viewCore` gives the core that writes them.
 * @param {{ viewCore: () => ReturnType<typeof import('../lib/xbf/viewCore.js').createViewCore>,
 *   read: (options?: { signal?: AbortSignal }) => Promise<{ bytes: Uint8Array }>, stem?: string,
 *   format?: 'xbf' | 'step' | 'stl' | '3mf' | 'glb', release?: string }} options
 *   `read`: the document's file's bytes (an `.xbf`, a STEP's own, or a mesh file's: `format`); `stem`, the name it is
 *   read under (a mesh file's whole name, which the core's refusal says); `release`, the cad release an `.xbf`
 *   written from a STEP names as its writer ("" for none known).
 * @returns {import('./types.js').ExportService & { formats: readonly string[], dispose(): void }}
 */
export function createViewCoreExports({ viewCore, read, stem = '', format: kind = 'xbf', release = '' }) {
  const files = new Map();
  let next = 1;
  // The document's own file: an `.xbf`'s (`xbf`, `original`), or a STEP's, which is its STEP export too.
  const formats = pageExportFormats(kind);
  const mesh = Object.values(MESH_KIND).includes(kind);
  return {
    formats,
    // The page's own: no server restarts under it.
    epoch: async () => 'page',
    async create(request, signal) {
      const format = request?.format;
      if (!formats.includes(format)) throw new ExportRequestError(`This page writes no ${format}: that needs CAD's engine.`, 400);
      const { bytes } = await read({ signal });
      let made = bytes;
      const written = mesh || format === 'xbf' ? kind !== 'xbf' : VIEW_CORE_EXPORTS.includes(format) && !(kind === 'step' && format === 'step');
      if (written) {
        const core = viewCore();
        try {
          const opened = await core.open(bytes, { digest: await xbfDigest(bytes), stem, format: kind });
          try { made = await opened.exportBytes(format, format === 'xbf' ? release : undefined); } finally { opened.release(); }
        } catch (error) {
          // The reader's refusal (past this device's budget, a document it cannot read, a mesh file the core refuses
          // to convert) is the export's answer, said once and not asked again; anything else (an abort) is as it was.
          if (/^view-core-/.test(String(error?.code || '')) || error?.refused) throw new ExportRequestError(error.message, 422);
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
