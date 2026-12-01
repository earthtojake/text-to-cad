import { createXbfCache } from '@cad/core/lib/xbf/xbfCache.js';
import type { CadFileStore } from '@cad/core/client';

/**
 * Where a document's files are kept in the frame (`frameDocumentStore`): what `createXbfCache` gives, the store the
 * view core's module and its derived answers are kept in too -- IndexedDB, one budget for all of it, the entries used
 * longest ago going first past it -- with no memory of its own, so a frame whose IndexedDB is not there or refuses
 * (an opaque origin, a private window, a full disk) keeps nothing and every read fetches.
 */
export interface FileStore {
  get(kind: string, id: string): Promise<unknown>;
  put(kind: string, id: string, value: ArrayBuffer): unknown;
}

/** The store's name for a document's files: an entry of it is named by the document's id, the file's name and its version. */
export const FILES_CORE = 'document-files';

export function frameFileStore(): FileStore {
  return createXbfCache({ core: FILES_CORE, memoryBytes: 0 });
}

/**
 * The CAD app's store of documents' file bytes (`CadFileStore`, which its client's documents read through: an engine
 * backend's memory of them, then this, then the file route through `cad_http`, a long file a range at a time, each part
 * checked to be of the same bytes): each kept in `store` (`frameFileStore`, the frame's own) by the document's id, the
 * file's name and its version, so a file read once at a version is never sent again while its version is unchanged.
 * A store that refuses keeps nothing, and the read fetches.
 */
export function frameDocumentStore(store: FileStore = frameFileStore()): CadFileStore {
  const key = (name: string, version: string) => `${version}\u0000${name}`;
  return {
    // A read given up on (its signal) waits for no store.
    async get(id, name, version, { signal } = {}) {
      signal?.throwIfAborted();
      const value = await new Promise<unknown>((resolve, reject) => {
        const abort = () => reject(signal!.reason);
        signal?.addEventListener('abort', abort, { once: true });
        Promise.resolve(store.get(id, key(name, version))).then(resolve, reject).finally(() => signal?.removeEventListener('abort', abort));
      });
      return value instanceof ArrayBuffer ? new Uint8Array(value) : null;
    },
    // The bytes are lent (the page's memory of them): IndexedDB copies them as it writes them, so none is made here
    // but for bytes that are a view of a larger buffer.
    async put(id, name, version, bytes) {
      const whole = bytes.byteOffset === 0 && bytes.byteLength === bytes.buffer.byteLength;
      await store.put(id, key(name, version), (whole ? bytes : bytes.slice()).buffer as ArrayBuffer);
    },
  };
}
