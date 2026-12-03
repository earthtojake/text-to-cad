// The page's own store of what it derives from a document with the view core -- its memory, then the browser's -- so
// that a document opened again, another version of it, a preview or a share of the same geometry reads it instead
// of deriving it again: a part's mesh by its geometry key and tessellation, a part's groups by its geometry key, an
// element's facts by its part's key, a whole document's structure by its file's version and the name it is read
// under (`xbfDocument.js`), a drawing by its file's digest. These are the two nearest of the places a kernel
// document's pieces are looked for in (`derivedStore.js`, which says the others). Every entry is named under the
// core that made it (`core`, its module's SHA-256), so a core of another build never reads an entry this one made,
// and an entry of an earlier one ages out.
//
// The store is IndexedDB, one database for every document, which outlives a reload and a closed tab and is the
// browser's to evict under pressure; within it, entries are let go oldest-used first once they hold more than
// `budgetBytes`. Where IndexedDB is not there or refuses (a frame of an opaque origin, as the CAD app's in an
// agent's app; a private window that refuses it; a full disk), the cache is memory only, for the page's life, under
// one budget for the whole page (every core's cache shares it): everything still works, a reload derives again. A failed read or write is a miss, never an
// error of the document's.

const DATABASE = "cad-view-cache";
// The record that holds how many bytes the entries hold: in no index, so no eviction ever takes it.
const TOTAL = "\u0000total";
const STORE = "entries";
const VERSION = 1;
/** What the browser's store holds at most before the oldest-used entries go. */
export const XBF_CACHE_BUDGET_BYTES = 512 * 2 ** 20;
/** What the page's memory holds at most, for every cache of the page together, where there is no store (or beside it, for this page's reads). */
export const XBF_MEMORY_BUDGET_BYTES = 192 * 2 ** 20;
// An entry read is marked used again only once its mark is this old: the order entries go in needs no finer one, and
// a document read again from the store (hundreds of megabytes of parts) writes none of them back to say so.
const USED_GRAIN_MS = 60 * 60_000;

const sizeOf = value => (value instanceof ArrayBuffer ? value.byteLength : ArrayBuffer.isView(value) ? value.byteLength
  : typeof value === "string" ? value.length * 2 : 1024);

/** Least recently used entries in memory, by key, under `budget` bytes. */
function memoryStore(budget) {
  const held = new Map();
  let bytes = 0;
  return {
    get(key) {
      const entry = held.get(key);
      if (!entry) return undefined;
      held.delete(key);
      held.set(key, entry);
      return entry.value;
    },
    put(key, value, size = sizeOf(value)) {
      const before = held.get(key);
      if (before) { bytes -= before.size; held.delete(key); }
      if (size > budget) return;
      held.set(key, { value, size });
      bytes += size;
      for (const [oldest, entry] of held) {
        if (bytes <= budget) break;
        held.delete(oldest);
        bytes -= entry.size;
      }
    },
    get bytes() { return bytes; },
    /** Every entry whose key starts with `prefix` let go. */
    drop(prefix) {
      for (const [key, entry] of held) if (key.startsWith(prefix)) { held.delete(key); bytes -= entry.size; }
    },
  };
}

// The page's memory of what every core derived: one store under one budget for the page as a whole, however many
// cores (a client's, a board's) and caches it makes, each entry named by its core (`<core>/...`).
let pageMemory = null;
const sharedMemory = () => pageMemory || (pageMemory = memoryStore(XBF_MEMORY_BUDGET_BYTES));
/** How many bytes the page's memory of derived answers holds now (every cache's that shares it). */
export const xbfMemoryBytes = () => (pageMemory ? pageMemory.bytes : 0);

const request = (asked) => new Promise((resolve, reject) => {
  asked.onsuccess = () => resolve(asked.result);
  asked.onerror = () => reject(asked.error);
});
const finished = (transaction) => new Promise((resolve, reject) => {
  transaction.oncomplete = () => resolve();
  transaction.onabort = transaction.onerror = () => reject(transaction.error || new Error("the cache's transaction failed"));
});

/** The database, opened (made where it is not), or null where this page has none. */
async function openDatabase(indexedDB) {
  if (!indexedDB?.open) return null;
  try {
    const opening = indexedDB.open(DATABASE, VERSION);
    opening.onupgradeneeded = () => {
      const store = opening.result.createObjectStore(STORE, { keyPath: "key" });
      store.createIndex("used", "used");
    };
    const database = await request(opening);
    // Another tab's newer layout: this one steps aside rather than holding it back.
    database.onversionchange = () => database.close();
    return database;
  } catch {
    return null;
  }
}

/**
 * The page's cache of what the core derives. `core` names the module (its SHA-256, or any text that changes with
 * every build of it); `indexedDB` is the browser's (null for memory alone). `now` is the clock, which tests set.
 * @param {{ core: string, indexedDB?: IDBFactory | null, budgetBytes?: number, memoryBytes?: number, now?: () => number }} options
 */
export function createXbfCache({ core, indexedDB = globalThis.indexedDB ?? null, budgetBytes = XBF_CACHE_BUDGET_BYTES,
  memoryBytes = XBF_MEMORY_BUDGET_BYTES, now = Date.now } = {}) {
  if (!core) throw new Error("a cache of the view core's answers is named by the core that made them");
  // The page's one memory, unless a budget of its own is asked for (a test's).
  const memory = memoryBytes === XBF_MEMORY_BUDGET_BYTES ? sharedMemory() : memoryStore(memoryBytes);
  let database = null;
  let opened = null;
  const opening = () => opened || (opened = openDatabase(indexedDB).then(found => (database = found)));
  const name = (kind, id) => `${core}/${kind}/${id}`;
  const stats = { hits: 0, misses: 0, writes: 0, evicted: 0, store: "pending" };
  opening().then(found => { stats.store = found ? "indexeddb" : "memory"; });

  async function readStored(keys) {
    const found = await opening();
    if (!found || !keys.length) return keys.map(() => undefined);
    try {
      const transaction = found.transaction(STORE, "readwrite");
      const store = transaction.objectStore(STORE);
      const at = now();
      const values = await Promise.all(keys.map(key => request(store.get(key)).then(entry => {
        if (!entry) return undefined;
        // Used now: the last to go (`USED_GRAIN_MS`; a clock set back marks it too).
        if (Math.abs(at - entry.used) >= USED_GRAIN_MS) store.put({ ...entry, used: at });
        return entry.value;
      })));
      await finished(transaction);
      return values;
    } catch {
      return keys.map(() => undefined);
    }
  }

  let writing = Promise.resolve();
  function writeStored(entries) {
    // One write at a time, in order: the count of what the store holds is kept by them.
    writing = writing.then(async () => {
      const found = await opening();
      if (!found) return;
      try {
        const transaction = found.transaction(STORE, "readwrite");
        const store = transaction.objectStore(STORE);
        // What the store holds, kept in one record beside the entries and changed in the same transaction as them,
        // so a write never reads the entries to count them, and two tabs never count apart.
        let total = (await request(store.get(TOTAL)))?.total || 0;
        const at = now();
        for (const { key, value, size } of entries) {
          const before = await request(store.get(key));
          total += size - (before?.size || 0);
          store.put({ key, value, size, used: at });
        }
        // Oldest-used first, until what is held is under the budget again.
        if (total > budgetBytes) {
          await new Promise((resolve, reject) => {
            const cursor = store.index("used").openCursor();
            cursor.onsuccess = () => {
              const oldest = cursor.result;
              if (!oldest || total <= budgetBytes * 0.9) { resolve(); return; }
              total -= oldest.value.size || 0;
              stats.evicted += 1;
              oldest.delete();
              oldest.continue();
            };
            cursor.onerror = () => reject(cursor.error);
          });
        }
        store.put({ key: TOTAL, total });
        await finished(transaction);
        stats.writes += entries.length;
      } catch {
        // A store that refuses a write (its quota) holds what it held: the write is a miss, never an error.
      }
    });
    return writing;
  }

  return {
    stats,
    /**
     * Each of `ids`' values of `kind`, in order (`values`: undefined for one not held), and where each was found
     * (`from`: `"memory"`, the page's own, or `"browser"`, its store).
     */
    async find(kind, ids) {
      const keys = ids.map(id => name(kind, id));
      const values = keys.map(key => memory.get(key));
      const from = values.map(value => (value === undefined ? undefined : "memory"));
      const missing = keys.flatMap((key, index) => (values[index] === undefined ? [index] : []));
      if (missing.length) {
        const found = await readStored(missing.map(index => keys[index]));
        missing.forEach((index, at) => {
          if (found[at] === undefined) return;
          values[index] = found[at];
          from[index] = "browser";
          memory.put(keys[index], found[at]);
        });
      }
      for (const value of values) { if (value === undefined) stats.misses += 1; else stats.hits += 1; }
      return { values, from };
    },
    /** Each of `ids`' values of `kind`, in order: undefined for one not held. */
    async getMany(kind, ids) { return (await this.find(kind, ids)).values; },
    async get(kind, id) { return (await this.getMany(kind, [id]))[0]; },
    /** Keep `value` (an ArrayBuffer, or anything structured clone takes) as `kind` `id`; written in the background. */
    put(kind, id, value) {
      const key = name(kind, id);
      const size = sizeOf(value);
      memory.put(key, value, size);
      return writeStored([{ key, value, size }]);
    },
    /** Several at once, in one write. */
    putMany(kind, entries) {
      const named = entries.map(([id, value]) => ({ key: name(kind, id), value, size: sizeOf(value) }));
      for (const { key, value, size } of named) memory.put(key, value, size);
      return writeStored(named);
    },
    /** The store this cache keeps entries in: "indexeddb", or "memory" where it has none. */
    async store() { return (await opening()) ? "indexeddb" : "memory"; },
    /** Wait for every write asked for so far (tests, and a page measuring what it wrote). */
    flush: () => writing,
    close() { memory.drop(`${core}/`); database?.close(); },
  };
}
