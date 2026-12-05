// A robot read from its document, on every host: an engine's (its document read and each file by the name it lists,
// `createEngineDocuments`), a share's and files in hand (`openLocalDocument`). The payload is the page's resolver's,
// held to the engine's former payloads by its recorded fixtures (`robotDescription.test.js`); what these hold is which
// files a robot reads, by what name, what it reuses when one of them moves, and what it says of one it cannot draw.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import { JSDOM } from "jsdom";

import { createEngineDocuments } from "../../client/engineDocuments.js";
import { openLocalDocument } from "../../client/localFiles.js";
import { resetMeshDecodes } from "../render/meshDocument.js";
import { loadRobotDocument, resolveRobotDocument, ROBOT_PRIMITIVE } from "./loadRobot.js";

const { DOMParser } = new JSDOM().window;
const encode = text => new TextEncoder().encode(text);
const sha = bytes => createHash("sha256").update(bytes).digest("hex");
const FIXTURES = new URL("./__fixtures__/descriptions/", import.meta.url);
const fixture = name => new Uint8Array(readFileSync(new URL(name, FIXTURES)));

/** A binary STL of one triangle, `at` along x. */
function stl(at = 0) {
  const bytes = new Uint8Array(84 + 50);
  const view = new DataView(bytes.buffer);
  view.setUint32(80, 1, true);
  [at, 0, 0, at + 1, 0, 0, at, 1, 0].forEach((value, index) => view.setFloat32(84 + 12 + index * 4, value, true));
  return bytes;
}
/** A glTF (JSON) of one triangle whose buffer is the file `uri` beside it. */
function gltf(uri) {
  const positions = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]);
  return { json: encode(JSON.stringify({ asset: { version: "2.0" }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }], buffers: [{ uri, byteLength: positions.byteLength }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: positions.byteLength }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: "VEC3", min: [0, 0, 0], max: [1, 1, 0] }] })), buffer: new Uint8Array(positions.buffer) };
}

const ARM = `<robot name="arm">
  <link name="base"><visual><geometry><box size="0.1 0.1 0.1"/></geometry></visual></link>
  <link name="upper"><visual><geometry><mesh filename="package://arm/meshes/upper.stl"/></geometry></visual></link>
  <link name="tool"><visual><geometry><mesh filename="/opt/tools/tool.stl"/></geometry></visual></link>
  <link name="hand"><visual><geometry><mesh filename="meshes/hand.glb"/></geometry></visual></link>
  <joint name="lift" type="revolute"><parent link="base"/><child link="upper"/><axis xyz="0 1 0"/><limit lower="-1" upper="1" effort="1" velocity="1"/></joint>
  <joint name="mount" type="fixed"><parent link="upper"/><child link="tool"/></joint>
  <joint name="grip" type="fixed"><parent link="upper"/><child link="hand"/></joint>
</robot>`;

/**
 * An engine holding one robot, `files()` each `[name, bytes, version]` (its description first) with `facts()` beside
 * them, answering the document routes as the engine does (`GET /api/documents?path=`, `.../file?name=`).
 */
function engine({ files, facts = () => ({}), path = "/work/desc/arm.urdf", kind = "urdf" }) {
  const asked = [];
  const together = () => files().map(([name, , version]) => `${name}:${version}`).join("|");
  const fetch = async (url) => {
    const { pathname, searchParams } = new URL(url);
    asked.push(`${pathname.endsWith("/file") ? `file ${searchParams.get("name")}` : "read"}`);
    if (pathname === "/api/documents" && searchParams.get("path") === path) {
      return Response.json({ id: "d1", kind, name: path.split("/").pop(), version: together(),
        files: files().map(([name, bytes, version]) => ({ name, size: bytes.byteLength, version })), facts: facts() });
    }
    if (pathname === "/api/documents/d1/file") {
      const found = files().find(([name]) => name === searchParams.get("name"));
      return found ? new Response(found[1].slice(), { headers: { "x-cad-version": found[2] } }) : Response.json({ error: "no file" }, { status: 404 });
    }
    return Response.json({ error: "no route" }, { status: 404 });
  };
  return { documents: createEngineDocuments({ origin: "http://engine.test", fetch }), asked, path };
}

test.beforeEach(() => resetMeshDecodes());
test.before(() => { globalThis.ProgressEvent ||= class { constructor(type, values) { this.type = type; Object.assign(this, values); } }; });

test("an engine's robot: its descriptions and every mesh read by the names its document lists, a package's and an absolute reference's among them, and a primitive meshed in the page", async () => {
  const hand = gltf("hand.bin");
  let upper = stl(0);
  let upperVersion = "u1";
  const files = () => [["arm.urdf", encode(ARM), "a1"], ["../vendor/arm/meshes/upper.stl", upper, upperVersion],
    ["/opt/tools/tool.stl", stl(5), "t1"], ["meshes/hand.glb", hand.json, "h1"], ["meshes/hand.bin", hand.buffer, "b1"]];
  const facts = () => ({ packages: { arm: "../vendor/arm" }, references: { "/opt/tools/tool.stl": "/opt/tools/tool.stl" } });
  const { documents, asked, path } = engine({ files, facts });
  const document = await documents.open(path);
  const counted = [];
  const first = await loadRobotDocument(document, { DOMParser, onMeshes: (done, total) => counted.push(`${done}/${total}`) });
  assert.deepEqual(first.robot.visuals.map(visual => visual.mesh.url),
    [`${ROBOT_PRIMITIVE}${first.robot.visuals[0].mesh.url.slice(ROBOT_PRIMITIVE.length)}`, "../vendor/arm/meshes/upper.stl", "/opt/tools/tool.stl", "meshes/hand.glb"]);
  const primitive = first.robot.visuals[0].mesh.url.slice(ROBOT_PRIMITIVE.length);
  assert.equal(sha(first.resolution.primitives.get(primitive)), primitive, "a primitive is the GLB its digest names");
  assert.deepEqual(first.parts.map(part => part.link), ["base", "upper", "tool", "hand"]);
  assert.deepEqual(counted, ["0/4", "1/4", "2/4", "3/4", "4/4"]);
  assert.deepEqual(asked.sort(), ["file ../vendor/arm/meshes/upper.stl", "file /opt/tools/tool.stl", "file arm.urdf", "file meshes/hand.bin",
    "file meshes/hand.glb", "read"]);

  // A mesh file moves: the robot's document moves with it, and read again with what it was, only that file is read.
  upper = stl(2);
  upperVersion = "u2";
  asked.length = 0;
  const moved = await documents.open(path);
  assert.notEqual(moved.version, document.version, "a robot's version is its files' together");
  const second = await loadRobotDocument(moved, { DOMParser, previous: first, previousDocument: document });
  assert.equal(second.resolution, first.resolution, "no description moved: the robot is not resolved again");
  assert.deepEqual(asked, ["read", "file ../vendor/arm/meshes/upper.stl"]);
  assert.equal(second.meshes.get("meshes/hand.glb"), first.meshes.get("meshes/hand.glb"));
  assert.notEqual(second.meshes.get("../vendor/arm/meshes/upper.stl"), first.meshes.get("../vendor/arm/meshes/upper.stl"));
});

test("a file there that no page reads is there all the same, and a mesh that cannot be read names its link", async () => {
  const obj = '<robot name="r"><link name="a"><visual><geometry><mesh filename="part.obj"/></geometry></visual></link></robot>';
  const unsent = engine({ files: () => [["r.urdf", encode(obj), "1"]], facts: () => ({ unsent: ["part.obj"] }), path: "/w/r.urdf" });
  await assert.rejects(loadRobotDocument(await unsent.documents.open(unsent.path), { DOMParser }), /names 'part.obj', a .obj the viewer cannot draw/);
  const broken = '<robot name="r"><link name="a"><visual><geometry><mesh filename="part.stl"/></geometry></visual></link></robot>';
  const garbled = engine({ files: () => [["r.urdf", encode(broken), "1"], ["part.stl", encode("not a mesh at all"), "1"]], path: "/w/r.urdf" });
  await assert.rejects(loadRobotDocument(await garbled.documents.open(garbled.path), { DOMParser }), /^Error: Link “a” mesh “part\.stl”: /);
});

test("an SRDF is drawn on its URDF, which its document names; a share's robot is resolved with what its manifest says beside its files", async () => {
  const kinds = { "robot/kinds.srdf": fixture("kinds.srdf"), "robot/kinds.urdf": fixture("kinds.urdf") };
  const held = new Map(Object.entries(kinds));
  const versions = new Map([...held].map(([path, bytes]) => [path, { bytes: bytes.byteLength, sha256: sha(bytes) }]));
  const share = await openLocalDocument({ read: async path => held.get(path) ?? null, list: () => held.keys(), versions,
    path: "robot/kinds.srdf", kind: "srdf", urdf: "robot/kinds.urdf", DOMParser });
  assert.equal(share.document.facts.urdf, "robot/kinds.urdf");
  // Its meshes are not among its files: the resolver says which, as the engine would.
  await assert.rejects(resolveRobotDocument(share.document, { DOMParser }), /missing mesh file/);
  share.dispose();

  // A mesh a share left out is said as the share's manifest said it, and the refusal names the version it is of.
  const description = '<robot name="r"><link name="a"><visual><geometry><mesh filename="../parts/tip.stl"/></geometry></visual></link></robot>';
  const leftOut = [{ name: "../parts/tip.stl", reason: "outside", said: "left out, outside the project" }];
  const leaving = await openLocalDocument({ files: { "r.urdf": encode(description) }, path: "r.urdf", leftOut, DOMParser });
  assert.deepEqual(leaving.document.facts, { leftOut });
  await assert.rejects(loadRobotDocument(leaving.document, { DOMParser }), (error) => {
    assert.match(error.message, /^error: left_out_mesh_file at \/robot\/link\[@name='a'\]\/visual\/geometry\/mesh: r.urdf references mesh file '..\/parts\/tip.stl', left out, outside the project, so the viewer does not read it, as a share of the robot would not hold it$/);
    assert.equal(error.version, leaving.document.version, "a refusal names the version it is of");
    return true;
  });
  leaving.dispose();
});
