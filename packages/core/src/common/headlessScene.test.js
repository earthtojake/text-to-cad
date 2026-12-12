// The parity page's headless stage draws a GLB, an STL, a 3MF and a robot with the scene
// its VIEWER renderer draws: the same loader, the same builder, the same look, the same
// pose. These hold the seams where a second path would creep back in: which builder a job
// reaches, how the scene is dressed, what sizes the ground, who owns which buffers and how a
// robot is posed.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import * as THREE from "three";

import { deformedGlb } from "../lib/render/__tests__/deformedGlb.js";
import { buildGlbDocumentFromBuffer, buildMeshDataFromGlbBuffer } from "../lib/render/glbMeshData.js";
import { buildMeshDataFromStlBuffer } from "../lib/render/stlMeshData.js";
import { ARM, ARM_SRDF, robotOf } from "../lib/urdf/__tests__/robotFixtures.js";
import { jointDeltas } from "./articulation.js";
import { headlessSceneDress, headlessSceneFamily, headlessSceneModel } from "./headlessScene.js";
import { captureModel, projectedVisibleGeometryFrame, renderJobContext } from "./renderMeshScene.js";
import { resolveSceneSurfaceLook, resolveViewSceneSettings } from "./sceneSettings.js";
import { EDGELESS_VIEW_FEATURES } from "./viewSettings.js";

const job = (kind, extra = {}) => ({ resolved: { kind, url: `/__render_asset/part.${kind}`, inputPath: `/models/part.${kind}` }, ...extra });

function box([x, y, z], size) {
  const [a, b, c] = [x + size, y + size, z + size];
  const corners = [[x, y, z], [a, y, z], [a, b, z], [x, b, z], [x, y, c], [a, y, c], [a, b, c], [x, b, c]];
  const faces = [[0, 2, 1, 0, 3, 2], [4, 5, 6, 4, 6, 7], [0, 1, 5, 0, 5, 4], [2, 3, 7, 2, 7, 6], [1, 2, 6, 1, 6, 5], [3, 0, 4, 3, 4, 7]];
  return new Float32Array(faces.flat().flatMap(index => corners[index]));
}
// cad's exports of two boxes, a polished red base and a blue rider (`fixtures/README.md`):
// `pair.glb` static, and `pair.slide.glb` with the rider's clip, one named node per occurrence.
function glbBytes(name = "pair.glb") {
  const bytes = readFileSync(new URL(`../lib/render/fixtures/${name}`, import.meta.url));
  return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
}
// A binary STL of two separate boxes: 24 triangles, one object.
function stlBytes() {
  const triangles = [...box([0, 0, 0], 10), ...box([20, 0, 0], 5)];
  const count = triangles.length / 9;
  const buffer = new ArrayBuffer(84 + count * 50);
  const view = new DataView(buffer);
  view.setUint32(80, count, true);
  for (let triangle = 0; triangle < count; triangle += 1) {
    for (let value = 0; value < 9; value += 1) view.setFloat32(84 + triangle * 50 + 12 + value * 4, triangles[triangle * 9 + value], true);
  }
  return buffer;
}
const settingsFor = (look, kind = "stl") => renderJobContext({ bounds: { min: [0, 0, 0], max: [1, 1, 1] }, partCount: 2 }, job(kind, look)).sceneSettings;
const DISPLAYS = {
  "solid light": { display: { mode: "solid", appearance: "light" } },
  "solid dark": { display: { mode: "solid", appearance: "dark" } },
  preview: { preview: true },
  parts: { display: { mode: "parts" } },
  "parts dark": { display: { mode: "parts", appearance: "dark" } }
};
function materialState(object3D) {
  const rows = [];
  object3D.traverse((object) => {
    if (!object.isMesh) return;
    const material = object.material;
    rows.push([object.name, material.type, material.color.getHexString(), material.roughness ?? null, material.metalness ?? null,
      material.clearcoat ?? null, material.emissive?.getHexString() ?? null, material.emissiveIntensity ?? null,
      material.opacity, material.transparent, material.side, object.receiveShadow]);
  });
  return rows;
}

test("every file family the parity page draws reaches its viewer builder; a STEP model and a drawing do not", async () => {
  for (const kind of ["glb", "stl", "3mf", "urdf", "srdf"]) assert.ok(headlessSceneFamily(job(kind)), kind);
  for (const kind of ["step", "stp", "dxf", ""]) assert.equal(headlessSceneFamily(job(kind)), null, kind || "(none)");
  assert.equal(headlessSceneFamily(job("stl")), headlessSceneFamily(job("3mf")), "STL and 3MF are one family: the mesh renderer's");
  assert.equal(headlessSceneFamily(job("urdf")), headlessSceneFamily(job("srdf")), "URDF and SRDF are one family: the robot renderer's");
  // A model's document, held or its file, is the engine document's family.
  assert.equal(headlessSceneFamily(job("xbf")).name, "xbf");

  // What each family's build returns IS its builder's scene: the viewer renderer's own object.
  const document = await buildGlbDocumentFromBuffer(glbBytes());
  const glb = headlessSceneFamily(job("glb")).build(THREE, document, job("glb"));
  assert.deepEqual([glb.object3D.name, glb.document === document, document.scene.parent === glb.object3D], ["glb-document", true, true]);
  const mesh = headlessSceneFamily(job("stl")).build(THREE, await buildMeshDataFromStlBuffer(stlBytes()), job("stl"));
  assert.deepEqual([mesh.object3D.name, mesh.meshCount], ["mesh-document", 1]);
  const robot = headlessSceneFamily(job("urdf")).build(THREE, robotOf(ARM), job("urdf", { resolved: { kind: "urdf", robot: ARM, controls: {} } }));
  assert.deepEqual([robot.object3D.name, typeof robot.setControlValues, robot.linkFrames().has("turret")], ["robot", "function", true]);
  for (const scene of [glb, mesh, robot]) scene.dispose();
});

test("an engine document's family reads what the engine makes of it: its structure and meshes, never its file", async () => {
  const fixture = new URL("../lib/xbf/__fixtures__/bracket/", import.meta.url);
  const structure = JSON.parse(readFileSync(new URL("structure.json", fixture), "utf8"));
  const bytesOf = name => { const file = readFileSync(new URL(name, fixture)); return file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength); };
  const pieces = new Map([[`structure:xbf:${structure.version}:abc123`, new TextEncoder().encode(JSON.stringify(structure)).buffer],
    ...structure.prototypes.map(prototype => [`mesh:${prototype.key}@${structure.tessellation ?? ""}`, bytesOf(`${prototype.key}.xbm`)])]);
  const asked = [];
  const environment = new Uint8Array([...new TextEncoder().encode("#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 1 +X 1\n"), 255, 255, 255, 128]);
  const engine = async (target) => {
    const url = new URL(String(target));
    asked.push(`${url.pathname}${url.searchParams.get("kind") ? ` ${url.searchParams.get("kind")}` : ""}`);
    if (url.pathname === "/api/documents") {
      return Response.json({ id: "abc123", kind: "xbf", name: "abc123.xbf", version: structure.version,
        files: [{ name: "abc123.xbf", size: 1, version: structure.version }] });
    }
    if (url.pathname === "/api/look/environment") return new Response(environment);
    if (url.pathname !== "/api/derived") return new Response("", { status: 404 });
    assert.deepEqual([url.searchParams.get("doc"), url.searchParams.get("version")], ["abc123", structure.version]);
    const found = url.searchParams.getAll("id").map(id => new Uint8Array(pieces.get(`${url.searchParams.get("kind")}:${id}`)));
    const answer = new Uint8Array(found.reduce((sum, piece) => sum + 4 + piece.byteLength, 0));
    let at = 0;
    for (const piece of found) {
      new DataView(answer.buffer).setUint32(at, piece.byteLength, true);
      answer.set(piece, at + 4);
      at += 4 + piece.byteLength;
    }
    return new Response(answer);
  };
  const real = globalThis.fetch;
  globalThis.fetch = engine;
  try {
    const family = headlessSceneFamily(job("xbf"));
    const document = await family.load({ resolved: { kind: "xbf", url: "http://engine.test/x", inputPath: "/models/abc123.xbf" } });
    assert.deepEqual([document.parts.size, document.load.structureFrom], [structure.prototypes.length, "disk"]);
    assert.deepEqual(asked.filter(each => each.startsWith("/api/derived")), ["/api/derived structure", "/api/derived mesh"]);
    assert.equal(asked.some(each => each.includes("/file")), false, "its file is never read");
    family.release(document);
  } finally {
    globalThis.fetch = real;
  }
});

test("a family scene on the headless stage wears exactly the look the viewer's viewport puts on it", async () => {
  const meshData = await buildMeshDataFromStlBuffer(stlBytes());
  const family = headlessSceneFamily(job("stl"));
  for (const [name, display] of Object.entries(DISPLAYS)) {
    const sceneSettings = settingsFor(display);
    const headless = headlessSceneModel(THREE, family.build(THREE, meshData, job("stl")), headlessSceneDress(sceneSettings));
    // The viewport's own dressing (ShellViewport): the look it resolves, then every mesh takes shadows or none.
    const viewer = family.build(THREE, meshData, job("stl"));
    viewer.setSurfaceLook(resolveSceneSurfaceLook({ themeSettings: sceneSettings.theme, displaySettings: sceneSettings.display,
      renderMode: sceneSettings.render.enabled, renderConfiguration: sceneSettings.render.configuration }));
    viewer.object3D.traverse((object) => { if (object.isMesh) object.receiveShadow = sceneSettings.view.lighting.enabled; });
    assert.deepEqual(materialState(headless.root), materialState(viewer.object3D), name);
    headless.dispose();
    viewer.dispose();
  }
});

test("the look is really worn: a GLB keeps its authored finish in Solid and Render, shadows only under the lights", async () => {
  const solid = headlessSceneModel(THREE, headlessSceneFamily(job("glb")).build(THREE, await buildGlbDocumentFromBuffer(glbBytes("pair.slide.glb"))),
    headlessSceneDress(settingsFor(DISPLAYS["solid light"], "glb")));
  const render = headlessSceneModel(THREE, headlessSceneFamily(job("glb")).build(THREE, await buildGlbDocumentFromBuffer(glbBytes("pair.slide.glb"))),
    headlessSceneDress(settingsFor(DISPLAYS.preview, "glb")));
  const base = model => model.displayRecords.find(({ mesh }) => mesh.parent?.name === "base" || mesh.name === "base").mesh;
  assert.deepEqual([base(solid).material.roughness, base(solid).material.metalness], [0.05, 1],
    "Inspect keeps the file's authored PBR finish");
  assert.deepEqual([base(render).material.roughness, base(render).material.metalness], [0.05, 1], "Render keeps the finish the file authored");
  assert.deepEqual([base(solid).receiveShadow, base(render).receiveShadow], [false, true]);
  assert.equal(solid.keepsAuthoredFinish, true, "authored GLB finishes request the same neutral reflection fill as the viewport");
  solid.dispose();
  render.dispose();
});

// A robot job names its file and the control vector it validated.
const robotJob = (kind, robot, controls) => job(kind, { resolved: { kind, url: `/__render_asset/part.${kind}`, inputPath: `/models/part.${kind}`, robot, controls } });

test("a robot opens on the headless stage at the control vector cadgen resolved for the job, through its joint matrices", async () => {
  const family = headlessSceneFamily(job("srdf"));
  const robot = robotOf(ARM_SRDF);
  const home = -0.5 * 180 / Math.PI;
  const opened = family.build(THREE, robot, robotJob("srdf", ARM_SRDF, ARM_SRDF.articulation.opening));
  assert.ok(Math.abs(opened.jointRow("pitch").turn - home) < 1e-9, "the SRDF's home state is where it opens");
  const controls = { ...ARM_SRDF.articulation.opening, yaw: 40, lift: 0.2 };
  const posed = family.build(THREE, robot, robotJob("srdf", ARM_SRDF, controls));
  assert.deepEqual([posed.jointRow("yaw").turn, posed.jointRow("lift").travel, posed.jointRow("pitch").turn], [40, 0.2, home]);
  // Every link is where the player's delta over its rest placement puts it.
  const deltas = jointDeltas(THREE, ARM_SRDF.articulation, controls);
  const carrier = new Map(Object.entries(ARM_SRDF.articulation.carries).flatMap(([joint, links]) => links.map(link => [link, joint])));
  for (const [link, frame] of posed.linkFrames()) {
    const expected = new THREE.Matrix4().set(...ARM_SRDF.links.find(entry => entry.name === link).placement);
    if (carrier.has(link)) expected.premultiply(deltas.get(carrier.get(link)));
    const rowMajor = expected.transpose().toArray();
    frame.forEach((value, index) => assert.ok(Math.abs(value - rowMajor[index]) < 1e-9, `${link}[${index}]`));
  }
  await assert.rejects(family.load({ resolved: { kind: "urdf", url: "http://engine.test/" } }), /resolved\.inputPath/,
    "a job that names no file is refused: the page reads a robot from its files alone");
  opened.dispose();
  posed.dispose();
});

test("a posed robot keeps its REST box for the ground while its live box follows the pose", () => {
  const family = headlessSceneFamily(job("urdf"));
  const robot = robotOf(ARM);
  const rest = headlessSceneModel(THREE, family.build(THREE, robot, robotJob("urdf", ARM, {})), headlessSceneDress(settingsFor(DISPLAYS.preview, "urdf")));
  const posed = headlessSceneModel(THREE, family.build(THREE, robot, robotJob("urdf", ARM, { pitch: -90, lift: 0.5 })),
    headlessSceneDress(settingsFor(DISPLAYS.preview, "urdf")));
  assert.notDeepEqual(posed.bounds, rest.bounds, "the arm stands up");
  assert.deepEqual(posed.restBounds, rest.restBounds, "renderModel sizes the grid, stage and studio floor from this box");
  assert.deepEqual(posed.restBounds, posed.scene.restBounds);
  assert.equal(posed.update({ stepParameters: null }), posed, "an output poses nothing more: the scene was posed as it was built");
  rest.dispose();
  posed.dispose();
});

test("two scenes over one decode share its arrays and release only their own buffers", async () => {
  const meshData = await buildMeshDataFromStlBuffer(stlBytes());
  const family = headlessSceneFamily(job("stl"));
  const dress = headlessSceneDress(settingsFor(DISPLAYS["solid light"]));
  const [one, two] = [0, 1].map(() => headlessSceneModel(THREE, family.build(THREE, meshData, job("stl")), dress));
  const geometry = model => model.displayRecords[0].mesh.geometry;
  assert.equal(geometry(one).getAttribute("position").array.buffer, meshData.vertices.buffer, "a view over the decode, not a copy");
  assert.equal(geometry(two).getAttribute("position").array.buffer, meshData.vertices.buffer);
  let released = 0;
  geometry(two).addEventListener("dispose", () => { released += 1; });
  one.dispose();
  assert.equal(released, 0, "the other scene still owns its buffers");
  assert.equal(geometry(two).getAttribute("position").count, meshData.vertices.length / 3);
  assert.equal(two.listParts()[0].triangleCount, 24, "and still draws the whole file");
  two.dispose();
  assert.equal(released, 1, "its owner frees them, once");

  // A robot's link geometries wrap the loader's arrays the same way.
  const robot = robotOf(ARM);
  const robotFamily = headlessSceneFamily(job("urdf"));
  const [first, second] = [0, 1].map(() => robotFamily.build(THREE, robot, robotJob("urdf", ARM, {})));
  const disposals = [];
  second.object3D.traverse((object) => { if (object.isMesh) object.geometry.addEventListener("dispose", () => disposals.push(object.name)); });
  first.dispose();
  assert.deepEqual(disposals, []);
  second.dispose();
  assert.equal(disposals.length, robot.parts.length, "each part geometry once");
});

test("a document whose scene cannot be built is released, not leaked", async () => {
  const family = headlessSceneFamily(job("glb"));
  const document = await buildGlbDocumentFromBuffer(glbBytes());
  let released = 0;
  document.scene.traverse((object) => { if (object.isMesh) object.geometry.addEventListener("dispose", () => { released += 1; }); });
  family.release(document);
  assert.equal(released, 2);
  await assert.rejects(async () => headlessSceneFamily(job("stl")).build(THREE, { vertices: new Float32Array(0), indices: new Uint32Array(0) }, job("stl")),
    /holds no triangles to draw/, "an empty mesh is the viewer's 'No geometry to display', never a blank picture");
});

test("the still's tight frame fits a skinned and morphed GLB where it is drawn; the flattened copy was a different shape", async () => {
  const bytes = deformedGlb();
  const model = headlessSceneModel(THREE, headlessSceneFamily(job("glb")).build(THREE, await buildGlbDocumentFromBuffer(bytes.slice(0))),
    headlessSceneDress(settingsFor(DISPLAYS["solid light"], "glb")));
  model.root.updateMatrixWorld(true);
  // Looking down CAD +Y: screen x is CAD x, screen y is CAD z.
  const camera = new THREE.OrthographicCamera();
  camera.position.set(0, -5000, 0);
  camera.up.set(0, 0, 1);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld(true);
  const frame = projectedVisibleGeometryFrame(model.displayRecords, camera);
  // The L the GPU draws (`deformedGlb.js`, in CAD mm): x from -1000 to 100, z from -500 to 1100.
  assert.ok(Math.abs(frame.spanX - 1100) < 1e-3 && Math.abs(frame.spanY - 1600) < 1e-3, JSON.stringify(frame));
  assert.deepEqual(model.bounds.min.map(Math.round), [-1000, -100, -500]);
  const flattened = await buildMeshDataFromGlbBuffer(bytes.slice(0));
  assert.deepEqual([flattened.bounds.min[2], flattened.bounds.max[2]].map(Math.round), [0, 2000],
    "the mesh data a GLB used to be flattened into is the straight, unskinned, unmorphed bar");
  model.dispose();
});

test("a family scene has no CAD edges, a one-part GLB no Explode, and --mode list lists what it drew", async () => {
  const context = renderJobContext({ bounds: { min: [0, 0, 0], max: [1, 1, 1] } }, job("glb", {
    display: { mode: "solid", exploded: { enabled: true, amount: 1 }, clip: { enabled: true } }
  }));
  assert.deepEqual([context.sceneSettings.view.edges.enabled,
    context.displaySettings.exploded.enabled, context.displaySettings.clip.enabled], [false, false, true]);
  assert.deepEqual(resolveViewSceneSettings({ display: { mode: "solid" }, features: EDGELESS_VIEW_FEATURES }).view.edges.enabled, false);

  const model = headlessSceneModel(THREE, headlessSceneFamily(job("glb")).build(THREE, await buildGlbDocumentFromBuffer(glbBytes())),
    headlessSceneDress(context.sceneSettings));
  const listed = await captureModel({ model, context: { ...context, mode: "list" } }, { job: job("glb") });
  assert.deepEqual(listed.parts.map(({ ref, name, triangleCount, vertexCount }) => [ref, name, triangleCount, vertexCount]),
    [["#n0", "pair", 12, 24], ["#n1", "pair", 12, 24]], "a GLB's parts by the nodes a reference names (`model.glb#n0`)");
  assert.deepEqual(listed.parts[1].bounds, { min: [0, -20, 0], max: [20, 0, 20] }, "placed in CAD millimetres, as drawn");
  model.dispose();

  const stl = headlessSceneModel(THREE, headlessSceneFamily(job("stl")).build(THREE, await buildMeshDataFromStlBuffer(stlBytes()), job("stl")),
    headlessSceneDress(context.sceneSettings));
  assert.deepEqual(stl.listParts().map(({ id, name, triangleCount }) => [id, name, triangleCount]), [["b1", "", 24]], "an STL not split is one body, b1: the part Annotate hangs its ink on, as the viewer names it");
  stl.dispose();

  // A robot lists down its tree, root first: a link, then the links it carries (as the file has them).
  const robot = headlessSceneModel(THREE, headlessSceneFamily(job("urdf")).build(THREE, robotOf(ARM), job("urdf")),
    headlessSceneDress(context.sceneSettings));
  assert.deepEqual(robot.listParts().map(({ id }) => id),
    ["base:v1", "turret:v1", "arm:v1", "tool:v1", "wheel_link:v1"]);
  robot.dispose();
});
