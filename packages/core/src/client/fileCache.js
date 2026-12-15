// The page's one memory of documents' file bytes, by what they are: a document's id, the file's name and its version
// (`CadDocumentFile`). A version is a file's state, so a file at the version held is these bytes; a new version of a
// file replaces the one held (a file under edit holds one entry, not one a version). It is bounded: past its budget the
// bytes used longest ago go first, and a file larger than the whole budget is read through and not kept. What it answers
// is lent: the page's own bytes, shared by every reader, never written and never transferred (a reader that hands
// bytes to a Worker copies them first). Behind it a host may put a store of its own (`CadFileStore`: the CAD app's, in
// its frame's storage), asked on a miss and told of each file read (unless the read says not: a preview's files), so a
// page opened again reads nothing it read before.

/** The most bytes the page keeps of documents' files. */
export const FILE_CACHE_BYTES = 256 * 2 ** 20;

const keyOf = (id, name, version) => `${id}\u0000${name}\u0000${version}`;
const own = (bytes) => (bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes));

/**
 * @param {{ maxBytes?: number, store?: import('./types.js').CadFileStore | null }} [options]
 */
export function createFileCache({ maxBytes = FILE_CACHE_BYTES, store = null } = {}) {
  /** By key, the longest unused first (a Map keeps the order entries were set in). */
  const held = new Map();
  /** The key held of each document's file (`id` and `name`): its one version kept. */
  const versions = new Map();
  let total = 0;

  function drop(key) {
    const bytes = held.get(key);
    if (!bytes) return;
    held.delete(key);
    total -= bytes.byteLength;
  }

  function keep(id, name, key, bytes) {
    const file = `${id}\u0000${name}`;
    if (versions.has(file)) drop(versions.get(file));
    versions.delete(file);
    if (bytes.byteLength > maxBytes) return;
    versions.set(file, key);
    held.set(key, bytes);
    total += bytes.byteLength;
    for (const oldest of held.keys()) {
      if (total <= maxBytes) break;
      drop(oldest);
    }
  }

  return {
    /** The bytes held now. */
    get bytes() { return total; },
    /**
     * A file's bytes at `version`, lent (the page's own, shared: never written or transferred): held, else the
     * store's, else `fetch()`'s, which are kept, and told to the store unless `persist` is false. A file with no
     * version is read through and never kept.
     * @param {string} id @param {string} name @param {string} version
     * @param {() => Promise<Uint8Array>} fetch
     * @param {{ signal?: AbortSignal, size?: number, persist?: boolean }} [options]  `size`: the file's listed size,
     *   which the store's bytes must be (a torn entry is none); `persist: false`: never told to the store.
     * @returns {Promise<Uint8Array>}
     */
    async read(id, name, version, fetch, { signal, size, persist = true } = {}) {
      if (!version) return own(await fetch());
      const key = keyOf(id, name, version);
      const found = held.get(key);
      if (found) {
        // Used now: the last to go.
        held.delete(key);
        held.set(key, found);
        return found;
      }
      let bytes = null;
      if (store && persist) {
        try {
          const stored = await store.get(id, name, version, { signal });
          if (stored && (!(size > 0) || stored.byteLength === size)) bytes = own(stored);
        } catch { /* a store that cannot answer answers nothing */ }
        signal?.throwIfAborted();
      }
      const fetched = !bytes;
      if (fetched) bytes = own(await fetch());
      keep(id, name, key, bytes);
      // Told, not waited on: a store that is slow to keep them holds up no read, and one that fails costs nothing. It is
      // lent the bytes this memory holds (it copies what it keeps), so a file is never copied for it.
      if (fetched && store && persist) void Promise.resolve().then(() => store.put(id, name, version, bytes)).catch(() => {});
      return bytes;
    },
    /** Whether this memory holds the file `name` of document `id` at `version` now (its store is not asked). */
    has(id, name, version) { return Boolean(version) && held.has(keyOf(id, name, version)); },
    /** Everything let go. */
    clear() { held.clear(); versions.clear(); total = 0; },
  };
}
