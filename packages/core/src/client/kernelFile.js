// One kernel document's file held in the page (a STEP, an `.xbf`), as the viewer's CAD service: no manifest and no
// engine behind it, its bytes in hand. It is the local-files host over that one file (`localFiles.js`): its catalog
// of one, the document's source with `read` and no `next` (nothing it holds changes), its exports made in the page by
// the view core, its parameters read only. Its version is its bytes' digest.

import { openLocalDocument, ownBytes } from './localFiles.js';

// A kernel file's kind by its suffix.
const KINDS = Object.freeze({ step: 'step', stp: 'step', xbf: 'xbf' });

/** The file's kind: `kind` where one is given, else its name's suffix's. */
function kindOf(name, kind) {
  const found = kind || KINDS[String(name).split('.').pop()?.toLowerCase() ?? ''];
  if (found !== 'step' && found !== 'xbf') throw new Error(`${name || 'This file'} is no kernel document this page reads: a STEP or an .xbf.`);
  return found;
}

/** `bytes` as a Uint8Array of its own. */
async function bytesOf({ bytes, blob, read, signal }) {
  if (bytes !== undefined) {
    if (bytes instanceof ArrayBuffer || ArrayBuffer.isView(bytes)) return ownBytes(bytes);
    throw new TypeError('A kernel file is its bytes: an ArrayBuffer or a typed array.');
  }
  if (blob !== undefined) return ownBytes(blob);
  if (typeof read === 'function') return bytesOf({ bytes: await read({ signal }) });
  throw new TypeError('A kernel file is given by its bytes, a Blob or a read() of them.');
}

/**
 * Open the kernel file `name` (`bracket.step`, `plate.xbf`) from its bytes (`bytes`), a `blob` (a `File`), or a
 * `read()` of them, read once here: the viewer's CAD service over it alone (`CadViewBundleClient`), named `/<name>`,
 * read by the view core `viewCore` gives, by default one of this page's origin's. `kind`
 * (`step`, `xbf`) where its name's suffix does not say it.
 * @param {{ name: string, bytes?: ArrayBuffer | ArrayBufferView, blob?: Blob,
 *   read?: (options?: { signal?: AbortSignal }) => Promise<ArrayBuffer | ArrayBufferView>, kind?: 'step' | 'xbf',
 *   viewCore?: (() => object) | null, signal?: AbortSignal }} options
 * @returns {Promise<import('./types.js').CadViewBundleClient>}
 */
export async function openKernelFile({ name, bytes, blob, read, kind, viewCore = null, signal } = {}) {
  const fileName = String(name || '').split(/[\\/]/).pop();
  if (!fileName) throw new TypeError('A kernel file is opened by its name.');
  const found = kindOf(fileName, kind);
  const held = await bytesOf({ bytes, blob, read, signal });
  if (signal?.aborted) throw signal.reason ?? new DOMException('The operation was aborted.', 'AbortError');
  return openLocalDocument({ path: fileName, files: new Map([[fileName, held]]), kind: found, viewCore, signal });
}
