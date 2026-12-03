// A kernel document as a backend gives a page one, for tests and the renderers' harness: a `CadDocument` whose one file
// is its `.xbf`, at its version, with the rows an engine holding its build would say of its parameters; and a view
// core that answers from fixture files -- the structure as the core writes it, and one XBM2 buffer per prototype --
// standing in for the WebAssembly module, which no unit test loads (the browser suite runs the real one). The
// stand-in's "`.xbf`" is the structure's JSON after `xbf:` (`fixtureXbf`), and its "`.dxf`" the drawing's after `dxf:`
// (`fixtureDxf`): what it opens is what it answers.

/** A stand-in `.xbf` of `structure`: what `fakeCore` reads it back as. */
export const fixtureXbf = structure => new TextEncoder().encode(`xbf:${JSON.stringify(structure)}`);
const structureOf = bytes => JSON.parse(new TextDecoder().decode(bytes).slice("xbf:".length));
/** A stand-in `.dxf` whose drawing is `payload` (a `cad_drawing` answer): what `fakeCore` draws it as. */
export const fixtureDxf = payload => new TextEncoder().encode(`dxf:${typeof payload === "string" ? payload : JSON.stringify(payload)}`);

// The look's environment image: 1 x 1, radiance 1 (RGBE 255, 255, 255, e 128), as a test's page provides it
// (`provideXbfLookEnvironment`).
export const ENGINE_ENVIRONMENT = new Uint8Array([...new TextEncoder().encode("#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 1\n"),
  255, 255, 255, 128]).buffer;

// Each stand-in is a build of its own (the page's memory of derived answers is one, by build): none reads another's.
let made = 0;

/**
 * A view core over stand-in `.xbf`s (`fixtureXbf`) and `partOf(key)` (a part's buffer by its geometry key, or a
 * promise of it): every call it was asked is in `asked` (`["mesh", index]`, `["fact", index, kind, ordinal]`...),
 * every document it opened in `opened`, and how many readers hold one now in `held`.
 */
export function fakeCore({ partOf, id = `fake-core-${(made += 1)}`, facts = (part, kind, ordinal) => ({ kind, ordinal, area: 12.5 }),
  groups = () => ({ faces: {}, edges: {} }) }) {
  const asked = [];
  const opened = [];
  let held = 0;
  return {
    asked,
    opened,
    get held() { return held; },
    id: async () => id,
    async open(bytes, { digest, stem, format = "xbf" }) {
      opened.push({ digest, stem, bytes: bytes.byteLength, ...(format === "dxf" ? { format } : {}) });
      if (format === "dxf") {
        // A stand-in DXF answers its drawing alone, the bytes after `dxf:` as they are.
        held += 1;
        let gone = false;
        return {
          drawingBytes: async () => { asked.push(["drawing"]); return new TextEncoder().encode(new TextDecoder().decode(bytes).slice("dxf:".length)); },
          release() { if (!gone) { gone = true; held -= 1; } },
        };
      }
      const structure = structureOf(bytes);
      const keyOf = index => String(structure.prototypes.find((prototype, at) => (prototype.index ?? at) === index)?.key);
      held += 1;
      let released = false;
      return {
        structureBytes: async () => {
          asked.push(["structure"]);
          // The core numbers its prototypes: a fixture written before it did is numbered here.
          return new TextEncoder().encode(JSON.stringify({ ...structure,
            prototypes: structure.prototypes.map((prototype, index) => ({ index, ...prototype })) }));
        },
        mesh: async (index) => { asked.push(["mesh", index]); return partOf(keyOf(index)); },
        fact: async (index, kind, ordinal) => { asked.push(["fact", index, kind, ordinal]); return facts(index, kind, ordinal); },
        groups: async (index) => { asked.push(["groups", index]); return groups(index); },
        exportBytes: async (format) => { asked.push(["export", format]); return new TextEncoder().encode(format); },
        release() { if (!released) { released = true; held -= 1; } },
      };
    },
    dispose() {},
  };
}

/**
 * A document of `structure` as an engine gives it (`CadDocument`): its file `<doc>.xbf`, at `version` (the
 * structure's where none), each read of it noted in `asked`; `live` the rows of its parameters an engine holding its
 * build says (none: it holds none, and a preview is not to be had); `watch` that hears nothing, as a document that can
 * change has. Its parts from `partOf`, `parts` overriding some, read by `core` (a stand-in's where none).
 */
export function engine({ structure, partOf, parts = {}, version = null, doc = "abc123", live = null, core = null, kind = "xbf" }) {
  const asked = [];
  const name = `${doc}.${kind === "step" ? "step" : "xbf"}`;
  const bytes = fixtureXbf(structure);
  const at = String(version?.version || structure.version || "");
  const viewCore = core || fakeCore({ partOf: key => parts[key] || partOf(key) });
  const document = {
    id: doc, kind, name, version: at, files: [{ name, size: bytes.byteLength, version: at }],
    async read(file, { signal } = {}) {
      signal?.throwIfAborted();
      asked.push(file);
      return bytes.slice();
    },
    watch: () => () => {},
    ...(live ? { parameters: { rows: live, preview: async () => ({ document: null }) } } : {}),
  };
  return { asked, core: viewCore, served: document };
}
