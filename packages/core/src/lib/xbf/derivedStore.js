// What a page derives of a kernel document (an `.xbf`, a STEP), looked for a piece at a time in every place that may
// hold it, nearest first, before the page derives it:
//
//   1. the page's memory          `xbfCache.js`: what this page read or derived already;
//   2. the browser's store        `xbfCache.js`: IndexedDB, which outlives the page;
//   3. the document's own store   `CadDocument.derived`, which its backend gives (`client/derivedClient.js`): a
//                                 local viewer's disk cache, or what the hosted service's machine made of a
//                                 revision it built, read-only; none where a backend has none;
//   4. the view core              `xbfDocument.js`: the only one that opens the document.
//
// A piece is its bytes, named by the module that derived it (`producer`, its SHA-256: one build's pieces are never
// another's), its kind and an id that says what it was derived from and how: a document's structure by its file and
// the name it is read under, a part's mesh by its geometry key and tessellation, an element's facts by its part's
// key, its kind and its ordinal. Each piece is looked for on its own: a document
// some of whose parts are held reads those and derives the rest.
//
// A piece found is kept in every place nearer than the one that held it, and one the page derived in all of them
// (`put`): what the disk held is in the browser from then on, and what this page meshed is on the disk for the next
// browser, the next profile, the next port. What a place answers is the reader's to check as it reads it (a
// structure, a mesh), as it checks the core's own: a store is bytes by name and nothing more, and a place that
// cannot answer answers nothing, never an error of the document's.

/**
 * @typedef {object} DerivedStore
 * @property {(kind: string, ids: readonly string[], options?: { signal?: AbortSignal }) =>
 *   Promise<{ values: (ArrayBuffer | undefined)[], from: (string | undefined)[] }>} find
 *   Each of `ids`' pieces of `kind`, in order (undefined for one no place holds), and the place each was found in:
 *   `"memory"`, `"browser"`, or the document's store's name (`"disk"`, `"service"`).
 * @property {(kind: string, id: string, options?: { signal?: AbortSignal }) => Promise<ArrayBuffer | undefined>} get
 * @property {(kind: string, id: string, bytes: ArrayBuffer) => void} put  Keep a piece the page derived, in every place.
 * @property {(kind: string, entries: readonly (readonly [string, ArrayBuffer])[]) => void} putMany
 */

/**
 * The places the pieces `producer` derives are looked for in and kept in: `cache`, the page's own (`createXbfCache`:
 * its memory and the browser's store), then `remote`, the document's store (`CadDerivedStore`); either may be none.
 * @param {{ producer: string, cache?: ReturnType<typeof import("./xbfCache.js").createXbfCache> | null,
 *   remote?: import("../../client/types.js").CadDerivedStore | null }} options
 * @returns {DerivedStore}
 */
export function createDerivedStore({ producer, cache = null, remote = null }) {
  const store = {
    async find(kind, ids, { signal } = {}) {
      const values = ids.map(() => undefined);
      const from = ids.map(() => undefined);
      if (cache && ids.length) {
        const own = await cache.find(kind, ids).catch(() => null);
        own?.values.forEach((value, at) => {
          // A piece is bytes: anything else under its name (a store an older page wrote) is none.
          if (value instanceof ArrayBuffer) { values[at] = value; from[at] = own.from[at]; }
        });
      }
      const missing = ids.flatMap((id, at) => (values[at] === undefined ? [at] : []));
      if (remote && producer && missing.length) {
        const found = await remote.read(producer, kind, missing.map(at => ids[at]), { signal }).catch(() => []);
        const nearer = [];
        missing.forEach((at, index) => {
          if (!(found[index] instanceof ArrayBuffer)) return;
          values[at] = found[index];
          from[at] = remote.name;
          nearer.push([ids[at], found[index]]);
        });
        if (nearer.length) void Promise.resolve(cache?.putMany(kind, nearer)).catch(() => {});
      }
      return { values, from };
    },
    async get(kind, id, options) { return (await store.find(kind, [id], options)).values[0]; },
    put(kind, id, bytes) { store.putMany(kind, [[id, bytes]]); },
    putMany(kind, entries) {
      if (!entries.length) return;
      void Promise.resolve(cache?.putMany(kind, entries)).catch(() => {});
      if (remote?.write && producer) void Promise.resolve(remote.write(producer, kind, entries)).catch(() => {});
    },
  };
  return store;
}

const encoder = new TextEncoder();
/** A piece that is a value (an element's facts) as its bytes: its JSON. */
export const derivedJsonBytes = value => encoder.encode(JSON.stringify(value)).buffer;
/** The value of a piece that is one, or undefined where its bytes are none (a torn file, another page's). */
export function derivedJsonValue(bytes) {
  if (!(bytes instanceof ArrayBuffer)) return undefined;
  try {
    const value = JSON.parse(new TextDecoder().decode(bytes));
    return value && typeof value === "object" ? value : undefined;
  } catch {
    return undefined;
  }
}
