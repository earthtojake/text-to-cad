// The mesh conversion's wrapper over an instance's exports (meshConversion.js), against a stand-in of the ABI's
// calls over a real WebAssembly.Memory: what it hands cad_convert_mesh (the file, its two kinds, its name), the answer
// copied out in its own buffer, every allocation freed, the core's refusal said in its own line, a trapped instance
// entered no more. The module itself converts under libcad's checks (packages/libcad/tools/meshes.mjs, which calls
// this wrapper on the real module).
import assert from "node:assert/strict";
import test from "node:test";

import { MESH_FORMATS, MeshConversionError, convertMesh } from "./meshConversion.js";

const text = bytes => new TextDecoder().decode(bytes);

/** A stand-in instance: a bump allocator over one page of memory, and cad_convert_mesh as `convert` answers it. */
function standIn(convert) {
  const memory = new WebAssembly.Memory({ initial: 1, maximum: 4 });
  const live = new Map();
  const calls = [];
  let next = 1024;
  let error = 0;
  const bytes = () => new Uint8Array(memory.buffer);
  const cstr = at => { let end = at; while (bytes()[end]) end += 1; return text(bytes().subarray(at, end)); };
  const alloc = size => {
    if (next + size > memory.buffer.byteLength) memory.grow(1);  // a grown memory: views are taken again
    const at = next;
    next += (size + 7) & ~7;
    live.set(at, size);
    return at;
  };
  const exports = {
    memory,
    cad_alloc: alloc,
    cad_free: at => { assert.ok(live.delete(at), `freed ${at}, which was not allocated`); },
    cad_last_error: () => error,
    cad_convert_mesh(data, size, from, to, name, nameLength, outLength) {
      const given = { data: bytes().slice(data, data + size), from: cstr(from), to: cstr(to),
        name: text(bytes().subarray(name, name + nameLength)) };
      calls.push(given);
      const answer = convert(given);
      if (typeof answer === "string") {  // a refusal: its line, and no answer
        const line = new TextEncoder().encode(`${answer}\0`);
        error = alloc(line.length);
        live.delete(error);  // the core's own, never freed by the host
        bytes().set(line, error);
        return 0;
      }
      const at = alloc(answer.length);
      bytes().set(answer, at);
      new DataView(memory.buffer).setUint32(outLength, answer.length, true);
      return at;
    },
  };
  return { exports, calls, live };
}

test("a file is handed over with its kinds and name, and its answer comes back in its own buffer", () => {
  const { exports, calls, live } = standIn(({ data }) => data.map(byte => byte + 1));
  const answer = convertMesh(exports, new Uint8Array([1, 2, 3]), { from: "stl", to: "glb", name: "bracket – v2.stl" });
  assert.deepEqual([...answer], [2, 3, 4]);
  assert.equal(answer.byteOffset, 0);
  assert.equal(answer.buffer.byteLength, 3, "the answer owns its buffer: transferable, and no view of the instance");
  assert.deepEqual(calls.map(({ from, to, name }) => [from, to, name]), [["stl", "glb", "bracket – v2.stl"]]);
  assert.equal(live.size, 0, "what was given and what was answered are both freed");
});

test("a file larger than the instance's memory grows it and still reads whole", () => {
  const big = new Uint8Array(100_000).map((_, at) => at % 251);
  const { exports, live } = standIn(({ data }) => data.slice(0, 10));
  assert.deepEqual([...convertMesh(exports, big, { from: "3mf", to: "stl", name: "plate.3mf" })], [...big.slice(0, 10)]);
  assert.equal(live.size, 0);
});

test("the core's refusal is thrown in its own line, and nothing is left allocated", () => {
  const { exports, live } = standIn(() => "an STL is not written from another STL: the file already is one");
  assert.throws(() => convertMesh(exports, new Uint8Array([0]), { from: "glb", to: "stl", name: "x.glb" }),
    error => error instanceof MeshConversionError && error.message === "an STL is not written from another STL: the file already is one");
  assert.equal(live.size, 0);
});

test("a kind the core does not convert is refused before the instance is called", () => {
  const { exports, calls } = standIn(() => new Uint8Array(0));
  assert.deepEqual(MESH_FORMATS, ["stl", "3mf", "glb"]);
  for (const [from, to] of [["obj", "stl"], ["stl", "step"], [undefined, "glb"]]) {
    assert.throws(() => convertMesh(exports, new Uint8Array(0), { from, to }), MeshConversionError);
  }
  assert.equal(calls.length, 0);
});

test("an instance that trapped is entered no more: what it was given is not freed", () => {
  const { exports, live } = standIn(() => { throw new WebAssembly.RuntimeError("memory access out of bounds"); });
  assert.throws(() => convertMesh(exports, new Uint8Array([9]), { from: "stl", to: "3mf" }), WebAssembly.RuntimeError);
  assert.equal(live.size, 1, "the trapped instance's allocation is left as the trap found it");
});
