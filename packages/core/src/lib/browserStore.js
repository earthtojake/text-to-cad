// The page's store of bytes it keeps by name -- its memory, then the browser's -- for what a host keeps beside its
// backend: a host whose fetch the browser's HTTP cache does not see keeps the files of the documents it read (a
// `CadFileStore`) and the view core's module (`libcad.js`'s `createViewCoreAt`, `keep`) in it. What a page draws of a kernel document is its backend's to make and keep, never
// this store's. Every entry is named under its store's `name`, so two stores never read each other's entries.
//
// The store is IndexedDB, one database for every store, which outlives a reload and a closed tab and is the
// browser's to evict under pressure; within it, entries are let go oldest-used first once they hold more than
// `budgetBytes`. Where IndexedDB is not there or refuses (a frame of an opaque origin, as the CAD app's in an
// agent's app; a private window that refuses it; a full disk), the store is memory only, for the page's life, under
// one budget for the whole page (every store shares it): everything still works, a reload fetches again. A failed
// read or write is a miss, never an error of the document's.

const DATABASE = "cad-view-cache";
// The record that holds how many bytes the entries hold: in no index, so no eviction ever takes it.
const TOTAL = "\u0000total";
const STORE = "entries";
// 2: the database an earlier page kept what it derived of documents in is emptied as it opens (`openDatabase`).
const VERSION = 2;
/** What the browser's store holds at most before the oldest-used entries go. */
export const BROWSER_STORE_BUDGET_BYTES = 512 * 2 ** 20;
/** What the page's memory holds at most, for every store of the page together, where there is no database (or beside it, for this page's reads). */
export const BROWSER_MEMORY_BUDGET_BYTES = 192 * 2 ** 20;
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

// The page's memory of what every store keeps: one under one budget for the page as a whole, however many stores it
// makes, each entry named by its store (`<name>/...`).
let pageMemory = null;
const sharedMemory = () => pageMemory || (pageMemory = memoryStore(BROWSER_MEMORY_BUDGET_BYTES));
/** How many bytes the page's memory holds now (every store's that shares it). */
export const browserMemoryBytes = () => (pageMemory ? pageMemory.bytes : 0);

const request = (asked) => new Promise((resolve, reject) => {
  asked.onsuccess = () => resolve(asked.result);
  asked.onerror = () => reject(asked.error);
});
const finished = (transaction) => new Promise((resolve, reject) => {
  transaction.oncomplete = () => resolve();
  transaction.onabort = transaction.onerror = () => reject(transaction.error || new Error("the store's transaction failed"));
});

/** The database, opened (made where it is not), or null where this page has none. */
async function openDatabase(indexedDB) {
  if (!indexedDB?.open) return null;
  try {
    const opening = indexedDB.open(DATABASE, VERSION);
    opening.onupgradeneeded = () => {
      // An earlier layout's entries (what pages derived of documents, before their backend made it) are let go whole.
      if (opening.result.objectStoreNames.contains(STORE)) opening.result.deleteObjectStore(STORE);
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
 * A store of the page's (the module's head says whose). `name` names its entries apart from every other store's;
 * `indexedDB` is the browser's (null for memory alone); `memoryBytes` 0 keeps nothing in memory. `now` is the clock,
 * which tests set.
 * @param {{ name: string, indexedDB?: IDBFactory | null, budgetBytes?: number, memoryBytes?: number, now?: () => number }} options
 */
export function createBrowserStore({ name: storeName, indexedDB = globalThis.indexedDB ?? null, budgetBytes = BROWSER_STORE_BUDGET_BYTES,
  memoryBytes = BROWSER_MEMORY_BUDGET_BYTES, now = Date.now } = {}) {
  if (!storeName) throw new Error("a browser store is named, so that no other store reads its entries");
  // The page's one memory, unless a budget of its own is asked for (a test's, or none).
  const memory = memoryBytes === BROWSER_MEMORY_BUDGET_BYTES ? sharedMemory() : memoryStore(memoryBytes);
  let database = null;
  let opened = null;
  const opening = () => opened || (opened = openDatabase(indexedDB).then(found => (database = found)));
  const name = (kind, id) => `${storeName}/${kind}/${id}`;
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
        // A database that refuses a write (its quota) holds what it held: the write is a miss, never an error.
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
    /** Where this store keeps its entries: "indexeddb", or "memory" where it has none. */
    async store() { return (await opening()) ? "indexeddb" : "memory"; },
    /** Wait for every write asked for so far (tests, and a page measuring what it wrote). */
    flush: () => writing,
    close() { memory.drop(`${storeName}/`); database?.close(); },
  };
}
