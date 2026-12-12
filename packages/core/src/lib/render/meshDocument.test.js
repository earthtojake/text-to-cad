// A mesh file read from its document: its bytes by name and nothing fetched by an address, a GLB's files beside it read
// by their names among the document's files, a Git LFS pointer said as one, and the page's ONE bounded memory of
// decodes, by the document's id, the file's name and its version.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import { gitLfsPointerDetails, loadMeshDocument, meshDecodes, readMeshFile, readMeshPrimitive, resetMeshDecodes } from "./meshDocument.js";

/** A binary STL of `count` triangles. */
function stl(count = 1, at = 0) {
  const bytes = new Uint8Array(84 + count * 50);
  const view = new DataView(bytes.buffer);
  view.setUint32(80, count, true);
  for (let triangle = 0; triangle < count; triangle += 1) {
    [at, 0, 0, at + 1, 0, 0, at, 1, 0].forEach((value, index) => view.setFloat32(84 + triangle * 50 + 12 + index * 4, value, true));
  }
  return bytes;
}

/** A document over `files` (name to bytes and version), as every backend answers one: each read a copy, counted. */
function documentOf(files, { id = "doc", kind = "stl" } = {}) {
  const reads = [];
  const listed = Object.entries(files);
  return {
    reads,
    id, kind, name: listed[0][0].split("/").pop(), version: listed.map(([, file]) => file.version).join("+"),
    files: listed.map(([name, file]) => ({ name, size: file.bytes.byteLength, version: file.version })),
    async read(name, { signal } = {}) {
      signal?.throwIfAborted();
      reads.push(name);
      if (!files[name]) throw Object.assign(new Error(`no ${name}`), { status: 404 });
      return files[name].bytes.slice();
    },
  };
}

/** A glTF (JSON) of one triangle whose buffer is a file beside it, at `uri`. */
function gltfNaming(uri) {
  const positions = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]);
  const json = new TextEncoder().encode(JSON.stringify({ asset: { version: "2.0" }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }], buffers: [{ uri, byteLength: positions.byteLength }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: positions.byteLength }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: "VEC3", min: [0, 0, 0], max: [1, 1, 0] }] }));
  return { json, buffer: new Uint8Array(positions.buffer) };
}

test.beforeEach(() => resetMeshDecodes());
test.before(() => { globalThis.ProgressEvent ||= class { constructor(type, values) { this.type = type; Object.assign(this, values); } }; });

test("an STL is read by its name and decoded once for its version: a file opened again decodes nothing", async () => {
  const document = documentOf({ "part.stl": { bytes: stl(2), version: "v1" } });
  const { kind, meshData } = await loadMeshDocument(document);
  assert.equal(kind, "stl");
  assert.equal(meshData.vertices.length, 2 * 9);
  const again = await loadMeshDocument(document);
  assert.equal(again.meshData, meshData, "the decode is the page's, by the document, the file and its version");
  assert.deepEqual(document.reads, ["part.stl"]);
  // Another version of the file is another decode; another document's file of the same name and version is its own.
  const moved = documentOf({ "part.stl": { bytes: stl(3), version: "v2" } });
  assert.equal((await loadMeshDocument(moved)).meshData.vertices.length, 3 * 9);
  const other = documentOf({ "part.stl": { bytes: stl(1), version: "v1" } }, { id: "other" });
  assert.equal((await loadMeshDocument(other)).meshData.vertices.length, 9);
  assert.equal(meshDecodes().count, 3);
});

test("the memory of decodes is bounded: past its budget the decodes used longest ago go first", async () => {
  const one = documentOf({ "a.stl": { bytes: stl(100), version: "1" } }, { id: "a" });
  const two = documentOf({ "b.stl": { bytes: stl(100), version: "1" } }, { id: "b" });
  const { meshData } = await loadMeshDocument(one);
  const each = meshDecodes().bytes;
  resetMeshDecodes({ budget: each * 1.5 });
  await loadMeshDocument(one);
  await loadMeshDocument(two);
  assert.deepEqual([meshDecodes().count, meshDecodes().bytes], [1, each], "one fits");
  assert.notEqual((await loadMeshDocument(one)).meshData, meshData, "the first went, and is read again");
  assert.deepEqual(one.reads, ["a.stl", "a.stl", "a.stl"]);
  // A decode larger than the whole budget is read through and not kept.
  resetMeshDecodes({ budget: 10 });
  await loadMeshDocument(two);
  assert.equal(meshDecodes().count, 0);
});

test("a GLB's files beside it are its document's, read by the names they have there; one it does not list is refused", async () => {
  const { json, buffer } = gltfNaming("data/body%20buffer.bin");
  const document = documentOf({ "meshes/hand.glb": { bytes: json, version: "g1" }, "meshes/data/body buffer.bin": { bytes: buffer, version: "b1" } }, { kind: "glb" });
  const decoded = await readMeshFile(document, "meshes/hand.glb", "glb");
  assert.equal(decoded.meshData.vertices.length, 9);
  assert.deepEqual(decoded.beside, ["meshes/data/body buffer.bin"]);
  assert.deepEqual(document.reads, ["meshes/hand.glb", "meshes/data/body buffer.bin"]);
  // Its buffer moved: the GLB at the same version is decoded again, with it.
  const moved = documentOf({ "meshes/hand.glb": { bytes: json, version: "g1" }, "meshes/data/body buffer.bin": { bytes: buffer, version: "b2" } }, { kind: "glb" });
  assert.notEqual((await readMeshFile(moved, "meshes/hand.glb", "glb")).meshData, decoded.meshData);
  // As the viewer shows a GLB: its native document, its buffer read beside it.
  const native = await loadMeshDocument(document);
  assert.equal(native.kind, "glb");
  assert.ok(native.glb.scene, "the GLB's own scene");
  const alone = documentOf({ "hand.glb": { bytes: json, version: "g1" } }, { kind: "glb" });
  await assert.rejects(loadMeshDocument(alone), /hand\.glb names data\/body%20buffer\.bin, and no file is at data\/body buffer\.bin/);
  // A GLB named from outside its document's folder (a robot's mesh in another folder) reads its buffer beside itself.
  const elsewhere = documentOf({ "arm.urdf": { bytes: new Uint8Array(1), version: "1" }, "../vendor/hand.glb": { bytes: json, version: "g1" },
    "../vendor/data/body buffer.bin": { bytes: buffer, version: "b1" } }, { kind: "urdf", id: "elsewhere" });
  assert.deepEqual((await readMeshFile(elsewhere, "../vendor/hand.glb", "glb")).beside, ["../vendor/data/body buffer.bin"]);
  const outside = documentOf({ "hand.glb": { bytes: gltfNaming("../secret.bin").json, version: "g1" } }, { kind: "glb" });
  await assert.rejects(loadMeshDocument(outside), /may load only a file beside it/);
  const remote = documentOf({ "hand.glb": { bytes: gltfNaming("https://elsewhere.test/b.bin").json, version: "g1" } }, { kind: "glb" });
  await assert.rejects(loadMeshDocument(remote), /may load only a file beside it/);
});

test("a decode handed back as `previous` is kept where its file did not move since the document it was read of; a primitive is decoded once by its digest", async () => {
  const document = documentOf({ "a.stl": { bytes: stl(1), version: "1" }, "b.stl": { bytes: stl(1), version: "1" } });
  const first = await readMeshFile(document, "a.stl", "stl");
  resetMeshDecodes();
  const other = documentOf({ "a.stl": { bytes: stl(1), version: "1" }, "b.stl": { bytes: stl(3), version: "2" } });
  assert.equal(await readMeshFile(other, "a.stl", "stl", { previous: first, previousDocument: document }), first,
    "the previous decode, though the page forgot it: another file moved, not this one");
  assert.deepEqual([document.reads, other.reads], [["a.stl"], []]);
  const moved = documentOf({ "a.stl": { bytes: stl(2), version: "2" } });
  assert.notEqual(await readMeshFile(moved, "a.stl", "stl", { previous: first, previousDocument: document }), first);
  const glb = new Uint8Array(readFileSync(new URL("./fixtures/pair.glb", import.meta.url)));
  const primitive = await readMeshPrimitive("digest", glb);
  assert.equal((await readMeshPrimitive("digest", glb)).meshData, primitive.meshData);
});

test("a Git LFS pointer is said as one, before anything parses it", async () => {
  const oid = "b".repeat(64);
  const pointer = new TextEncoder().encode(["version https://git-lfs.github.com/spec/v1", `oid sha256:${oid}`, "size 24992", ""].join("\n"));
  assert.deepEqual(gitLfsPointerDetails(pointer), { oid, size: 24992 });
  assert.equal(gitLfsPointerDetails(stl()), null);
  for (const [name, kind, label] of [["a.glb", "glb", "GLB file"], ["a.3mf", "3mf", "3MF file"], ["a.stl", "stl", "STL file"]]) {
    await assert.rejects(loadMeshDocument(documentOf({ [name]: { bytes: pointer, version: "1" } }, { kind })),
      new RegExp(`^Error: ${label} is a Git LFS pointer, not downloaded mesh data: ${name.replace(".", "\\.")}\\. sha256:${oid}\\. Expected LFS object size: 24992 bytes`));
  }
});

test("a read stopped is stopped, and nothing of it is kept", async () => {
  const document = documentOf({ "part.stl": { bytes: stl(1), version: "v1" } });
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(loadMeshDocument(document, { signal: controller.signal }), error => error.name === "AbortError");
  assert.equal(meshDecodes().count, 0);
});
