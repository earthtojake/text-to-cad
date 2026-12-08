// What a page reads of a kernel document (an `.xbf`, a STEP) where its backend does not make it for the page -- a
// parameter preview, files in hand, a hosted share -- looked for a piece at a time in the document's own store before
// the page derives it:
//
//   1. the document's own store   `CadDocument.derived`, which its backend gives (`client/derivedClient.js`): what
//                                 the hosted service's machine made of a revision it built, read-only; none where a
//                                 backend has none;
//   2. the view core              `xbfDocument.js`: the only one that opens the document.
//
// A document whose backend makes what it lacks (a local viewer's, `CadDerivedStore.makes`) is read from it alone, never
// through here (`xbfDocument.js`). A piece is its bytes, named by the module that reads it (`producer`, its SHA-256),
// its kind and an id that says what it was made from and how: a document's structure by its file and the name it is
// read under, a part's mesh by its geometry key and tessellation. Each piece is looked for on its own: a document
// some of whose parts are held reads those and derives the rest. What the page derives is kept nowhere but in the
// page's hold of the document. What a store answers is the reader's to check as it reads it (a structure, a mesh), as
// it checks the core's own: a store is bytes by name and nothing more, and one that cannot answer answers nothing,
// never an error of the document's.

/**
 * @typedef {object} DerivedStore
 * @property {(kind: string, ids: readonly string[], options?: { signal?: AbortSignal }) =>
 *   Promise<{ values: (ArrayBuffer | undefined)[], from: (string | undefined)[] }>} find
 *   Each of `ids`' pieces of `kind`, in order (undefined for one the store does not hold), and the place each was
 *   found in: the document's store's name (`"service"`).
 */

/**
 * The document's store `remote` (`CadDerivedStore`) as the pieces `producer` reads are looked for in it.
 * @param {{ producer: string, remote: import("../../client/types.js").CadDerivedStore }} options
 * @returns {DerivedStore}
 */
export function createDerivedStore({ producer, remote }) {
  return {
    async find(kind, ids, { signal } = {}) {
      const values = ids.map(() => undefined);
      const from = ids.map(() => undefined);
      if (!producer || !ids.length) return { values, from };
      const found = await remote.read(producer, kind, ids, { signal }).catch(() => []);
      ids.forEach((_, at) => {
        if (!(found[at] instanceof ArrayBuffer)) return;
        values[at] = found[at];
        from[at] = remote.name;
      });
      return { values, from };
    },
  };
}
