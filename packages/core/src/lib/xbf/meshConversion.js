// A mesh file (an STL, a 3MF or a GLB) written as another of the three by the view core's one function for it
// (`packages/libcad/include/libcad.h`'s cad_convert_mesh): the bytes `cad export part.stl part.3mf` writes -- its
// parts, names, placements, units made millimetres, colours and display materials; a GLB's textures and animations not
// carried -- with no document opened and no kernel used.
//
// Called on an instance's exports (`instance.exports`: its memory, cad_alloc, cad_free, cad_last_error and
// cad_convert_mesh), in a Worker of its own as a document is read (`libcad.js`: one file's bytes per instance, so a
// damaged file costs its own instance alone). A file the core refuses throws `MeshConversionError` with the core's one
// line; a trap (`WebAssembly.RuntimeError`) is thrown as it is, and the instance it left is not called again.

/** The mesh files the core converts between, by the name it takes. */
export const MESH_FORMATS = Object.freeze(["stl", "3mf", "glb"]);

/** What the core refused, in its own line (cad_last_error). */
export class MeshConversionError extends Error {
  constructor(message) {
    super(message);
    this.name = "MeshConversionError";
  }
}

// The most bytes one call hands the core: its lengths are 32-bit.
const MAX_GIVEN = 2 ** 32 - 1;

/**
 * `data` (a Uint8Array of a `from` file: "stl", "3mf" or "glb") as `to` (another of the three), a Uint8Array that owns
 * its buffer. `name` is the file's name: a refusal says it, and its stem names what is written.
 */
export function convertMesh(exports, data, { from, to, name = "mesh" } = {}) {
  for (const kind of [from, to]) {
    if (!MESH_FORMATS.includes(kind)) throw new MeshConversionError(`no mesh format ${JSON.stringify(kind)}: stl, 3mf or glb`);
  }
  const bytes = data instanceof Uint8Array ? data : new Uint8Array(data);
  const encoder = new TextEncoder();
  const said = encoder.encode(String(name));
  if (bytes.length > MAX_GIVEN || said.length > MAX_GIVEN) {
    throw new MeshConversionError(`the mesh is ${bytes.length} bytes, more than the core can be given`);
  }
  // One allocation for what the call is given: the file, its name, the two kinds (each ending in a zero byte), and
  // the cell the core writes the answer's length into.
  const kinds = encoder.encode(`${from}\0${to}\0`);
  const size = 4 + kinds.length + said.length + bytes.length;
  const given = exports.cad_alloc(size) >>> 0;
  if (!given) throw new MeshConversionError(`cad_alloc: ${lastError(exports) || "out of memory"}`);
  let trapped = false;  // an instance a trap left is entered no more, not even to free what it was given
  try {
    const at = { length: given, from: given + 4, to: given + 4 + from.length + 1, name: given + 4 + kinds.length };
    at.data = at.name + said.length;
    const memory = new Uint8Array(exports.memory.buffer);
    memory.set(kinds, at.from);
    memory.set(said, at.name);
    memory.set(bytes, at.data);
    const answer = exports.cad_convert_mesh(at.data, bytes.length, at.from, at.to, at.name, said.length, at.length) >>> 0;
    if (!answer) throw new MeshConversionError(lastError(exports) || "cad_convert_mesh refused");
    const length = new DataView(exports.memory.buffer).getUint32(at.length, true);
    const out = new Uint8Array(exports.memory.buffer, answer, length).slice();  // its own buffer, transferable
    exports.cad_free(answer);
    return out;
  } catch (error) {
    trapped = error instanceof WebAssembly.RuntimeError || (error instanceof RangeError && /call stack/i.test(error.message));
    throw error;
  } finally {
    if (!trapped) exports.cad_free(given);
  }
}

function lastError(exports) {
  const at = exports.cad_last_error() >>> 0;
  if (!at) return "";
  const memory = new Uint8Array(exports.memory.buffer);
  let end = at;
  while (memory[end] !== 0) end += 1;
  return new TextDecoder().decode(memory.subarray(at, end));
}
