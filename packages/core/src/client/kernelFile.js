// One kernel document's file held in the page (a STEP, an `.xbf`), as the viewer's CAD service: no manifest and no
// engine behind it, its bytes in hand. It is the view bundle's service over one document (`bundle.js`), the bundle
// being that file alone: its catalog of one, the document's source with `read` and no `next` (nothing it holds
// changes), its exports made in the page by the view core, its parameters read only. Its version is its bytes' digest.

import { createViewBundleClient, readViewBundleManifest, VIEW_BUNDLE_FORMAT, viewBundleMemorySource } from './bundle.js';
import { xbfDigest } from '../lib/xbf/xbfDocument.js';

// A kernel file's kind by its suffix, and its path in the bundle it is read as.
const KINDS = Object.freeze({ step: 'step', stp: 'step', xbf: 'xbf' });
const FILES = Object.freeze({ xbf: 'document.xbf', step: 'document.step' });

/** The file's kind: `kind` where one is given, else its name's suffix's. */
function kindOf(name, kind) {
  const found = kind || KINDS[String(name).split('.').pop()?.toLowerCase() ?? ''];
  if (!Object.hasOwn(FILES, found ?? '')) throw new Error(`${name || 'This file'} is no kernel document this page reads: a STEP or an .xbf.`);
  return found;
}

/** `bytes` as a Uint8Array of its own. */
async function bytesOf({ bytes, blob, read, signal }) {
  if (bytes !== undefined) {
    if (bytes instanceof ArrayBuffer) return new Uint8Array(bytes.slice(0));
    if (ArrayBuffer.isView(bytes)) return new Uint8Array(bytes.buffer, bytes.byteOffset, bytes.byteLength).slice();
    throw new TypeError('A kernel file is its bytes: an ArrayBuffer or a typed array.');
  }
  if (blob !== undefined) return new Uint8Array(await blob.arrayBuffer());
  if (typeof read === 'function') return bytesOf({ bytes: await read({ signal }) });
  throw new TypeError('A kernel file is given by its bytes, a Blob or a read() of them.');
}

/**
 * Open the kernel file `name` (`bracket.step`, `plate.xbf`) from its bytes (`bytes`), a `blob` (a `File`), or a
 * `read()` of them, read once here: the viewer's CAD service over it alone (`CadViewBundleClient`), named `/<name>`,
 * read by the view cores `viewCore` gives (by module: `lean`, `step`), by default ones of this page's origin's. `kind`
 * (`step`, `xbf`) where its name's suffix does not say it.
 * @param {{ name: string, bytes?: ArrayBuffer | ArrayBufferView, blob?: Blob,
 *   read?: (options?: { signal?: AbortSignal }) => Promise<ArrayBuffer | ArrayBufferView>, kind?: 'step' | 'xbf',
 *   viewCore?: ((variant: 'lean' | 'step') => object) | null, signal?: AbortSignal }} options
 * @returns {Promise<import('./types.js').CadViewBundleClient>}
 */
export async function openKernelFile({ name, bytes, blob, read, kind, viewCore = null, signal } = {}) {
  const fileName = String(name || '').split(/[\\/]/).pop();
  if (!fileName) throw new TypeError('A kernel file is opened by its name.');
  const found = kindOf(fileName, kind);
  const held = await bytesOf({ bytes, blob, read, signal });
  if (signal?.aborted) throw signal.reason ?? new DOMException('The operation was aborted.', 'AbortError');
  const digest = await xbfDigest(held);
  // Its id, its digest spelled as a document's is: the same bytes are the same document.
  const id = `${digest.slice(0, 8)}-${digest.slice(8, 12)}-${digest.slice(12, 16)}-${digest.slice(16, 20)}-${digest.slice(20, 32)}`;
  const path = FILES[found];
  const manifest = readViewBundleManifest({ format: VIEW_BUNDLE_FORMAT, document: { id, kind: found, name: fileName, version: digest },
    files: { [path]: { bytes: held.byteLength, sha256: digest } } });
  // A file is named by its own name, whatever its kind (a share names a model's `.xbf` by its id).
  const entry = { id, file: `/${fileName}`, name: fileName, kind: found, hash: digest, bytes: held.byteLength };
  return createViewBundleClient(viewBundleMemorySource({ [path]: held }), manifest, { viewCore, entry });
}
