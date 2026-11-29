// The xbf family's loader and scene builder over a document the engine wrote: `__fixtures__/bracket`
// is a document's structure and its two part buffers, as the view core derives them from its `.xbf`, for a
// tiny model (a filleted plate with a painted top face and a hole, and two instances of one peg). The core
// is a stand-in that answers them (`__fixtures__/served.js`); the browser suite reads a real `.xbf`
// through the real module.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import * as THREE from "three";

import { headlessSceneDress } from "../../common/headlessScene.js";
import { resolveViewSceneSettings } from "../../common/sceneSettings.js";
import { viewFeaturesForKind } from "../../common/viewSettings.js";
import { recordingRenderer } from "../viewer/__tests__/recordingRenderer.js";
import { isKitScene } from "../viewer/sceneContract.js";
import { SCENE_COLORS } from "../viewportTheme.js";
import { applySceneRig, renderWithSceneRig, sceneRigFor } from "../viewer/sceneRig.js";
import { createXbfCache } from "./xbfCache.js";
import { loadXbfDocument, readEngineXbf, placeXbfFacts, waitForXbfVersion, xbfDocumentSource, xbfLiveStructure } from "./xbfDocument.js";
import { ENGINE_ENVIRONMENT, engine as served, fakeCore } from "./__fixtures__/served.js";
import { VIEW_CORE_UNREADABLE } from "./viewCore.js";
import { ENGINE_LOOK } from "./look.generated.js";
import { parseXbfLook, xbfLookRig, xbfLookSurface, xbfLookXrayRig, xbfLookXraySurface } from "./xbfLook.js";
import { XBF_EDGE_CLASS, readXbmPart, xbmTriangleFaceRows, xbmUnmeshedFaces } from "./xbm.js";
import { XBF_PICK_PIXELS, createXbfScene, parseXbfElementId, xbfElementId, xbfFaceEdges, xbfFaceOutline, xbfLookParameters } from "./xbfScene.js";

const FIXTURE = path.join(path.dirname(fileURLToPath(import.meta.url)), "__fixtures__", "bracket");
const STRUCTURE = JSON.parse(fs.readFileSync(path.join(FIXTURE, "structure.json"), "utf8"));
const URL_BASE = "http://127.0.0.1:9/api/v1/documents/xbf/abc123";
const [PLATE, PEG] = STRUCTURE.prototypes;
// What a surface the document gave no finish wears in the regular modes, under the engine's look.
const PLAIN = xbfLookSurface(parseXbfLook(ENGINE_LOOK)).materialSettings;

function partBytes(key) {
  const file = fs.readFileSync(path.join(FIXTURE, `${key}.xbm`));
  return file.buffer.slice(file.byteOffset, file.byteOffset + file.byteLength);
}

/** An engine that serves the fixture (`structure`, its parts, `parts` overriding some), its core the fixture's. */
const engine = ({ structure = STRUCTURE, ...rest } = {}) => served({ structure, partOf: partBytes, ...rest });

const LOOK = Object.freeze({
  materialSettings: { defaultColor: "#b6c4ce", fillColors: ["#b6c4ce", "#f4a7a7"], cycleColors: false, overrideSourceColors: false,
    roughness: 0.58, metalness: 0.02, clearcoat: 0.12, clearcoatRoughness: 0.42, envMapIntensity: 0.42, emissiveIntensity: 0.02 },
  authored: false, surface: { style: "shaded", opacity: 1 }
});

test("a part buffer is read as views over its own bytes: no copy, no parse", () => {
  const buffer = partBytes(PLATE.key);
  const part = readXbmPart(buffer);
  for (const view of [part.positions, part.normals, part.indices, part.faces, part.edges, part.edgePoints, part.vertices]) {
    assert.equal(view.buffer, buffer, "every array is a view over the fetched buffer");
  }
  assert.equal(part.faces.length / 3, Object.keys(PLATE.faceNames).length, "a row per face of the part");
  assert.equal(part.edges.length / 4, Object.keys(PLATE.edgeNames).length, "a row per edge");
  assert.equal(part.positions.length, part.normals.length);
  const classes = new Set(Array.from({ length: part.edges.length / 4 }, (_, row) => part.edges[row * 4 + 3]));
  assert.deepEqual([...classes].sort(), [XBF_EDGE_CLASS.FEATURE, XBF_EDGE_CLASS.TANGENT, XBF_EDGE_CLASS.SEAM],
    "the fillets meet the faces tangentially, the hole's wall closes on a seam");
  // The face table's ranges tile the index buffer: every triangle is one face's.
  const rows = xbmTriangleFaceRows(part);
  assert.equal(rows.length, part.indices.length / 3);
  assert.equal(rows.every(row => row >= 0), true);
  assert.deepEqual(xbmUnmeshedFaces(part), []);
  assert.ok(part.linear > 0 && part.angular > 0, "the deflections it was meshed at");
});

test("a buffer that is not XBM2 is refused, by what is wrong with it", () => {
  assert.throws(() => readXbmPart(new ArrayBuffer(8)), /shorter than its header/);
  assert.throws(() => readXbmPart(new ArrayBuffer(80)), /magic/);
});

test("a document is its .xbf, read once, and one mesh per part key, however many instances share it", async () => {
  const { fetch, asked, core, served: document0 } = engine();
  const document = await loadXbfDocument(document0, { cache: null });
  assert.equal(document.version, STRUCTURE.version, "the version its engine named with the bytes");
  assert.equal(document.parts.size, 2);
  assert.deepEqual(asked.filter(url => !url.includes("/api/v1/look")),
    [`${URL_BASE}/source`, "http://127.0.0.1:9/api/v1/documents/abc123/version?after=&wait=0"],
    "the engine is asked the bytes and, at once, what it knows live of their version: nothing else");
  assert.deepEqual(core.asked.filter(([op]) => op === "mesh").map(([, index]) => index).sort(), [0, 1], "three instances, two parts");
  assert.deepEqual(core.opened.map(({ stem }) => stem), ["abc123"], "opened once, under the name its client gave");
  assert.match(document.digest, /^[0-9a-f]{64}$/);
  assert.deepEqual(document.source, { url: URL_BASE, origin: "http://127.0.0.1:9", base: "http://127.0.0.1:9", doc: "abc123", kind: "xbf" });
  assert.equal(document.fetch, fetch, "it says what its engine is read with");
  document.release();
  assert.equal(core.held, 0, "the core lets the document go with it");
  assert.throws(() => xbfDocumentSource("http://127.0.0.1:9/elsewhere"), /API URL/);
  assert.throws(() => xbfDocumentSource("http://127.0.0.1:9/api/doc/abc123"), /API URL/, "the engine's own vocabulary is no API URL");
  assert.throws(() => xbfDocumentSource("/api/v1/documents/xbf/abc123"), /API URL/, "a page-relative URL needs a page");
});

test("a document read under a page's origin is read under it, every read of it with the fetch it was read with", async () => {
  // A page whose client is on a path of its origin (the renderer harness's panes), every request absolute.
  const url = "http://cad.invalid/pane/api/v1/documents/xbf/abc123";
  const { served: answer, asked } = engine({ base: "http://cad.invalid/pane", version: { version: "9-9" } });
  const document = await loadXbfDocument(answer);
  assert.deepEqual(document.source, { url, origin: "http://cad.invalid", base: "http://cad.invalid/pane", doc: "abc123", kind: "xbf" });
  assert.equal(document.parts.size, 2);
  assert.equal(asked.every(url => url.startsWith("http://cad.invalid/pane/api/v1/")), true, asked.join(" "));
  assert.deepEqual(asked.filter(url => url.includes("/api/v1/look")),
    ["http://cad.invalid/pane/api/v1/look", "http://cad.invalid/pane/api/v1/look/environment"]);
  assert.deepEqual(await document.facts(PLATE.key, "face", 3), { kind: "face", ordinal: 3, area: 12.5 });
  assert.equal((await waitForXbfVersion(document.source.url, document.version, { fetch: document.fetch })).version, "9-9");
  document.release();
  // The viewer's own page: a page-relative URL, read against the page.
  globalThis.location = { href: "http://127.0.0.1:3245/?file=/models/a.step" };
  try {
    assert.deepEqual(xbfDocumentSource("/api/v1/documents/xbf/abc123"), { url: "http://127.0.0.1:3245/api/v1/documents/xbf/abc123",
      origin: "http://127.0.0.1:3245", base: "http://127.0.0.1:3245", doc: "abc123", kind: "xbf" });
  } finally {
    delete globalThis.location;
  }
});

test("a new version meshes the parts it changed and keeps the rest, buffers and geometry alike", async () => {
  const first = engine();
  const v1 = await loadXbfDocument(first.served);
  const scene1 = createXbfScene(THREE, v1);
  // An edit to the plate: its key changes; the pegs' does not.
  const edited = structuredClone(STRUCTURE);
  edited.version = "2-2";
  edited.prototypes[0].key = "edited-plate";
  const second = engine({ structure: edited, parts: { "edited-plate": partBytes(PLATE.key) } });
  const v2 = await loadXbfDocument(second.served, { previous: v1 });
  assert.deepEqual(v2.load.derived, ["edited-plate"]);
  assert.deepEqual(second.core.asked.filter(([op]) => op === "mesh"), [["mesh", 0]], "the core meshes the plate alone");
  assert.deepEqual(v2.load.kept, [PEG.key]);
  assert.equal(v2.parts.get(PEG.key), v1.parts.get(PEG.key), "the same part, its buffer not derived again");
  const scene2 = createXbfScene(THREE, v2);
  const pegGeometry = scene => scene.object3D.children[1].children[0].children.find(child => child.isMesh).geometry;
  assert.equal(pegGeometry(scene2), pegGeometry(scene1), "the unchanged part's geometry is the one already uploaded");
  let disposed = 0;
  pegGeometry(scene1).addEventListener("dispose", () => { disposed += 1; });
  scene1.dispose();
  v1.release();
  assert.equal(disposed, 0, "the new version still holds the peg");
  scene2.dispose();
  v2.release();
  assert.equal(disposed, 1, "the last holder releases it");
});

test("a part is kept and cached by the tessellation it was meshed at: one of another is meshed again", async () => {
  const cache = createXbfCache({ core: "by-tessellation", indexedDB: null });
  const coarse = engine({ structure: { ...STRUCTURE, tessellation: "0.5-28.5" } });
  const v1 = await loadXbfDocument(coarse.served, { cache });
  const fine = engine({ structure: { ...STRUCTURE, tessellation: "0.25-28.5" } });
  const v2 = await loadXbfDocument(fine.served, { previous: v1, cache });
  assert.deepEqual(v2.load.kept, [], "a core of another tessellation: every part meshed again");
  assert.deepEqual(v2.load.cached, [], "and none read from the cache");
  assert.deepEqual(v2.load.derived.sort(), [PLATE.key, PEG.key].sort());
  v1.release();
  v2.release();
});

test("what the core derived is kept in the browser: a document opened again meshes nothing, and still answers picks", async () => {
  const first = engine();
  const cache = createXbfCache({ core: "kept-in-browser", indexedDB: null });
  const v1 = await loadXbfDocument(first.served, { cache });
  v1.release();
  const again = engine({ core: first.core });
  first.core.asked.length = 0;
  const v2 = await loadXbfDocument(again.served, { cache });
  assert.equal(v2.load.structureCached, true, "its structure, by the .xbf's digest");
  assert.deepEqual(v2.load.cached.sort(), [PLATE.key, PEG.key].sort(), "every part, by its geometry key");
  assert.deepEqual(first.core.asked, [], "the core derived nothing");
  assert.deepEqual(await v2.facts(PEG.key, "edge", 2), { kind: "edge", ordinal: 2, area: 12.5 }, "a pick is the core's, as ever");
  assert.equal(first.core.held, 1, "which holds the document for it");
  // The same geometry in another document (an edit of the plate alone): the peg is read from the cache.
  const edited = structuredClone(STRUCTURE);
  edited.version = "2-2";
  edited.prototypes[0].key = "edited-plate";
  const third = engine({ structure: edited, parts: { "edited-plate": partBytes(PLATE.key) } });
  const v3 = await loadXbfDocument(third.served, { cache });
  assert.deepEqual(v3.load.cached, [PEG.key]);
  assert.deepEqual(v3.load.derived, ["edited-plate"]);
  assert.deepEqual(third.core.asked.filter(([op]) => op !== "structure"), [["mesh", 0]]);
  v2.release();
  v3.release();
  assert.equal(first.core.held, 0);
});

/** A fixture core whose open document answers `change(document)`'s methods in place of its own. */
const alteredCore = change => {
  const core = fakeCore({ partOf: partBytes });
  const open = core.open.bind(core);
  return Object.assign(core, { open: async (...args) => ({ ...(await open(...args)), ...change(await open(...args)) }) });
};
const keptStructures = async cache => (await cache.get("structure", `xbf:${(await loadXbfDocument(engine().served, { cache: null })).digest}:abc123`)
  .catch(() => undefined));

test("a structure the core wrote a non-finite number in refuses the document, as the core's refusals are, and is never cached", async () => {
  const cache = createXbfCache({ core: "nan-structure", indexedDB: null });
  // The core's JSON with a number it could not write: as an unchecked writer leaves NaN.
  const core = alteredCore(() => ({ structureBytes: async () => new TextEncoder().encode('{"prototypes":[],"instances":[{"matrix":[NaN]}]}') }));
  const { served: document } = engine({ core });
  await assert.rejects(loadXbfDocument(document, { cache }), error => error.code === VIEW_CORE_UNREADABLE
    && !(error instanceof SyntaxError) && /abc123 cannot be read in this page: .*its structure is not one/.test(error.message));
  assert.equal(await keptStructures(cache), undefined, "nothing written before it was read and checked");
  // One that parses but places an instance at a non-finite point (an overflow written as a huge number) is refused too.
  const huge = alteredCore(() => ({ structureBytes: async () => new TextEncoder().encode(JSON.stringify({ ...STRUCTURE,
    instances: STRUCTURE.instances.map(instance => ({ ...instance, matrix: instance.matrix?.map(() => 0) })) })
    .replace(/"matrix":\[0/, '"matrix":[1e999')) }));
  await assert.rejects(loadXbfDocument(engine({ core: huge }).served, { cache }), error => error.code === VIEW_CORE_UNREADABLE
    && /placement is not finite/.test(error.message));
  assert.equal(await keptStructures(cache), undefined);
});

test("a part whose buffer holds a non-finite number refuses the document and is never cached; a cache's broken structure is read again", async () => {
  const bad = partBytes(PEG.key).slice(0);
  const part = readXbmPart(bad);
  part.positions[4] = Number.NaN;
  assert.throws(() => readXbmPart(bad), /positions hold a number that is not finite/);
  const cache = createXbfCache({ core: "nan-part", indexedDB: null });
  const { served: document } = engine({ parts: { [PEG.key]: bad } });
  await assert.rejects(loadXbfDocument(document, { cache }), error => error.code === VIEW_CORE_UNREADABLE
    && new RegExp(`its part ${PEG.key} is not a mesh`).test(error.message));
  const meshes = await cache.getMany("mesh", [`${PEG.key}@${STRUCTURE.tessellation ?? ""}`]);
  assert.deepEqual(meshes, [undefined], "the bad part never reached the cache");
  // A structure the cache holds that does not read (a store from an older page, a torn write) is the core's to answer.
  const torn = createXbfCache({ core: "torn", indexedDB: null });
  const good = engine();
  const id = `xbf:${(await loadXbfDocument(good.served, { cache: null })).digest}:abc123`;
  await torn.put("structure", id, new TextEncoder().encode('{"prototypes":'));
  good.core.asked.length = 0;
  const read = await loadXbfDocument(good.served, { cache: torn });
  assert.equal(read.load.structureCached, false);
  assert.deepEqual(good.core.asked[0], ["structure"]);
  read.release();
});

test("a file written while it is read is read again: the bytes taken are the ones the engine's version names", async () => {
  const url = "http://127.0.0.1:9/api/v1/documents/xbf/live";
  // The engine's file: version 1 when the first read opens it, rewritten (version 2) while that read streams.
  let reads = 0;
  let version = "1";
  const fetch = async (address) => {
    if (address.endsWith("/source")) {
      reads += 1;
      const opened = version;
      if (reads === 1) version = "2";
      // A read the transport broke off (a tunnel part of another body) the second time.
      if (reads === 2) return { ok: true, headers: new Headers({ "x-cad-version": opened, etag: `"bytes-${opened}"` }), arrayBuffer: async () => { throw new TypeError("cad_http answered a part of another body"); } };
      return new Response(`bytes of ${opened}${reads === 1 ? " (torn)" : ""}`, { headers: { "x-cad-version": opened, etag: `"bytes-${opened}"` } });
    }
    return new Response(JSON.stringify({ version, parameters: [{ name: "w", writable: true }] }));
  };
  const read = await readEngineXbf(url, { fetch });
  assert.equal(new TextDecoder().decode(read.bytes), "bytes of 2");
  assert.equal(read.version, "2");
  assert.deepEqual(read.live, { parameters: [{ name: "w", writable: true }] }, "the facts are the bytes' version's");
  assert.equal(read.reads, 3);
  // One that never settles is taken after three reads, without facts: the next wait reads the version the engine has.
  let n = 0;
  const churning = async (address) => (address.endsWith("/source")
    ? new Response("x", { headers: { "x-cad-version": String((n += 1)), etag: `"1-2-${n}-${n}"` } })
    : new Response(JSON.stringify({ version: String(n + 1) })));
  const taken = await readEngineXbf(url, { fetch: churning });
  assert.deepEqual([taken.reads, taken.version, taken.live], [3, "3", { parameters: null, stale: true }]);
  // An engine's refusal is its answer, never read again.
  let asked = 0;
  await assert.rejects(readEngineXbf(url, { fetch: async () => { asked += 1; return new Response("{}", { status: 404 }); } }), error => error.status === 404);
  assert.equal(asked, 1);
});

test("what only the engine knows of a parameter comes with the version's answer; a document no engine stands behind has none writable", async () => {
  const structure = { ...STRUCTURE, parameters: [{ name: "width", value: 40, kind: "float" }, { name: "holes", value: 2, kind: "int" }] };
  const live = [{ name: "width", writable: true, reason: null, source: "bracket.py" }, { name: "holes", writable: false, reason: "not_writable", source: null }];
  const document = await loadXbfDocument(engine({ structure, live }).served);
  assert.deepEqual(document.structure.parameters.map(({ name, writable, reason, source }) => ({ name, writable, reason, source })), [
    { name: "width", writable: true, reason: null, source: "bracket.py" },
    { name: "holes", writable: false, reason: "not_writable", source: null }]);
  document.release();
  assert.deepEqual(xbfLiveStructure(structure, { parameters: null }, "7").parameters.map(({ writable, reason }) => [writable, reason]),
    [[false, "no_worker"], [false, "no_worker"]], "an engine with no live worker of it");
  assert.deepEqual(xbfLiveStructure(structure, null, "7").parameters.map(({ writable, reason }) => [writable, reason]),
    [[false, "unavailable"], [false, "unavailable"]], "no engine at all: this page cannot save");
  assert.equal(xbfLiveStructure(structure, null, "7").version, "7");
});

test("the scene: a group per instance over one geometry per prototype, colours, paints and edges by class", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  assert.equal(isKitScene(scene), true);
  const groups = scene.object3D.children.map(carrier => carrier.children[0]);
  assert.deepEqual(groups.map(group => group.name), STRUCTURE.instances.map(instance => instance.path));
  const meshOf = group => group.children.find(child => child.isMesh);
  assert.equal(meshOf(groups[1]).geometry, meshOf(groups[2]).geometry, "the two pegs draw one geometry");
  assert.deepEqual(groups[2].matrix.toArray(), STRUCTURE.instances[2].matrix, "placed at the instance's world matrix");
  // The plate's colour, and its painted face as a group of its own in the paint.
  const plate = meshOf(groups[0]);
  assert.equal(Array.isArray(plate.material), true);
  assert.equal(plate.material.length, 2);
  assert.equal(plate.geometry.groups.length, Object.keys(PLATE.faceNames).length);
  const steel = new THREE.Color().setRGB(...PLATE.color.slice(0, 3), THREE.LinearSRGBColorSpace);
  assert.equal(plate.material[0].color.getHex(), steel.getHex());
  assert.equal(meshOf(groups[1]).material.userData.cadSourceColor, false, "an uncoloured part takes the viewer's surface");
  // Edges: feature, tangent and seam lines over the edge polylines.
  assert.deepEqual(groups[0].children.filter(child => child.isLineSegments).map(child => child.name),
    ["feature edges", "tangent edges", "seam edges"]);
  assert.deepEqual(groups[1].children.filter(child => child.isLineSegments).map(child => child.name), ["feature edges", "seam edges"]);
  assert.equal(scene.partCount, 3);
  assert.deepEqual(scene.unmeshed, []);
  assert.deepEqual(scene.bounds.min.map(Math.round), [-20, -10, -2]);
  assert.deepEqual(scene.bounds.max.map(Math.round), [20, 10, 14]);
  scene.dispose();
  document.release();
});

// Materials as the structure serves them (`cad.engine.document.material_json`).
const BRUSHED = { type: "MetalMaterial", material: { name: "Aluminum 6061-T6", density: 2700 },
  pbr: { values: { metalness: 1, roughness: 0.35, anisotropy: 0.3, anisotropyRotation: 0.5 } } };
const LACQUER = { type: "RangeMaterial", material: { name: "Red lacquer", density: null },
  pbr: { values: { roughness: 0.4, clearcoat: 1, clearcoatRoughness: 0.05, emissive: [0.2, 0, 0], emissiveIntensity: 2 } } };
const LACQUER_COLOR = [0.6, 0.02, 0.02, 1];
const GLASS = { type: "GlassMaterial", material: { name: "Glass, soda-lime", density: 2520 },
  pbr: { values: { roughness: 0.02, ior: 1.52, transmission: 1, attenuationColor: [0.82, 0.93, 0.87], attenuationDistance: 0.05 } } };
const GLASS_COLOR = [1, 1, 1, 1];

test("a look's parameters: a colour alone without a material, the material's whole look with one", () => {
  assert.deepEqual(Object.keys(xbfLookParameters(THREE, [1, 0, 0, 0.5])).sort(), ["color", "depthWrite", "opacity", "transparent"],
    "a part with no material is drawn as every part was before materials");
  const glass = xbfLookParameters(THREE, GLASS_COLOR, GLASS, 3);
  assert.deepEqual([glass.transmission, glass.thickness, glass.ior, glass.attenuationDistance], [1, 3, 1.52, 50],
    "transmission through the part's thickness; the depth's metres as millimetres");
  assert.equal(glass.attenuationColor.getHex(), new THREE.Color().setRGB(0.82, 0.93, 0.87, THREE.LinearSRGBColorSpace).getHex());
  const lacquer = xbfLookParameters(THREE, LACQUER_COLOR, LACQUER);
  assert.deepEqual([lacquer.clearcoat, lacquer.clearcoatRoughness, lacquer.emissiveIntensity, lacquer.metalness], [1, 0.05, 2, 0]);
  assert.equal("transmission" in lacquer, false);
  assert.deepEqual([lacquer.diffuseRoughness, "diffuseRoughness" in xbfLookParameters(THREE, null, BRUSHED)], [0.4, false],
    "a dielectric's diffuse as rough as its surface; a metal has none");
});

test("a document's materials: a physical material per look, kept in the shaded looks, the engine's plain one in X-ray and Parts", async () => {
  const structure = structuredClone(STRUCTURE);
  structure.prototypes[0].material = BRUSHED;
  structure.prototypes[0].faceMaterials = { 2: LACQUER };
  structure.prototypes[0].faceColors = { 2: LACQUER_COLOR };
  structure.prototypes[1].material = GLASS;
  const document = await loadXbfDocument(engine({ structure }).served);
  const scene = createXbfScene(THREE, document);
  const [plate, pegOne, pegTwo] = scene.object3D.children.map(carrier => carrier.children[0].children.find(child => child.isMesh));
  const [own, paint] = plate.material;
  assert.deepEqual([own.metalness, own.roughness, own.anisotropy, own.anisotropyRotation, own.userData.cadAuthoredFinish],
    [1, 0.35, 0.3, 0.5, true]);
  assert.deepEqual([paint.clearcoat, paint.clearcoatRoughness, paint.emissiveIntensity], [1, 0.05, 2], "the painted face's own look");
  assert.deepEqual([pegTwo.material.transmission, pegTwo.material.ior], [1, 1.52], "each placement in the look");
  const pegBox = new THREE.Box3().setFromBufferAttribute(pegOne.geometry.getAttribute("position")).getSize(new THREE.Vector3());
  assert.deepEqual([pegOne.material.transmission, pegOne.material.ior], [1, 1.52]);
  assert.ok(Math.abs(pegOne.material.thickness - Math.min(pegBox.x, pegBox.y, pegBox.z)) < 1e-6, "as thick as the part");
  assert.equal(plate.geometry.getAttribute("tangent")?.itemSize, 4, "an anisotropic look brushes along tangents");
  assert.equal(pegOne.geometry.getAttribute("tangent"), undefined);
  // Solid: the finish kept, its colour as authored, reflecting the scene's environment (the rig's).
  scene.setSurfaceLook(LOOK);
  let [worn] = plate.material;
  assert.deepEqual([worn.metalness, worn.roughness, worn.anisotropy, worn.envMap, worn.envMapIntensity], [1, 0.35, 0.3, null, 1]);
  assert.equal(worn.color.getHex(), new THREE.Color().setRGB(...PLATE.color.slice(0, 3), THREE.LinearSRGBColorSpace).getHex(),
    "a part with a material keeps its colour as authored, not raised to the look's power");
  assert.deepEqual([pegOne.material.transmission, pegOne.material.envMap], [1, null]);
  // Parts: the engine's look's finish, as any other surface's.
  scene.setSurfaceLook({ ...LOOK, materialSettings: { ...LOOK.materialSettings, overrideSourceColors: true } });
  [worn] = plate.material;
  assert.deepEqual([worn.metalness, worn.roughness, worn.anisotropy, worn.envMap], [0, PLAIN.roughness, 0, null]);
  assert.deepEqual([pegOne.material.transmission, pegOne.material.envMap], [0, null]);
  // X-ray: the look's colour-only model, under its own rig: every colour squared, no finish or glow,
  // three's own surface model, the Phong highlight's lobe, no environment.
  const xray = { ...LOOK, surface: { style: "shaded", opacity: 0.22 } };
  scene.setSurfaceLook(xray);
  assert.equal(scene.rigFor(xray), scene.rigFor(xray), "one rig, by identity");
  assert.deepEqual(scene.rigFor(xray), xbfLookXrayRig(document.look));
  assert.equal(scene.rigFor(LOOK), scene.rig, "every other look: the look's own rig");
  const highlight = xbfLookXraySurface(document.look).materialSettings;
  const [body, painted] = plate.material;
  for (const [surface, colour, name] of [[body, PLATE.color, "the part's"], [painted, LACQUER_COLOR, "the paint's"]]) {
    assert.deepEqual([surface.metalness, surface.roughness, surface.specularIntensity, surface.clearcoat, surface.anisotropy,
      surface.envMapIntensity, surface.emissiveIntensity, surface.opacity],
    [0, highlight.roughness, highlight.specularIntensity, 0, 0, 0, 0, 0.22], name);
    surface.color.toArray().forEach((value, at) => assert.ok(Math.abs(value - colour[at] ** 2) < 1e-6, `${name} colour, squared`));
    assert.equal(surface.onBeforeCompile, THREE.Material.prototype.onBeforeCompile, "three's own surface model");
  }
  assert.deepEqual([pegOne.material.transmission, pegOne.material.envMapIntensity], [0, 0]);
  scene.setSurfaceLook(LOOK);
  assert.deepEqual([plate.material[0].metalness, plate.material[0].specularIntensity], [1, 1], "and Solid again");
  assert.notEqual(plate.material[0].onBeforeCompile, THREE.Material.prototype.onBeforeCompile, "drawn by the look's model");
  // Its mass: the mesh volume by the density, the peg's glass too; a part with none says so.
  const one = scene.measureParts(["i0"]);
  assert.ok(Math.abs(one.mass - one.volume * 1e-9 * 2700) < 1e-12);
  assert.equal(one.unweighed, 0);
  scene.dispose();
  document.release();
  const plain = await loadXbfDocument(engine().served);
  const unmade = createXbfScene(THREE, plain);
  assert.deepEqual([unmade.measureParts(["i0", "i1"]).mass, unmade.measureParts(["i0", "i1"]).unweighed], [null, 2]);
  unmade.setSurfaceLook(LOOK);
  const surface = unmade.object3D.children[0].children[0].children.find(child => child.isMesh).material[0];
  assert.deepEqual([surface.envMap, surface.metalness, surface.roughness], [null, 0, PLAIN.roughness],
    "no material: the engine's look's plain surface");
  unmade.dispose();
  plain.release();
});

test("a transmissive part is one fade in every look: its GLB's opacity with transmission, its preview without", async () => {
  // As build123d's setter writes it: the colour's alpha its preview (0.3 for transmission 1).
  const structure = structuredClone(STRUCTURE);
  structure.prototypes[1].material = GLASS;
  structure.prototypes[1].color = [1, 1, 1, 0.3];
  const document = await loadXbfDocument(engine({ structure }).served);
  const scene = createXbfScene(THREE, document);
  const peg = scene.object3D.children[1].children[0].children.find(child => child.isMesh);
  const worn = () => [peg.material].flat()[0];
  for (const [name, look, opacity, transmission] of [
    ["Render", { ...LOOK, authored: true }, 1, 1],
    ["Solid", LOOK, 1, 1],
    ["Flat", { ...LOOK, surface: { style: "flat", opacity: 1 } }, 0.3, undefined],
    ["Parts", { ...LOOK, materialSettings: { ...LOOK.materialSettings, overrideSourceColors: true } }, 0.3, 0],
    ["X-ray", { ...LOOK, surface: { style: "shaded", opacity: 0.22 } }, 0.3 * 0.22, 0]]) {
    scene.setSurfaceLook(look);
    const material = worn();
    assert.ok(Math.abs(material.opacity - opacity) < 1e-9, `${name}: opacity ${material.opacity}, not ${opacity}`);
    assert.deepEqual([material.transmission, material.transparent], [transmission, opacity < 1], name);
  }
  scene.dispose();
  document.release();
});

test("a translucent part on an opaque one is drawn whole: back faces then front, writing no depth, a hair in front of what it lies on", async () => {
  // The pegs stand on the plate's top face: made translucent, as the orbit clock's diffuser is on its baffle,
  // their faces there lie at the plate's depth. Stepped back as the plate is, the two were decided pixel by
  // pixel, in shards along each one's triangles; a see-through surface steps a hair forward instead.
  // Faded by its material's own opacity: a transmissive look's colour alpha is its preview, not a second fade.
  const structure = structuredClone(STRUCTURE);
  structure.prototypes[1].color = [0.96, 0.95, 0.93, 0.8];
  structure.prototypes[1].material = { pbr: { values: { transmission: 0.6, roughness: 0.55, ior: 1.5, opacity: 0.8 }, textures: {} } };
  const document = await loadXbfDocument(engine({ structure }).served);
  const scene = createXbfScene(THREE, document);
  const [plate, peg] = scene.object3D.children.map(carrier => carrier.children[0].children.find(child => child.isMesh));
  // A part's own material: the plate's first, before its painted face's.
  const drawn = (mesh) => {
    const { transparent, depthWrite, side, forceSinglePass, polygonOffset, polygonOffsetFactor, polygonOffsetUnits } = [mesh.material].flat()[0];
    return { transparent, depthWrite, side, forceSinglePass, step: [polygonOffset, polygonOffsetFactor, polygonOffsetUnits] };
  };
  const opaque = { transparent: false, depthWrite: true, side: THREE.DoubleSide, forceSinglePass: false, step: [true, 1, 1] };
  // Two-sided and blended, so three draws its back faces, then its front faces (`forceSinglePass` false).
  const seeThrough = { transparent: true, depthWrite: false, side: THREE.DoubleSide, forceSinglePass: false, step: [true, 0, -4] };
  assert.deepEqual([drawn(plate), drawn(peg)], [opaque, seeThrough], "as made");
  assert.equal(peg.material.transmission, 0.6, "the material's look is kept");
  scene.setSurfaceLook(LOOK);
  assert.deepEqual([drawn(plate), drawn(peg)], [opaque, seeThrough], "in Solid");
  // Its surfaces draw before its edges, which are drawn over them.
  assert.deepEqual([peg.renderOrder, peg.parent.children.find(child => child.isLineSegments).renderOrder], [0, 1]);
  // An isolation's dimmed neighbours are see-through too, and step forward while they are.
  scene.setFocusedParts(["i1"]);
  assert.deepEqual([drawn(plate).depthWrite, drawn(plate).step], [false, [true, 0, -4]]);
  scene.setFocusedParts([]);
  assert.deepEqual([drawn(plate), drawn(peg)], [opaque, seeThrough], "and back");
  scene.dispose();
  document.release();
});

test("material-only faces keep distinct finishes and inherit each instance's colour", async () => {
  const structure = structuredClone(STRUCTURE);
  const faces = readXbmPart(partBytes(PEG.key)).faces;
  const rough = { pbr: { values: { metalness: 0, roughness: 0.8 } } };
  structure.prototypes[1].faceColors = {};
  structure.prototypes[1].faceMaterials = { [faces[0]]: BRUSHED, [faces[3]]: rough };
  structure.instances[1].color = [0.2, 0.3, 0.4, 0.6];
  structure.instances[2].color = [0.8, 0.1, 0.2, 1];
  const document = await loadXbfDocument(engine({ structure }).served);
  const scene = createXbfScene(THREE, document);
  scene.setSurfaceLook(LOOK);
  const meshes = scene.object3D.children.slice(1).map(carrier => carrier.children[0].children.find(child => child.isMesh));
  for (const [index, mesh] of meshes.entries()) {
    const colour = structure.instances[index + 1].color;
    assert.equal(mesh.material.length, 3, 'both material-only faces have their own surface');
    for (const [ordinal, metalness, roughness] of [[faces[0], 1, 0.35], [faces[3], 0, 0.8]]) {
      const row = Array.from(faces).findIndex((value, at) => at % 3 === 0 && value === ordinal);
      const group = mesh.geometry.groups.find(group => group.start === faces[row + 1]);
      const worn = mesh.material[group.materialIndex];
      assert.deepEqual([worn.metalness, worn.roughness, worn.opacity], [metalness, roughness, colour[3]]);
      worn.color.toArray().forEach((value, axis) => assert.ok(Math.abs(value - colour[axis]) < 1e-12,
        'a finish without paint keeps its instance colour'));
    }
  }
  const sibling = scene.createSibling();
  sibling.setSurfaceLook({ ...LOOK, authored: true });
  const paint = sibling.object3D.children[1].children[0].children.find(child => child.isMesh).material[1];
  assert.deepEqual([paint.metalness, paint.roughness, paint.opacity], [1, 0.35, 0.6]);
  sibling.dispose();
  scene.dispose();
  document.release();
});

test("a face the mesher left without triangles is reported, not drawn", async () => {
  const bytes = partBytes(PEG.key).slice(0);
  const part = readXbmPart(bytes);
  part.faces[2] = 0; // its first face: no triangles
  const document = await loadXbfDocument(engine({ parts: { [PEG.key]: bytes } }).served);
  const scene = createXbfScene(THREE, document);
  assert.deepEqual(scene.unmeshed, [{ prototype: 1, key: PEG.key, name: PEG.name, faces: [part.faces[0]] }]);
  scene.dispose();
  document.release();
});

test("a textured material is drawn in its scalar look and the parts the structure names as untextured are reported", async () => {
  const structure = structuredClone(STRUCTURE);
  const ash = { type: "WoodMaterial", material: { name: "Hardwood_ASH", density: 670 },
    pbr: { values: { metalness: 0, roughness: 0.9 }, textures: { color: "data:image/png;base64,AA==", normal: "data:image/png;base64,AA==" },
      textureRepeat: [2, 2] } };
  structure.prototypes[1].material = ash;
  structure.prototypes[1].untextured = { Hardwood_ASH: ["color", "normal"] };
  const document = await loadXbfDocument(engine({ structure }).served);
  const scene = createXbfScene(THREE, document);
  scene.setSurfaceLook({ ...LOOK, authored: true });
  const peg = scene.object3D.children[1].children[0].children.find(child => child.isMesh);
  const worn = [peg.material].flat()[0];
  assert.deepEqual([worn.roughness, worn.metalness, worn.map, worn.normalMap], [0.9, 0, null, null], "no map: the scalar look");
  assert.deepEqual(scene.untextured, [{ prototype: 1, key: PEG.key, name: PEG.name, materials: { Hardwood_ASH: ["color", "normal"] } }]);
  scene.dispose();
  document.release();
});

test("display modes: the edges a mode draws, Hidden line's depth-only surfaces and Wireframe's none", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const plate = scene.object3D.children[0].children[0];
  const mesh = plate.children.find(child => child.isMesh);
  const feature = plate.children.find(child => child.name === "feature edges");
  scene.setSurfaceLook(LOOK);
  scene.setEdgeLook({ enabled: false, visibility: "visible", color: "#253443" });
  assert.equal(feature.visible, false, "Shaded: no edges");
  scene.setEdgeLook({ enabled: true, visibility: "all", color: "#253443" });
  assert.deepEqual([feature.visible, feature.material.depthTest], [true, false], "X-ray: every edge, through the surfaces");
  scene.setSurfaceLook({ ...LOOK, surface: { style: "hidden", opacity: 1 } });
  assert.equal(mesh.material[0].colorWrite, false, "Hidden line: surfaces hide, in no colour");
  scene.setSurfaceLook({ ...LOOK, surface: { style: "off", opacity: 1 } });
  assert.equal(mesh.visible, false, "Wireframe: no surfaces");
  scene.setSurfaceLook(LOOK);
  assert.deepEqual([mesh.visible, mesh.material[0].colorWrite], [true, true], "and back to Solid");
  scene.setEdgeLook({ enabled: true, visibility: "visible", color: "#c9d3de" });
  assert.equal(feature.material.color.getHexString(), "c9d3de", "a line drawing's light ink");
  scene.dispose();
  document.release();
});

test("X-ray draws an engine document in linear light, through its rig's half-float frame; every other mode as three draws it", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const camera = new THREE.OrthographicCamera();
  // The regular modes' rig lights with the look's image: a PMREM generator that needs no WebGL.
  class PMREMGenerator {
    fromEquirectangular() { return { texture: new THREE.Texture(), dispose() {} }; }
    dispose() {}
  }
  const three = { ...THREE, PMREMGenerator };
  for (const mode of ["solid", "shaded", "parts", "xray", "hidden-line", "wireframe"]) {
    // Each mode's look as a stage resolves it (`headlessSceneDress`, the viewport's resolver's twin),
    // the rig the scene asks for in it put up and the scene drawn by it.
    const { look } = headlessSceneDress(resolveViewSceneSettings({ display: { mode }, features: viewFeaturesForKind("xbf", { parts: 3 }) }));
    scene.setSurfaceLook(look);
    const { renderer, draws } = recordingRenderer();
    const stage = { scene: new THREE.Scene(), renderer };
    stage.scene.add(scene.object3D);
    const up = applySceneRig(three, stage, sceneRigFor(scene, look));
    renderWithSceneRig(stage.sceneRig, renderer, stage.scene, camera);
    if (mode === "xray") {
      assert.equal(up.frame.target.texture.type, THREE.HalfFloatType);
      const [surfaces, encode, over] = draws;
      assert.deepEqual([surfaces.target, encode.target, over.target, draws.length], [up.frame.target, null, null, 3],
        "X-ray: the surfaces into the linear target, encoded once, the edges over them");
      assert.ok(surfaces.drawn.length > 0 && surfaces.drawn.every(object => object.isMesh), "every surface in linear light");
      assert.ok(over.drawn.length > 0 && over.drawn.every(object => object.isLine), "every edge over the encoded surfaces");
    } else {
      assert.equal(up.frame, null, mode);
      assert.deepEqual(draws.map(draw => [draw.scene, draw.target]), [[stage.scene, null]], `${mode}: as three draws it`);
    }
    up.dispose();
    scene.object3D.removeFromParent();
  }
  scene.dispose();
  document.release();
});

test("picking: a STEP's Select: an edge near the pointer, else the face under it, else the part, as the filter says", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const camera = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  camera.position.set(0, 0, 100);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const view = { camera, width: 600, height: 600 };
  const rayAt = (x, y) => new THREE.Ray(new THREE.Vector3(x, y, 100), new THREE.Vector3(0, 0, -1));
  // On the plate's top, away from every edge: its painted top face.
  const face = scene.pickElement(rayAt(-7, 5), view);
  assert.equal(face.kind, "face");
  assert.equal(face.instance, 0);
  assert.equal(face.name, PLATE.faceNames[String(face.ordinal)]);
  assert.ok(String(face.ordinal) in PLATE.faceColors, "the top face is the painted one");
  // A peg's top circle, seen from above: on its top face within a few pixels of its rim, the rim
  // (one of that face's own edges) wins over the face.
  const edge = scene.pickElement(rayAt(12, 2.95), view);
  assert.deepEqual([edge.kind, edge.instance], ["edge", 1]);
  assert.equal(edge.name, PEG.edgeNames[String(edge.ordinal)]);
  // An element's id round-trips, and its description names its class.
  assert.deepEqual(parseXbfElementId(edge.id), { instance: 1, kind: "edge", ordinal: edge.ordinal });
  assert.equal(scene.describeElement(edge.id).edgeClass, "feature");
  assert.equal(xbfElementId(2), "i2");
  // A hidden instance is not picked; the scene's contract pick names the instance.
  scene.setHiddenParts(["i1"]);
  assert.notEqual(scene.pickElement(rayAt(12, 2.95), view)?.instance, 1);
  scene.setHiddenParts([]);
  // The filter: Faces alone takes the face under a rim, Edges alone nothing off an edge, and an
  // instance whose elements cannot be picked yet (a STEP part not open) is the part, where Parts is ticked.
  assert.equal(scene.pickElement(rayAt(12, 3.05), view, { edges: false }).kind, "face");
  assert.equal(scene.pickElement(rayAt(-7, 5), view, { faces: false }), null);
  assert.deepEqual(scene.pickElement(rayAt(-7, 5), view, { parts: true, elements: new Set() }), {
    ...scene.pickElement(rayAt(-7, 5), view, { parts: true, elements: new Set() }), id: "i0", kind: null, instance: 0 });
  // An isolation dims every other instance and puts it out of reach.
  scene.setFocusedParts(["i1"]);
  assert.equal(scene.pickElement(rayAt(-7, 5), view, { parts: true }), null);
  scene.setFocusedParts([]);
  assert.equal(scene.pick(rayAt(-7, 5)).id, "i0");
  // A face's outline is the sides its triangles do not share.
  assert.ok(xbfFaceOutline(document.parts.get(PLATE.key).mesh, face.ordinal).length >= 24);
  // What a chip measures of parts, and what Zoom to selection frames.
  const measured = scene.measureParts(["i0"]);
  assert.equal(measured.size.length, 3);
  assert.ok(measured.volume > 0);
  assert.ok(scene.selectionBounds([face.id, "i1"]).max.every(Number.isFinite));
  // Highlights: an element's overlay hangs under its instance, and is gone with the hover.
  scene.setElementHighlight({ hovered: face.id, selected: [] });
  assert.equal(scene.object3D.children[0].children[0].children.some(child => child.name === "hovered face"), true);
  scene.setElementHighlight({ hovered: null, selected: [] });
  assert.equal(scene.object3D.children[0].children[0].children.some(child => child.name === "hovered face"), false);
  scene.dispose();
  document.release();
});

test("a box takes what is visible in it by a click's rules: what it touches, even in part", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const camera = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  camera.position.set(0, 0, 100);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const view = { camera, width: 600, height: 600 };
  // The view's pixels: ten to the scene's unit, (0, 0) at the top-left.
  const box = (x0, y0, x1, y1) => ({ left: (x0 + 30) * 10, right: (x1 + 30) * 10, top: (30 - y1) * 10, bottom: (30 - y0) * 10 });
  const ids = (found, kind) => found.filter(hit => hit.kind === kind).map(hit => hit.id).sort();
  const ray = (x, y) => new THREE.Ray(new THREE.Vector3(x, y, 100), new THREE.Vector3(0, 0, -1));
  // A small box on the plate's top, away from every edge: its top face, never the faces behind it.
  const top = scene.pickElement(ray(-7, 5), view);
  assert.deepEqual(scene.pickBox(box(-7.5, 4.5, -6.5, 5.5), view), [{ id: top.id, kind: "face", instance: 0, key: top.key, ordinal: top.ordinal }]);
  // A box over a peg, partly over the plate too: the peg's top and its rim, and the plate's top it touches.
  const pegTop = scene.pickElement(ray(12, 0), view);
  const rim = scene.pickElement(ray(12, 2.95), view);
  const over = scene.pickBox(box(8, -4, 16, 4), view);
  assert.ok(ids(over, "face").includes(pegTop.id) && ids(over, "edge").includes(rim.id));
  assert.ok(over.some(hit => hit.kind === "face" && hit.instance === 0), "the plate's top, touched");
  // Faces alone, edges alone.
  assert.deepEqual(ids(scene.pickBox(box(8, -4, 16, 4), view, { edges: false }), "edge"), []);
  assert.deepEqual(ids(scene.pickBox(box(8, -4, 16, 4), view, { faces: false }), "face"), []);
  // Where an instance's elements cannot be picked, the instance is taken whole where Parts is ticked,
  // even though only a corner of it lies in the box.
  const parts = scene.pickBox(box(8, -4, 16, 4), view, { parts: true, elements: new Set() });
  assert.ok(parts.every(hit => hit.kind === null) && parts.some(hit => hit.id === "i0") && parts.some(hit => hit.id === "i1"));
  assert.deepEqual(scene.pickBox(box(8, -4, 16, 4), view, { parts: true, elements: new Set([1]) }).filter(hit => hit.kind === null).map(hit => hit.id), ["i0"]);
  // A hidden instance, or one an isolation dims, is not taken.
  scene.setHiddenParts(["i1"]);
  assert.ok(scene.pickBox(box(8, -4, 16, 4), view, { parts: true }).every(hit => hit.instance !== 1));
  scene.setHiddenParts([]);
  scene.setFocusedParts(["i1"]);
  assert.ok(scene.pickBox(box(8, -4, 16, 4), view).every(hit => hit.instance === 1));
  scene.setFocusedParts([]);
  // A box over nothing takes nothing.
  assert.deepEqual(scene.pickBox(box(-29, -29, -28, -28), view, { parts: true }), []);
  scene.dispose();
  document.release();
});

test("a box over a grid of plates seen from the viewer's iso view takes every plate visible in it, a sliver along its side too", async () => {
  // Thirty-two plates in a grid, as an assembly's are laid out, seen as the viewer frames them: its
  // isometric direction, orthographic, in a viewport of 1400 x 864 CSS pixels.
  const [width, height] = [1400, 864], pitch = [54, 27];
  const instances = [];
  for (let row = 0; row < 4; row += 1) for (let column = 0; column < 8; column += 1) {
    instances.push({ prototype: 0, path: `grid/plate_${row}_${column}`, color: null,
      matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, column * pitch[0], row * pitch[1], 0, 1] });
  }
  const structure = { ...STRUCTURE, prototypes: [PLATE], instances,
    tree: { name: "grid", children: instances.map((instance, index) => ({ name: instance.path, prototype: 0, instance: index })) } };
  const document = await loadXbfDocument(engine({ structure }).served);
  const scene = createXbfScene(THREE, document);
  const middle = new THREE.Vector3(189, 40.5, 0);
  const camera = new THREE.OrthographicCamera(-181.44 * (width / height), 181.44 * (width / height), 181.44, -181.44, 0.1, 10000);
  camera.up.set(0, 0, 1);
  camera.position.copy(middle).add(new THREE.Vector3(1, -0.78, 0.52).normalize().multiplyScalar(500));
  camera.lookAt(middle);
  camera.updateMatrixWorld();
  const view = { camera, width, height };
  const ray = new THREE.Raycaster();
  // What shows in the box, ray by ray, a pixel apart: what a box takes.
  const shown = (box) => {
    const ids = new Set();
    for (let y = box.top; y <= box.bottom; y += 1) {
      for (let x = box.left; x <= box.right; x += 1) {
        ray.setFromCamera(new THREE.Vector2((x / width) * 2 - 1, 1 - (y / height) * 2), camera);
        const id = scene.pick(ray.ray)?.id;
        if (id) ids.add(id);
      }
    }
    return [...ids].sort();
  };
  const taken = box => [...new Set(scene.pickBox(box, view, { parts: true, elements: new Set() }).map(hit => hit.id))].sort();
  // Boxes whose grid of rays passes over a plate showing only along the box's side, a pixel or two
  // of its corner, with the plate in front hiding the vertex that pokes in (the one look it once had).
  for (const [box, sliver] of [[{ left: 281.5, top: 369.6, right: 709.8, bottom: 412.7 }, "i3"],
    [{ left: 708, top: 587.1, right: 941.9, bottom: 610.4 }, "i15"]]) {
    const expected = shown(box);
    assert.ok(expected.includes(sliver), `${sliver} shows in ${JSON.stringify(box)}`);
    assert.deepEqual(taken(box), expected, JSON.stringify(box));
  }
  scene.dispose();
  document.release();
});

test("a box's rays meet what three's own raycast meets, to the last tie, through BVHs it builds over the index as it was", async () => {
  // Ties: the plate twice in one place (two instances met at one distance: three's sort keeps the first), and
  // two of the plate's triangles laid over two of its top face's (one part's triangles met at one distance:
  // the first its raycast meets), one before that triangle in the index, one after it.
  const plate = partBytes(PLATE.key);
  const mesh = readXbmPart(plate), rows = xbmTriangleFaceRows(mesh);
  const top = Number(Object.keys(PLATE.faceColors)[0]);
  const faceOf = triangle => mesh.faces[rows[triangle] * 3];
  const tops = [...rows.keys()].filter(triangle => faceOf(triangle) === top);
  const below = [...rows.keys()].findLast(triangle => triangle < tops[0] && faceOf(triangle) !== top);
  const above = [...rows.keys()].find(triangle => triangle > tops.at(-1) && faceOf(triangle) !== top);
  for (const [copy, of] of [[below, tops[0]], [above, tops.at(-1)]]) mesh.indices.set(mesh.indices.slice(of * 3, of * 3 + 3), copy * 3);
  const structure = { ...STRUCTURE, instances: [...STRUCTURE.instances, { ...STRUCTURE.instances[0], path: "bracket/plate again" }] };
  const scenes = await Promise.all([0, 1].map(async () =>
    createXbfScene(THREE, await loadXbfDocument(engine({ structure, parts: { [PLATE.key]: plate } }).served))));
  const [fast, stock] = scenes;
  const geometries = scene => [...new Set(scene.object3D.children.flatMap(carrier => carrier.children[0].children).filter(object => object.isMesh).map(found => found.geometry))];
  // The reference: no BVH, ever (three's raycast, every triangle of every mesh).
  for (const geometry of geometries(stock)) geometry.userData.__bvhSkipped = true;
  const indices = geometries(fast).map(geometry => geometry.index.array.slice());
  const above45 = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  above45.position.set(20, -35, 60);
  above45.lookAt(0, 0, 0);
  above45.updateMatrixWorld();
  const overhead = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  overhead.position.set(0, 0, 100);
  overhead.lookAt(0, 0, 0);
  overhead.updateMatrixWorld();
  // A camera among the parts: some of their boxes lie partly behind the eye.
  const inside = new THREE.PerspectiveCamera(80, 1, 0.01, 1000);
  inside.position.set(0, -2, 9);
  inside.lookAt(12, 6, 8);
  inside.updateMatrixWorld();
  const boxes = [{ left: 240, top: 250, right: 370, bottom: 350 }, { left: 520, top: 180, right: 640, bottom: 260 }];
  const cut = [new THREE.Plane(new THREE.Vector3(0.2, 0, -1).normalize(), 9)];
  const kinds = new Set();
  const ray = new THREE.Raycaster();
  let met = 0;
  for (const planes of [[], cut]) {
    for (const scene of scenes) scene.setClipPlanes(planes);
    for (const camera of [overhead, above45, inside]) {
      const view = { camera, width: 600, height: 600 };
      // Whole boxes, by every filter, with BVHs and without.
      for (const box of boxes) {
        for (const options of [{}, { parts: true, elements: new Set([1, 3]) }]) {
          const found = fast.pickBox(box, view, options);
          assert.deepEqual(found, stock.pickBox(box, view, options), JSON.stringify({ box, options, cut: planes.length }));
          for (const hit of found) kinds.add(hit.kind ?? "part");
          // Its faces, and it as a part, are behind the first plate's (its edges show with the first's).
          assert.ok(found.every(hit => hit.instance !== 3 || hit.kind === "edge"), "the plate in the same place is behind the first");
        }
      }
      // A box too small for more than its one ray, all over the view: what it takes is what a click's ray meets
      // first with three's own raycast -- by part silhouettes, behind the eye, where the cut is, and at the ties
      // -- and besides it only what such a ray meets at a corner of the box (a silhouette through the box).
      const metAt = (x, y, meet) => {
        const found = new Set();
        for (const [dx, dy] of [[0.01, 0.01], [0.01, -0.01], [-0.01, 0.01], [-0.01, -0.01], [0, 0]]) {
          ray.setFromCamera(new THREE.Vector2(((x + dx) / 600) * 2 - 1, 1 - ((y + dy) / 600) * 2), camera);
          const id = meet(ray.ray);
          if (id) found.add(id);
        }
        return found;
      };
      const takes = (found, centre, corners, at) => {
        if (centre) assert.ok(found.includes(centre), at);
        assert.ok(found.every(id => corners.has(id)), at);
      };
      for (let y = 3; y < 600; y += 10) {
        for (let x = 3; x < 600; x += 10) {
          const box = { left: x - 0.01, top: y - 0.01, right: x + 0.01, bottom: y + 0.01 };
          const at = JSON.stringify({ x, y });
          ray.setFromCamera(new THREE.Vector2((x / 600) * 2 - 1, 1 - (y / 600) * 2), camera);
          const part = stock.pick(ray.ray)?.id;
          takes(fast.pickBox(box, view, { parts: true, elements: new Set() }).map(hit => hit.id), part, metAt(x, y, found => stock.pick(found)?.id), at);
          // (A box passes over a triangle with a corner behind the eye, as it always has: not the inside camera's faces.)
          if (camera.isOrthographicCamera) {
            ray.setFromCamera(new THREE.Vector2((x / 600) * 2 - 1, 1 - (y / 600) * 2), camera);
            const face = stock.pickElement(ray.ray, view, { edges: false })?.id;
            takes(fast.pickBox(box, view, { edges: false }).map(hit => hit.id), face, metAt(x, y, found => stock.pickElement(found, view, { edges: false })?.id), at);
          }
          if (part) met += 1;
        }
      }
    }
  }
  assert.ok(met > 5000, "the rays meet the parts");
  assert.deepEqual([...kinds].sort(), ["edge", "face", "part"]);
  assert.ok(geometries(fast).every(geometry => geometry.boundsTree), "each part's BVH, built by the box");
  assert.ok(geometries(stock).every(geometry => !geometry.boundsTree));
  assert.deepEqual(geometries(fast).map(geometry => geometry.index.array), indices, "over the index as it was: faces are read by triangle");
  for (const scene of scenes) scene.dispose();
});

test("a press on the empty space beside a part is off the model as it is drawn, though a click's reach would take the edge", async () => {
  // Where Box select's box may start (the XBF renderer's `mayStart`): what is drawn under the press, an
  // edge within its own line's pixels (`edgeDrawn`), not a click's reach.
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const camera = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  camera.position.set(0, 0, 100);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  // Ten pixels to the scene's unit; the plate's side at x = -20, seen edge on from above.
  const view = { camera, width: 600, height: 600 };
  const at = (x, options) => scene.pickElement(new THREE.Ray(new THREE.Vector3(x, 5, 100), new THREE.Vector3(0, 0, -1)), view,
    { faces: true, edges: true, parts: true, elements: null, ...options });
  const drawn = { pixels: XBF_PICK_PIXELS.edgeDrawn };
  // Four pixels off the plate, over nothing: a click takes its edge; a box starts there.
  assert.equal(at(-20.4)?.kind, "edge");
  assert.equal(at(-20.4, drawn), null);
  // On the edge's line, and on the plate: the model, either way.
  assert.equal(at(-20.1, drawn)?.kind, "edge");
  assert.equal(at(-15, drawn)?.instance, 0);
  scene.dispose();
  document.release();
});

test("picking: an edge wins over the face under the pointer only when it is that face's own, as a STEP's", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const camera = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  camera.position.set(0, 0, 100);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const view = { camera, width: 600, height: 600 };
  const at = (x, y, options) => scene.pickElement(new THREE.Ray(new THREE.Vector3(x, y, 100), new THREE.Vector3(0, 0, -1)), view, options);
  // The faces' own edges, read from the mesh: every edge of the plate bounds one or two of its faces.
  const owners = xbfFaceEdges(document.parts.get(PLATE.key).mesh);
  const owned = new Set([...owners.values()].flatMap(edges => [...edges]));
  assert.equal(owned.size, Object.keys(PLATE.edgeNames).length);
  // On a peg's top face, half a pixel inside its rim: the rim is the face's own edge, so it wins.
  const rim = at(12, 2.95);
  assert.deepEqual([rim.kind, rim.instance], ["edge", 1]);
  const top = at(12, 0);
  assert.deepEqual([top.kind, top.instance], ["face", 1]);
  assert.ok(xbfFaceEdges(document.parts.get(PEG.key).mesh).get(top.ordinal).has(rim.ordinal));
  // Half a pixel outside the rim, over the plate: the rim is as near, but not the plate face's, so the face wins.
  const plate = at(12, 3.05);
  assert.deepEqual([plate.kind, plate.instance], ["face", 0]);
  assert.equal(owners.get(plate.ordinal)?.has(rim.ordinal) && rim.instance === 0, false);
  // A resting pointer reaches less far than a press: the rim from 6 pixels inside is the press's, not the hover's.
  assert.equal(at(12, 2.35).kind, "edge");
  assert.equal(at(12, 2.35, { hover: true }).kind, "face");
  // Off the plate's side, with no face under the pointer: the silhouette edge is taken.
  const silhouette = at(-20.3, 5);
  assert.deepEqual([silhouette.kind, silhouette.instance], ["edge", 0]);
  assert.equal(at(-21, 5), null, "beyond the edge's reach: nothing");
  scene.dispose();
  document.release();
});

test("a highlight's screen-space lines are registered with the viewport showing the scene, as a STEP's", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const registry = (size) => {
    const held = new Set();
    return { held, registerScreenSpaceLineMaterial: (material) => { held.add(material); material.resolution.set(...size); },
      unregisterScreenSpaceLineMaterial: material => held.delete(material) };
  };
  const first = registry([1239, 1273]);
  scene.setLineRegistry(first);
  scene.setElementHighlight({ hovered: "i1/edge/1", selected: [] });
  assert.equal(first.held.size, 1, "the hovered edge's line, registered as it is made");
  const [material] = first.held;
  assert.deepEqual(material.resolution.toArray(), [1239, 1273], "at the viewport's drawing buffer");
  // A new viewport (a restored context) takes every line the scene holds.
  const second = registry([826, 849]);
  scene.setLineRegistry(second);
  assert.deepEqual([first.held.size, second.held.size], [0, 1]);
  scene.setElementHighlight({ hovered: null, selected: [] });
  assert.equal(second.held.size, 0, "a dropped highlight is unregistered");
  scene.setElementHighlight({ hovered: null, selected: ["i1/edge/1"] });
  scene.dispose();
  assert.equal(second.held.size, 0, "and every line with the scene");
  document.release();
});

test("a sibling draws the same geometry with its own objects; versions are asked of the engine, facts of the core", async () => {
  const { fetch, asked, served: answer, core } = engine({ version: { version: "9-9" } });
  const document = await loadXbfDocument(answer);
  const scene = createXbfScene(THREE, document);
  scene.setHiddenParts(["i2"]);
  const sibling = scene.createSibling();
  const meshOf = (s, at) => s.object3D.children[at].children[0].children.find(child => child.isMesh);
  assert.equal(meshOf(sibling, 0).geometry.attributes.position, meshOf(scene, 0).geometry.attributes.position);
  assert.notEqual(meshOf(sibling, 0), meshOf(scene, 0));
  assert.deepEqual(sibling.hiddenParts(), ["i2"]);
  sibling.dispose();
  assert.deepEqual(await waitForXbfVersion(URL_BASE, STRUCTURE.version, { fetch, wait: 5 }),
    { version: "9-9", building: null, failed: null, progress: null, parameters: null });
  assert.match(asked.at(-1), /\/version\?after=.*&wait=5$/);
  // A build of the document: its stage while it runs, its error once it fails, and the count to wait past.
  const frame = { phase: "body", label: "Building geometry", detail: "peg", done: 1, total: 2, determinate: true };
  const failed = { model: "bracket.py::bracket", error: "ValueError: no peg", progress: frame };
  for (const build of [{ building: frame, failed: null, progress: 3 }, { building: null, failed, progress: 4 }]) {
    const building = engine({ version: { version: STRUCTURE.version, ...build } });
    assert.deepEqual(await waitForXbfVersion(URL_BASE, STRUCTURE.version, { fetch: building.fetch, wait: 5, progress: 2 }),
      { version: STRUCTURE.version, parameters: null, ...build });
    assert.match(building.asked.at(-1), /\/version\?after=.*&wait=5&progress=2$/);
  }
  assert.deepEqual(await document.facts(PLATE.key, "face", 3), { kind: "face", ordinal: 3, area: 12.5 });
  assert.deepEqual(await document.facts(PLATE.key, "face", 3), { kind: "face", ordinal: 3, area: 12.5 });
  assert.deepEqual(core.asked.filter(([op]) => op === "fact"), [["fact", 0, "face", 3]], "asked once, by the part's index");
  await assert.rejects(document.facts(PLATE.key, "solid", 1), /face, an edge or a vertex/);
  await assert.rejects(document.facts("no-such-key", "face", 1), /no part no-such-key/);
  scene.dispose();
  document.release();
});

test("the engine's look is read beside the document, once per engine", async () => {
  const first = engine();
  const v1 = await loadXbfDocument(first.served);
  const { image, ...environment } = v1.look.environment;
  assert.deepEqual({ ...v1.look, environment }, { ...parseXbfLook(ENGINE_LOOK) });
  assert.deepEqual([image.width, image.height, ...image.data], [1, 1, 1, 1, 1, 1], "its environment's image, decoded");
  assert.deepEqual(first.asked.filter(url => url.includes("/api/v1/look")), ["http://127.0.0.1:9/api/v1/look", "http://127.0.0.1:9/api/v1/look/environment"]);
  const second = engine();
  const v2 = await loadXbfDocument(second.served, { previous: v1 });
  assert.equal(v2.look, v1.look, "a later version keeps the look its engine served");
  assert.equal(second.asked.some(url => url.includes("/api/v1/look")), false);
  v1.release();
  v2.release();
  const lookless = engine();
  const fetchLookless = async url => (url.endsWith("/api/v1/look") ? new Response("{}", { status: 404 }) : lookless.fetch(url));
  await assert.rejects(loadXbfDocument({ ...lookless.served, fetch: fetchLookless }), /the engine's look: the engine answered 404/);
  assert.equal(lookless.core.held, 0, "a document that does not open lets the core's go");
});

test("an engine document's scene brings the engine's rig; its regular modes wear the engine's colours, Preview its own", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  assert.deepEqual(scene.rig, xbfLookRig(document.look));
  assert.deepEqual(scene.createSibling().rig, scene.rig, "Preview's sibling brings it too, for the stage to leave aside");
  const [plate, peg] = scene.object3D.children.map(carrier => carrier.children[0].children.find(child => child.isMesh));
  // The theme's workbench grading and lift, which the engine's look draws without.
  const graded = { ...LOOK, materialSettings: { ...LOOK.materialSettings, saturation: 1.18, contrast: 1.12, brightness: 1.02 } };
  scene.setSurfaceLook(graded);
  const [own] = plate.material;
  const squared = PLATE.color.slice(0, 3).map(value => value ** 2);
  own.color.toArray().forEach((value, at) => assert.ok(Math.abs(value - squared[at]) < 1e-6, "the colour, linear, squared"));
  assert.deepEqual([own.roughness, own.metalness, own.clearcoat, own.envMapIntensity, own.emissiveIntensity],
    [PLAIN.roughness, 0, 0, 1, 0], "the look's plain finish, and no lift");
  const fill = new THREE.Color(LOOK.materialSettings.defaultColor);
  peg.material.color.toArray().forEach((value, at) => assert.ok(Math.abs(value - fill.toArray()[at] ** 2) < 1e-6,
    "an uncoloured part: the fill, squared"));
  // Preview's photographic look (ungraded, as the studio's is) keeps the colour as written and its own finish.
  scene.setSurfaceLook({ ...LOOK, authored: true });
  const [previewed] = plate.material;
  assert.equal(previewed.color.getHex(), new THREE.Color().setRGB(...PLATE.color.slice(0, 3), THREE.LinearSRGBColorSpace).getHex());
  assert.deepEqual([previewed.roughness, previewed.emissiveIntensity], [0.58, 0.02]);
  scene.dispose();
  // A document read without the look (none of the engine's pages): the theme's rig, as before.
  const bare = createXbfScene(THREE, { ...document, look: null });
  assert.equal(bare.rig, null);
  bare.dispose();
  document.release();
});

test("an element's facts are read where its instance places it: points moved, lengths and areas kept", () => {
  // The second peg: translated to (-12, 0, 8).
  const matrix = STRUCTURE.instances[2].matrix;
  const placed = placeXbfFacts({ kind: "face", area: 12, centroid: [0, 0, 6], box: { min: [-3, -3, 6], max: [3, 3, 6] } }, matrix);
  assert.deepEqual(placed.centroid, [-12, 0, 14]);
  assert.deepEqual(placed.box, { min: [-15, -3, 14], max: [-9, 3, 14] });
  assert.equal(placed.area, 12);
  assert.deepEqual(placeXbfFacts({ kind: "edge", length: 2, endpoints: [[1, 0, 0], [3, 0, 0]] }, matrix).endpoints, [[-11, 0, 8], [-9, 0, 8]]);
  assert.deepEqual(placeXbfFacts({ kind: "vertex", position: [0, 0, 0] }, matrix).position, [-12, 0, 8]);
  // A quarter turn about Z: a box is the box of its turned corners.
  const turned = [0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  assert.deepEqual(placeXbfFacts({ box: { min: [0, 0, 0], max: [2, 1, 1] } }, turned).box, { min: [-1, 0, 0], max: [0, 2, 1] });
});

test("Explode moves each instance's carrier by the document's tree, and puts it back", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  assert.equal(scene.explodeParts, STRUCTURE.instances.length);
  const rest = JSON.stringify(scene.bounds);
  const carriers = scene.object3D.children;
  assert.equal(scene.setExplode(1), true);
  assert.ok(carriers.some(carrier => carrier.position.lengthSq() > 0), "the instances moved apart");
  assert.notEqual(JSON.stringify(scene.bounds), rest);
  assert.equal(scene.setExplode(0), true);
  assert.ok(carriers.every(carrier => carrier.position.lengthSq() === 0));
  assert.equal(JSON.stringify(scene.bounds), rest);
  scene.dispose();
  document.release();
});

test("a read the engine refuses carries its status: a 404 is a document the engine no longer holds", async () => {
  const gone = async () => new Response(JSON.stringify({ error: "not found" }), { status: 404, headers: { "content-type": "application/json" } });
  await assert.rejects(waitForXbfVersion(`${URL_BASE}`, "v1", { fetch: gone }), error => error.status === 404 && /answered 404 \(not found\)/.test(error.message));
});

test("Select's Filter: every mix of Faces, Edges and Parts picks and boxes only what it ticks", async () => {
  const document = await loadXbfDocument(engine().served);
  const scene = createXbfScene(THREE, document);
  const camera = new THREE.OrthographicCamera(-30, 30, 30, -30, 0.1, 1000);
  camera.position.set(0, 0, 100);
  camera.lookAt(0, 0, 0);
  camera.updateMatrixWorld();
  const view = { camera, width: 600, height: 600 };
  const ray = (x, y) => new THREE.Ray(new THREE.Vector3(x, y, 100), new THREE.Vector3(0, 0, -1));
  const box = (x0, y0, x1, y1) => ({ left: (x0 + 30) * 10, right: (x1 + 30) * 10, top: (30 - y1) * 10, bottom: (30 - y0) * 10 });
  // The peg's elements open (instance 1), the plate's not (instance 0), as an assembly's Filter picks with
  // a part's row open: on the peg a face or an edge (the part, where neither is ticked there), on the plate the part.
  const elements = new Set([1]);
  const kindOf = hit => (hit ? hit.kind ?? "part" : "nothing");
  for (const faces of [false, true]) for (const edges of [false, true]) for (const parts of [false, true]) {
    const options = { faces, edges, parts, elements };
    const said = JSON.stringify({ faces, edges, parts });
    const allowed = new Set([...(faces ? ["face"] : []), ...(edges ? ["edge"] : []), ...(parts ? ["part"] : [])]);
    // A click: the peg's top, its rim, and the plate's top.
    const pegTop = kindOf(scene.pickElement(ray(12, 0), view, options));
    const rim = kindOf(scene.pickElement(ray(12, 2.95), view, options));
    const plate = scene.pickElement(ray(-7, 5), view, options);
    assert.equal(pegTop, faces ? "face" : parts ? "part" : "nothing", `peg top ${said}`);
    assert.equal(rim, edges ? "edge" : faces ? "face" : parts ? "part" : "nothing", `rim ${said}`);
    assert.deepEqual(plate ? [plate.id, plate.kind] : null, parts ? ["i0", null] : null, `plate ${said}`);
    // A box over both: what it takes is of the kinds ticked, and the plate whole only where Parts is.
    const taken = scene.pickBox(box(8, -4, 16, 4), view, options);
    assert.ok(taken.every(hit => allowed.has(kindOf(hit))), `box ${said}: ${taken.map(kindOf)}`);
    assert.ok(taken.every(hit => !hit.kind || hit.instance === 1), `box ${said}: faces and edges of the open part alone`);
    assert.equal(taken.some(hit => hit.id === "i0"), parts, `box ${said}: the plate`);
    if (faces) assert.ok(taken.some(hit => hit.kind === "face"), `box ${said}: a face`);
    if (edges) assert.ok(taken.some(hit => hit.kind === "edge"), `box ${said}: an edge`);
  }
  scene.dispose();
  document.release();
});


test("a selected occurrence is outlined as wide as a picked face, with edges on or off, hidden behind solid parts; a hovered one is not", async () => {
  const document = await loadXbfDocument(URL_BASE, { fetch: engine().fetch });
  const scene = createXbfScene(THREE, document);
  const peg = scene.object3D.children[1].children[0];
  const edges = () => peg.children.filter(child => child.isLineSegments);
  const outline = () => peg.children.find(child => child.name === "selected outline");
  const originals = edges();
  assert.ok(originals.length > 0);
  const materials = originals.map(edge => edge.material);
  const blue = new THREE.Color(SCENE_COLORS.selectedEdge);
  scene.setEdgeLook({ enabled: false });
  scene.setHighlight({ selected: ["i1"] });
  assert.deepEqual(edges(), originals);
  for (const edge of edges()) assert.equal(edge.visible, false);
  const line = outline().children[0];
  assert.ok(line.material.color.equals(blue));
  assert.equal(line.material.depthTest, true);
  assert.equal(line.material.linewidth, 3);
  assert.equal(scene.screenSpaceLineMaterialCount, 1);
  scene.setEdgeLook({ enabled: true, visibility: "all" });
  assert.equal(outline().children[0].material.depthTest, true);
  scene.setHighlight({ hovered: ["i1"] });
  assert.equal(outline(), undefined);
  assert.equal(scene.screenSpaceLineMaterialCount, 0);
  scene.setHighlight({});
  assert.deepEqual(edges().map(edge => edge.material), materials);
  scene.setElementHighlight({ selected: ["i1/edge/1"] });
  const selected = peg.children.find(child => child.name === "selected edge");
  assert.ok(selected.children[0].material.color.equals(blue));
  scene.dispose();
  document.release();
});

test("a version whose facts the engine answered for another (a build landed between) keeps the version before's word on each parameter", async () => {
  const structure = { ...STRUCTURE, parameters: [{ name: "width", value: 40, kind: "float" }] };
  const live = [{ name: "width", writable: true, source: "plate.py" }];
  const v1 = await loadXbfDocument(engine({ structure, live }).served, { cache: null });
  assert.equal(v1.structure.parameters[0].writable, true);
  // v2's bytes read, but each time the engine's version answer is already a newer one's.
  const rebuilt = { ...structure, version: "2-2" };
  const v2 = await loadXbfDocument(engine({ structure: rebuilt, live, version: { version: "3-3" } }).served, { previous: v1, cache: null });
  assert.deepEqual([v2.version, v2.structure.parameters[0].writable, v2.structure.parameters[0].reason], ["2-2", true, null],
    "no row turns read-only for the while");
  // With no version before to carry (a first read), it is read only until the next answer, as it says.
  const first = await loadXbfDocument(engine({ structure: rebuilt, live, version: { version: "3-3" } }).served, { cache: null });
  assert.deepEqual([first.structure.parameters[0].writable, first.structure.parameters[0].reason], [false, "unavailable"]);
  v1.release(); v2.release(); first.release();
});

test("a fact the core gives as null is left null where its instance places the rest, never NaN", () => {
  const moved = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 10, 0, 0, 1];
  const placed = placeXbfFacts({ kind: "face", area: 4, centroid: null, box: null, position: [1, 2, 3], endpoints: [null, [0, 0, 0]] }, moved);
  assert.deepEqual(placed, { kind: "face", area: 4, centroid: null, box: null, position: [11, 2, 3], endpoints: [null, [10, 0, 0]] });
});
