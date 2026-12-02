import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";

import { isKitScene, sceneFramingBounds } from "../viewer/sceneContract.js";
import { createGlbScene } from "./glbScene.js";

const INSPECT = Object.freeze({
  defaultColor: "#b6c4ce", fillColors: ["#b6c4ce", "#f4a7a7", "#f8c77e"], cycleColors: false, overrideSourceColors: false,
  tintStrength: 0, roughness: 0.58, metalness: 0.02, clearcoat: 0.12, clearcoatRoughness: 0.42, envMapIntensity: 0.42, emissiveIntensity: 0.02
});
const look = (patch = {}) => ({ materialSettings: { ...INSPECT, ...patch.materialSettings }, authored: patch.authored === true,
  surface: { style: "shaded", opacity: 1, ...patch.surface } });

function glbDocument({ animatedBounds = null } = {}) {
  const scene = new THREE.Group();
  const texture = new THREE.Texture();
  const steel = new THREE.MeshStandardMaterial({ color: "#336699", roughness: 0.2, metalness: 1, map: texture });
  const plain = new THREE.MeshStandardMaterial({ color: "#dddddd" });
  plain.userData.cadSourceColor = false;
  const body = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), steel);
  const lid = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), plain);
  const skinned = new THREE.SkinnedMesh(new THREE.BoxGeometry(1, 1, 1), steel);
  const lamp = new THREE.PointLight("#ffffff", 5);
  scene.add(body, lid, skinned, lamp);
  return { document: { scene, clips: [], cadRootMatrix: new THREE.Matrix4().makeScale(1000, 1000, 1000).toArray(),
    restBounds: { min: [-500, -500, -500], max: [500, 500, 500] }, animatedBounds }, body, lid, skinned, lamp, steel, plain, texture };
}

test("the scene is the file's native hierarchy in CAD space, under the kit's contract", () => {
  const { document, body, skinned, lamp } = glbDocument();
  const scene = createGlbScene(THREE, document);
  assert.equal(isKitScene(scene), true);
  assert.equal(document.scene.parent, scene.object3D, "the native scene is adopted, never flattened");
  assert.deepEqual(scene.object3D.matrix.elements.slice(0, 1), [1000]);
  assert.deepEqual(sceneFramingBounds(scene), document.restBounds);
  assert.equal(lamp.visible, false, "the viewer owns the one lighting rig");
  assert.equal(body.castShadow, true);
  assert.deepEqual([body.frustumCulled, skinned.frustumCulled], [true, false], "a deforming mesh outgrows its rest-pose culling box");
  assert.equal(scene.meshCount, 3);
});

test("a file with clips is framed at rest, the pose it opens in, and lit on the box sampled over every pose", () => {
  const animatedBounds = { min: [-500, -500, -500], max: [2500, 500, 500] };
  const { document } = glbDocument({ animatedBounds });
  const scene = createGlbScene(THREE, document);
  assert.deepEqual([sceneFramingBounds(scene), scene.bounds], [document.restBounds, animatedBounds]);
});

test("Inspect wears the viewer's finish and keeps colour, map and opacity; Render restores the authored finish", () => {
  const { document, body, lid, steel, texture } = glbDocument();
  const scene = createGlbScene(THREE, document);
  scene.setSurfaceLook(look());
  assert.deepEqual([body.material.roughness, body.material.metalness, body.material.clearcoat], [0.58, 0.02, 0.12]);
  assert.equal(body.material.map, texture);
  assert.equal(lid.material.color.getHexString(), new THREE.Color("#b6c4ce").getHexString(), "an uncoloured part takes the viewer's surface colour");
  scene.setSurfaceLook(look({ authored: true }));
  assert.equal(body.material, steel);
  assert.deepEqual([steel.roughness, steel.metalness, steel.color.getHexString()], [0.2, 1, "336699"]);
  assert.equal(lid.material.color.getHexString(), "dddddd", "Render shows the file as written");
});

test("colour modes and surface style apply to the native scene and are fully reversible", () => {
  const { document, body, lid, skinned, steel, texture } = glbDocument();
  const scene = createGlbScene(THREE, document);
  scene.setSurfaceLook(look({ materialSettings: { overrideSourceColors: true, defaultColor: "#ff8800", fillColors: ["#ff8800"] } }));
  assert.deepEqual([body, lid, skinned].map(mesh => mesh.material.color.getHexString()), ["ff8800", "ff8800", "ff8800"]);
  assert.equal(body.material.map, null);
  scene.setSurfaceLook(look({ materialSettings: { overrideSourceColors: true, cycleColors: true } }));
  assert.equal(new Set([body, lid, skinned].map(mesh => mesh.material.color.getHexString())).size, 3, "a palette colour per mesh, even where the file shared one material");
  scene.setSurfaceLook(look({ surface: { style: "flat", opacity: 0.4 } }));
  assert.deepEqual([body.material.isMeshBasicMaterial, body.material.opacity, body.material.transparent], [true, 0.4, true]);
  scene.setSurfaceLook(look({ authored: true }));
  assert.equal(body.material, steel);
  assert.deepEqual([steel.map, steel.opacity, steel.transparent, steel.color.getHexString()], [texture, 1, false, "336699"]);
});

test("dispose releases the document once: geometry, materials and textures, and the look's own stand-ins", () => {
  const { document, body, steel, texture } = glbDocument();
  const released = { geometry: 0, material: 0, texture: 0, standIn: 0 };
  body.geometry.dispose = () => { released.geometry += 1; };
  steel.dispose = () => { released.material += 1; };
  texture.dispose = () => { released.texture += 1; };
  const scene = createGlbScene(THREE, document);
  const host = new THREE.Group();
  host.add(scene.object3D);
  scene.setSurfaceLook(look());
  body.material.dispose = () => { released.standIn += 1; };
  scene.dispose();
  scene.dispose();
  assert.equal(scene.object3D.parent, null);
  assert.equal(body.material, steel, "the authored material is back before it is released");
  assert.deepEqual(released, { geometry: 1, material: 1, texture: 1, standIn: 1 });
  assert.doesNotThrow(() => scene.setSurfaceLook(look()), "a late look from the viewport is ignored, never applied to released materials");
});

// Two nodes that draw, as `glbMeshData.js` marks a file's nodes: a lit box and an unlit one, both
// named "part" (an exporter's habit), 2 m apart along glTF's X.
function nodeDocument() {
  const scene = new THREE.Group();
  const node = (index, x, material) => {
    const object = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), material);
    object.position.x = x;
    object.name = "part";
    Object.assign(object.userData, { gltfNode: index, gltfNodePath: String(index + 1) });
    scene.add(object);
    return object;
  };
  const lit = node(0, 0, new THREE.MeshStandardMaterial({ color: "#336699" }));
  const unlit = node(1, 2, new THREE.MeshBasicMaterial({ color: "#00ff00" }));
  return { document: { scene, clips: [], cadRootMatrix: new THREE.Matrix4().makeScale(1000, 1000, 1000).toArray(),
    restBounds: { min: [-500, -500, -500], max: [2500, 500, 500] }, animatedBounds: null }, lit, unlit };
}

test("a GLB's nodes are what Select picks and Quick Edit names: `n<index>`, the file's `nodes[index]`, with the point hit", () => {
  const { document, lit, unlit } = nodeDocument();
  const scene = createGlbScene(THREE, document);
  scene.object3D.updateMatrixWorld(true);
  const hit = scene.pick(new THREE.Ray(new THREE.Vector3(2000, 0, 5000), new THREE.Vector3(0, 0, -1)));
  assert.deepEqual([hit.id, hit.name, hit.point.map(Math.round)], ["n1", "part (n1)", [2000, 0, 500]]);
  // Its card: its index, its triangles, the size it draws at in the file's metres, its authored material's name.
  assert.deepEqual(scene.describePart("n0").facts.map(fact => fact.value), ["nodes[0]", "12", "1 × 1 × 1 m"]);
  // The hover tip's: its name alone, measuring nothing.
  assert.deepEqual([scene.nameOf("n1"), scene.nameOf("n9")], ["part (n1)", ""]);
  const named = nodeDocument();
  named.lit.material.name = "steel";
  const card = createGlbScene(THREE, named.document);
  card.object3D.updateMatrixWorld(true);
  assert.deepEqual(card.describePart("n0").facts.map(fact => fact.value), ["nodes[0]", "12", "1 × 1 × 1 m", "steel"]);
  assert.deepEqual([scene.hasPart("n0"), scene.hasPart("n9"), scene.units], [true, false, { unit: "m", perWorld: 0.001 }]);
  assert.deepEqual([lit.userData.partId, unlit.userData.partId], ["n0", "n1"], "what Annotate hangs a mark on");
  // A pick lights its node; letting go puts back even what the look does not own (an unlit material).
  scene.setSurfaceLook(look({ authored: true }));
  scene.setHighlight({ selected: ["n1"] });
  assert.notEqual(unlit.material.color.getHexString(), "00ff00");
  scene.setHighlight({ selected: [] });
  assert.equal(unlit.material.color.getHexString(), "00ff00");
  // Clip cuts what the look dressed, the look's later stand-ins too, and a pick ignores what it cut away.
  scene.setClipPlanes([new THREE.Plane(new THREE.Vector3(-1, 0, 0), 1000)]);
  scene.setSurfaceLook(look());
  assert.deepEqual([lit.material.clippingPlanes?.length, unlit.material.clippingPlanes?.length], [1, 1]);
  assert.equal(scene.pick(new THREE.Ray(new THREE.Vector3(2000, 0, 5000), new THREE.Vector3(0, 0, -1))), null);
  scene.dispose();
});

test("a GLB of two nodes explodes them apart, its box following, and back to where they were authored", () => {
  const { document, lit, unlit } = nodeDocument();
  const scene = createGlbScene(THREE, document);
  assert.equal(scene.explodeParts, 2);
  assert.equal(scene.setExplode(1), true);
  assert.ok(unlit.position.x - lit.position.x > 2, "further apart");
  assert.ok(scene.bounds.max[0] - scene.bounds.min[0] > 3000, "the box they make");
  assert.equal(scene.setExplode(1), false, "the same amount moves nothing");
  scene.setExplode(0);
  assert.deepEqual([lit.position.x, unlit.position.x, scene.bounds], [0, 2, document.restBounds]);
  scene.dispose();
});

test("a GLB's node tree is the view's panel's Model tab: every node under the one it hangs from, the ones that draw its parts", () => {
  const { document, lit, unlit } = nodeDocument();
  // A group node over the two: it draws nothing itself, so it is a branch to open, no part.
  const group = new THREE.Group();
  group.name = "assembly";
  group.userData.gltfNode = 2;
  document.scene.add(group);
  group.add(lit, unlit);
  const scene = createGlbScene(THREE, document);
  const shape = nodes => nodes.map(({ id, label, part, children }) => [id, label, part, shape(children)]);
  assert.deepEqual(shape(scene.nodeTree), [["n2", "assembly", null, [["n0", "part (n0)", "n0", []], ["n1", "part (n1)", "n1", []]]]]);
});

test("a GLB's nodes hide and isolate with what is under them, out of the picture, the pick and the fit, the hierarchy untouched", () => {
  const { document, lit, unlit } = nodeDocument();
  // A node that draws and holds another: n1 hangs from n0, two metres to its right.
  lit.add(unlit);
  const scene = createGlbScene(THREE, document);
  scene.object3D.updateMatrixWorld(true);
  const ray = x => new THREE.Ray(new THREE.Vector3(x, 0, 5000), new THREE.Vector3(0, 0, -1));
  const drawn = mesh => mesh.layers.test(new THREE.Layers());
  const span = () => { const box = scene.shownBounds(); return box && [Math.round(box.min[0]), Math.round(box.max[0])]; };
  assert.deepEqual(span(), [-500, 2500]);

  scene.setHiddenParts(["n1", "n9"]);
  assert.deepEqual(scene.hiddenParts(), ["n1"], "a node that does not draw is ignored");
  assert.deepEqual([drawn(lit), drawn(unlit), unlit.parent, unlit.visible], [true, false, lit, true], "left out, not moved or made invisible");
  assert.equal(scene.pick(ray(2000)), null, "a ray passes through what is hidden");
  assert.deepEqual([span(), scene.selectionBounds(["n1"])], [[-500, 500], null]);

  // Hiding a node takes what is under it, as selecting it lights what is under it.
  scene.setHiddenParts(["n0"]);
  assert.deepEqual([drawn(lit), drawn(unlit)], [false, false]);
  assert.equal(scene.shownBounds(), null);

  // Isolating the node under another leaves its owner out and draws it, which `visible` on the owner could not.
  scene.setHiddenParts([]);
  scene.setFocusedParts(["n1"]);
  assert.deepEqual([drawn(lit), drawn(unlit)], [false, true]);
  assert.deepEqual([scene.pick(ray(0)), scene.pick(ray(2000))?.id], [null, "n1"]);
  assert.deepEqual(span(), [1500, 2500]);
  scene.setFocusedParts([]);
  assert.deepEqual([drawn(lit), drawn(unlit), span()], [true, true, [-500, 2500]]);

  // Preview's scene is the model as authored: nothing hidden.
  scene.setHiddenParts(["n1"]);
  const sibling = scene.createSibling();
  const copies = [];
  sibling.object3D.traverse(object => { if (object.isMesh) copies.push(object); });
  assert.deepEqual([sibling.hiddenParts(), copies.length, copies.every(drawn)], [[], 2, true], "its copies drawn, the hidden one's too");
  sibling.dispose();
  scene.dispose();
});
