// A kernel document as a backend gives a page one, for tests and the renderers' harness: a `CadDocument` whose one file
// is its `.xbf`, at its version, with the rows an engine holding its build would say of its parameters, and what its
// backend makes of it (`derived`, a store that makes what it lacks, as a local viewer's does): its structure, one XBM2
// buffer per prototype, each part's element table, and a DXF's drawing. The stand-in "`.xbf`" is the structure's JSON
// after `xbf:` (`fixtureXbf`), and its "`.dxf`" the drawing's after `dxf:` (`fixtureDxf`): what a backend makes of
// each (`madePieces`) is what it holds.

import { derivedId, xbfStem } from "../xbfDocument.js";
import { readXbmPart } from "../xbm.js";

/** A stand-in `.xbf` of `structure`: what `madePieces` reads it back as. */
export const fixtureXbf = structure => new TextEncoder().encode(`xbf:${JSON.stringify(structure)}`);
/** A stand-in `.dxf` whose drawing is `payload` (a `cad_drawing` answer): what `madePieces` draws it as. */
export const fixtureDxf = payload => new TextEncoder().encode(`dxf:${typeof payload === "string" ? payload : JSON.stringify(payload)}`);

// The look's environment image: 1 x 1, radiance 1 (RGBE 255, 255, 255, e 128), as a test's page provides it
// (`provideXbfLookEnvironment`).
export const ENGINE_ENVIRONMENT = new Uint8Array([...new TextEncoder().encode("#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 1\n"),
  255, 255, 255, 128]).buffer;

// Its bytes in a buffer of this realm's own (`ArrayBuffer`), as a page's fetch answers them: a test environment's
// encoder may answer another realm's.
const encoded = (text) => {
  const bytes = new TextEncoder().encode(text);
  const buffer = new ArrayBuffer(bytes.byteLength);
  new Uint8Array(buffer).set(bytes);
  return buffer;
};
const ELEMENT_KINDS = [["faces", "face", 3], ["edges", "edge", 4], ["vertices", "vertex", 4]];
const someFacts = (key, kind, ordinal) => ({ kind, ordinal, area: 12.5 });

/**
 * What a backend makes of a stand-in file (`fixtureXbf`, `fixtureDxf`: `bytes`) read as `name` at `version`, by piece
 * (`kind/id`, by `derivedId`'s names), each a function answering its bytes (or a promise of them), undefined for none:
 * an `.xbf`'s (or a STEP's) structure, its prototypes numbered as the reader numbers them, each part's mesh
 * (`partOf(key)`: its buffer, or a promise of it) and its element table (`facts(key, kind, ordinal)` of each element its
 * mesh names); a `.dxf`'s drawing.
 */
export function madePieces(bytes, { name, version, partOf = () => undefined, facts = someFacts }) {
  const pieces = new Map();
  const text = new TextDecoder().decode(bytes);
  const stem = xbfStem(name);
  if (text.startsWith("dxf:")) {
    pieces.set(`drawing/${derivedId.drawing(version, stem)}`, () => encoded(text.slice("dxf:".length)));
    return pieces;
  }
  if (!text.startsWith("xbf:")) return pieces;
  const structure = JSON.parse(text.slice("xbf:".length));
  const format = /\.(step|stp)$/i.test(name) ? "step" : "xbf";
  pieces.set(`structure/${derivedId.structure(format, version, stem)}`, () => encoded(JSON.stringify({ ...structure,
    prototypes: structure.prototypes.map((prototype, index) => ({ index, ...prototype })) })));
  const tessellation = structure.tessellation == null ? "" : String(structure.tessellation);
  for (const prototype of structure.prototypes) {
    const key = String(prototype.key);
    pieces.set(`mesh/${derivedId.mesh(key, tessellation)}`, () => partOf(key));
    pieces.set(`elements/${derivedId.elements(key, tessellation)}`, async () => {
      const buffer = await partOf(key);
      if (!(buffer instanceof ArrayBuffer)) return undefined;
      const mesh = readXbmPart(buffer);
      const table = {};
      for (const [rows, kind, width] of ELEMENT_KINDS) {
        table[rows] = {};
        for (let row = 0; row < mesh[rows].length / width; row += 1) {
          const ordinal = Number(mesh[rows][row * width]);
          table[rows][ordinal] = facts(key, kind, ordinal);
        }
      }
      return encoded(JSON.stringify(table));
    });
  }
  return pieces;
}

/**
 * A backend's store of what it makes of one document's version (`CadDerivedStore` with `makes`), over `pieces` (by
 * `kind/id`, as `madePieces` makes them): every read it was asked in `asked` (`[kind, ids]`), each piece told as it
 * comes (`onFound`).
 */
export function madeStore(pieces = new Map(), { name = "disk" } = {}) {
  const asked = [];
  return {
    asked, pieces, name, makes: true,
    async read(_producer, kind, ids, { signal, onFound } = {}) {
      asked.push([kind, [...ids]]);
      const found = await Promise.all(ids.map(async id => {
        const piece = pieces.get(`${kind}/${id}`);
        return typeof piece === "function" ? piece() : piece;
      }));
      signal?.throwIfAborted();
      found.forEach((piece, index) => { if (piece !== undefined) onFound?.(index, piece); });
      return found;
    },
  };
}

/**
 * A document of `structure` as an engine gives it (`CadDocument`): its file `<doc>.xbf` (or `.step`), at `version`
 * (the structure's where none), each read of its file noted in `asked`, and what the engine makes of it (`store`, its
 * `derived`), its parts from `partOf`, `parts` overriding some; `live` the rows of its parameters an engine holding its
 * build says (none: it holds none, and a preview is not to be had); `watch` that hears nothing, as a document that can
 * change has; `exports` its backend's (none by default).
 */
export function engine({ structure, partOf, parts = {}, version = null, doc = "abc123", live = null, kind = "xbf", facts = someFacts,
  exports = null }) {
  const asked = [];
  const name = `${doc}.${kind === "step" ? "step" : "xbf"}`;
  const bytes = fixtureXbf(structure);
  const at = String(version?.version || structure.version || "");
  const store = madeStore(madePieces(bytes, { name, version: at, partOf: key => parts[key] || partOf(key), facts }));
  const document = {
    id: doc, kind, name, version: at, files: [{ name, size: bytes.byteLength, version: at }],
    async read(file, { signal } = {}) {
      signal?.throwIfAborted();
      asked.push(file);
      return bytes.slice();
    },
    watch: () => () => {},
    derived: store,
    ...(exports ? { exports } : {}),
    ...(live ? { parameters: { rows: live, preview: async () => ({ document: null }) } } : {}),
  };
  return { asked, store, served: document };
}
