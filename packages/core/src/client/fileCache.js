// The page's one memory of documents' file bytes, by what they are: a document's id, the file's name and its version
// (`CadDocumentFile`). A version is a file's state, so a file at the version held is these bytes, and a new version is
// another entry: nothing here is ever stale, and nothing is checked. It is bounded: past its budget the bytes used
// longest ago go first, and a file larger than the whole budget is read through and not kept. Behind it a host may put
// a store of its own (`CadFileStore`: the CAD app's, in its frame's storage), asked on a miss and told of each file
// read, so a page opened again reads nothing it read before.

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
  let total = 0;

  function keep(key, bytes) {
    if (held.has(key)) { total -= held.get(key).byteLength; held.delete(key); }
    if (bytes.byteLength > maxBytes) return;
    held.set(key, bytes);
    total += bytes.byteLength;
    for (const [oldest, value] of held) {
      if (total <= maxBytes) break;
      held.delete(oldest);
      total -= value.byteLength;
    }
  }

  return {
    /** The bytes held now. */
    get bytes() { return total; },
    /** Whether a file at this version is held in memory. */
    has: (id, name, version) => held.has(keyOf(id, name, version)),
    /**
     * A file's bytes at `version`, a copy of the page's own (a reader may hand them to a Worker, which detaches them):
     * held, else the store's, else `fetch()`'s, which are kept. A file with no version is read through and never kept.
     * @param {string} id @param {string} name @param {string} version
     * @param {() => Promise<Uint8Array>} fetch
     * @param {{ signal?: AbortSignal, size?: number }} [options]  `size`: the file's listed size, which the store's
     *   bytes must be (a torn entry is none).
     * @returns {Promise<Uint8Array>}
     */
    async read(id, name, version, fetch, { signal, size } = {}) {
      if (!version) return own(await fetch());
      const key = keyOf(id, name, version);
      const found = held.get(key);
      if (found) {
        // Used now: the last to go.
        held.delete(key);
        held.set(key, found);
        return found.slice();
      }
      let bytes = null;
      if (store) {
        try {
          const stored = await store.get(id, name, version, { signal });
          if (stored && (!(size > 0) || stored.byteLength === size)) bytes = own(stored);
        } catch { /* a store that cannot answer answers nothing */ }
        signal?.throwIfAborted();
      }
      const fetched = !bytes;
      if (fetched) bytes = own(await fetch());
      keep(key, bytes);
      // Told, not waited on: a store that is slow to keep them holds up no read, and one that fails costs nothing. It is
      // lent the bytes this memory holds (it copies what it keeps), so a file is never copied for it.
      if (fetched && store) void Promise.resolve().then(() => store.put(id, name, version, bytes)).catch(() => {});
      return bytes.slice();
    },
    /** Everything let go. */
    clear() { held.clear(); total = 0; },
  };
}
