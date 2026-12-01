import { createXbfCache } from '@cad/core/lib/xbf/xbfCache.js';
import { TUNNEL_ORIGIN } from './parts';

/**
 * Where a document's files are kept in the frame (`createDocumentFiles`): what `createXbfCache` gives, the store the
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

/** What a read fails with where the file is no longer at the version asked for (`code`: `cad-file-moved`). */
export class FileMoved extends Error {
  readonly code = 'cad-file-moved';
  constructor(name: string, version: string) {
    super(`${name} is no longer at version ${version}: read the document again`);
    this.name = 'FileMoved';
  }
}

export interface DocumentFiles {
  /**
   * The bytes of file `name` of document `id` at `version` (as its read lists them): the bytes kept of that version,
   * else read through `cad_http` from `GET /api/documents/<id>/file?name=<name>` -- a long one a range at a time, each
   * part checked to be of that version (its `etag`, the version quoted) -- and kept. A file no longer at that version
   * fails (`FileMoved`), and nothing is kept of it. Reads of one file at one version at once share one fetch.
   */
  read(id: string, name: string, version: string, options?: { signal?: AbortSignal }): Promise<Uint8Array>;
}

/**
 * A document's files, kept in the frame by version: a file fetched once at a version is never sent again while
 * its version is unchanged. `fetch` is the tunnel's (`host/tunnel.ts`'s `createTunnelFetch`), `store` where the bytes
 * are kept (`frameFileStore`, the frame's own).
 */
export function createDocumentFiles({ fetch: fetchImpl, store = frameFileStore() }: { fetch: typeof fetch; store?: FileStore }): DocumentFiles {
  const reading = new Map<string, Promise<Uint8Array>>();

  async function kept(id: string, key: string): Promise<Uint8Array | null> {
    try {
      const value = await store.get(id, key);
      return value instanceof ArrayBuffer ? new Uint8Array(value) : null;
    } catch { return null; }
  }

  async function fetched(id: string, name: string, version: string, signal?: AbortSignal): Promise<Uint8Array> {
    const url = `${TUNNEL_ORIGIN}/api/documents/${encodeURIComponent(id)}/file?name=${encodeURIComponent(name)}`;
    const response = await fetchImpl(url, { signal });
    if (!response.ok) {
      const said = await response.json().catch(() => null) as { error?: string } | null;
      throw new Error(said?.error || `${name} could not be read (${response.status})`);
    }
    // The etag names the bytes' version (the engine's one state token, quoted): every part of a long body is
    // checked against the first's (`host/parts.ts`), and the first against the version asked for.
    if (response.headers.get('etag') !== `"${version}"`) {
      void response.body?.cancel().catch(() => {});
      throw new FileMoved(name, version);
    }
    return new Uint8Array(await response.arrayBuffer());
  }

  return {
    read(id, name, version, { signal } = {}) {
      const key = `${version}\u0000${name}`;
      const asked = `${id}\u0000${key}`;
      const pending = reading.get(asked);
      if (pending && !signal) return pending;
      const work = (async () => {
        const found = await kept(id, key);
        if (found) return found;
        const bytes = await fetched(id, name, version, signal);
        // A copy, written in the background: the reader may hand its bytes on (a Worker takes them whole).
        try { void Promise.resolve(store.put(id, key, bytes.slice().buffer)).catch(() => {}); } catch { /* a store that refuses keeps nothing */ }
        return bytes;
      })();
      if (!signal) {
        reading.set(asked, work);
        void work.finally(() => { if (reading.get(asked) === work) reading.delete(asked); }).catch(() => {});
      }
      return work;
    },
  };
}
