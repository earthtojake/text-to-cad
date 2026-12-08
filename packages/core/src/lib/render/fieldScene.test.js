import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import { buildFieldScene, FIELD_CLIP_PLANES, fieldClipUniforms, writeFieldClip } from "./fieldScene.js";

// A field as the engine answers one, with nothing to march: enough to build its scene.
const payload = (extra = {}) => ({
  schema: 1, target: "glsl-es300", code: "", entry: { march: "gsl_march", field: "gsl_field" }, region: [-10, -10, -10, 10, 10, 10],
  uniformBlock: "Field", uniforms: [{ name: "time", type: "f32", offset: 0, value: [0] }],
  sliders: [{ name: "r", uniform: "u_r", type: "f32", offset: 4, value: 4, min: 2, max: 8 }], bodies: [], ...extra
});
const drawn = scene => scene.object3D.children[0];

test("a field's clock is its block's time, set in seconds, and played only where the model reads it", () => {
  const still = buildFieldScene(THREE, payload());
  assert.equal(still.timed, false);
  const timed = buildFieldScene(THREE, payload({ timed: true }));
  assert.equal(timed.timed, true);
  const clock = drawn(timed).material.uniformsGroups[0].uniforms[0];
  assert.equal(timed.setTime(1.5), true);
  assert.equal(clock.value, 1.5);
  assert.equal(timed.setTime(1.5), false, "the same second moves nothing");
  assert.equal(timed.setTime(Number.NaN), false);
  // A block with no time has no clock, whatever the engine said of the source.
  const none = buildFieldScene(THREE, payload({ timed: true, uniforms: [], sliders: [{ name: "r", uniform: "u_r", type: "f32", offset: 0, value: 4, min: 2, max: 8 }] }));
  assert.deepEqual([none.timed, none.setTime(2)], [false, false]);
});

test("a section's planes are written in the field's own frame", () => {
  const uniforms = fieldClipUniforms(THREE);
  assert.deepEqual([uniforms.uClip.value.length, uniforms.uClipCount.value], [FIELD_CLIP_PLANES, 0]);
  // The scene keeps x >= 5; the field stands 3 along x, so in its own frame that is x >= 2.
  const toLocal = new THREE.Matrix4().makeTranslation(-3, 0, 0);
  writeFieldClip(THREE, uniforms, [new THREE.Plane(new THREE.Vector3(1, 0, 0), -5)], toLocal);
  assert.equal(uniforms.uClipCount.value, 1);
  assert.deepEqual(uniforms.uClip.value[0].toArray().map(value => Math.round(value * 1e6) / 1e6), [1, 0, 0, -2]);
  writeFieldClip(THREE, uniforms, [], toLocal);
  assert.equal(uniforms.uClipCount.value, 0);
  // More planes than the shader holds: the first of them.
  writeFieldClip(THREE, uniforms, Array.from({ length: 6 }, () => new THREE.Plane(new THREE.Vector3(0, 0, 1), 0)), toLocal);
  assert.equal(uniforms.uClipCount.value, FIELD_CLIP_PLANES);
});

test("a field takes a section and is capped only where its library can say what is solid", () => {
  const scene = buildFieldScene(THREE, payload());
  assert.match(drawn(scene).material.fragmentShader, /^precision highp sampler3D;\n#define FIELD_CAPS\n/);
  assert.match(drawn(scene).material.fragmentShader, /fieldClipped\(origin, direction, tEntry, tExit, cap\)/);
  scene.setClipPlanes([new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)]);
  drawn(scene).onBeforeRender({ getCurrentViewport: target => target.set(0, 0, 10, 10) }, null, new THREE.PerspectiveCamera());
  assert.equal(drawn(scene).material.uniforms.uClipCount.value, 1);
  scene.setClipPlanes(null);
  drawn(scene).onBeforeRender({ getCurrentViewport: target => target.set(0, 0, 10, 10) }, null, new THREE.PerspectiveCamera());
  assert.equal(drawn(scene).material.uniforms.uClipCount.value, 0);
  const older = buildFieldScene(THREE, payload({ entry: { march: "gsl_march" } }));
  assert.doesNotMatch(drawn(older).material.fragmentShader, /#define FIELD_CAPS/);
});

// A renderer as a pick meets it: what it was asked to draw, and the two texels the pick shader would write
// for the ray it was given (`march`: the ray in the field's frame, to its `[t, body, hit, 0, nx, ny, nz, 1]`).
function pickingRenderer(march, { floats = true } = {}) {
  const drawn = [];
  let target = null;
  return {
    drawn,
    capabilities: { isWebGL2: true },
    extensions: { has: name => floats && name === "EXT_color_buffer_float" },
    xr: { enabled: false },
    getCurrentViewport: into => into.set(0, 0, 800, 500),
    getRenderTarget: () => target,
    setRenderTarget(next) { target = next; },
    render(scene) {
      const material = scene.children[0].material;
      drawn.push({ material: material.name, origin: material.uniforms.uRayOrigin.value.toArray(), direction: material.uniforms.uRayDirection.value.toArray(),
        pixelScale: material.uniforms.uRayPixelScale.value });
    },
    readRenderTargetPixels(_target, _x, _y, width, height, into) {
      assert.deepEqual([width, height], [2, 1]);
      const { origin, direction } = drawn.at(-1);
      into.set(march(new THREE.Vector3(...origin), new THREE.Vector3(...direction)));
    }
  };
}
// The field of a ball of radius 4 about its own origin, as the march meets it.
const ballMarch = (origin, direction) => {
  const b = origin.dot(direction), d = b * b - (origin.lengthSq() - 16);
  if (d < 0) return [0, 0, 0, 0, 0, 0, 0, 0];
  const t = -b - Math.sqrt(d);
  const normal = origin.clone().addScaledVector(direction, t).normalize();
  return [t, 1, 1, 0, normal.x, normal.y, normal.z, 1];
};

test("a pick marches the pointer's ray on the GPU, in the field's frame, and answers the point in the scene's", () => {
  const scene = buildFieldScene(THREE, payload());
  // The field stands 10 along x in the scene.
  scene.object3D.position.set(10, 0, 0);
  scene.object3D.updateMatrixWorld(true);
  const ray = new THREE.Ray(new THREE.Vector3(10, 0, 50), new THREE.Vector3(0, 0, -1));
  assert.equal(scene.pick(ray), null, "nothing drawn yet: no renderer to march with");
  const renderer = pickingRenderer(ballMarch);
  const camera = new THREE.PerspectiveCamera(50, 1.6, 0.1, 1000);
  camera.updateMatrixWorld();
  drawn(scene).onBeforeRender(renderer, null, camera);
  const hit = scene.pick(ray);
  // The body the march met (its index, 1), by its id: the payload names none, so the first.
  assert.deepEqual([hit.id, hit.name], ["b1", "Body 1"]);
  assert.deepEqual(hit.point.toArray().map(value => Math.round(value * 1e6) / 1e6), [10, 0, 4]);
  const asked = renderer.drawn.at(-1);
  assert.equal(asked.material, "field pick");
  assert.deepEqual([asked.origin, asked.direction], [[0, 0, 50], [0, 0, -1]]);
  // At the tolerance of a pixel of the view last drawn (500 pixels high).
  assert.ok(Math.abs(asked.pixelScale - 2 * Math.tan(THREE.MathUtils.degToRad(25)) / 500) < 1e-9);
  assert.equal(renderer.getRenderTarget(), null, "the screen is the target again");
  assert.equal(scene.pick(new THREE.Ray(new THREE.Vector3(30, 0, 50), new THREE.Vector3(0, 0, -1))), null, "a ray that misses it");
  // A ray caster meets it there, with the surface's normal in the field's frame.
  const caster = new THREE.Raycaster(ray.origin, ray.direction);
  const [met] = caster.intersectObject(scene.object3D, true);
  assert.equal(met.object, drawn(scene));
  assert.equal(Math.round(met.distance * 1e6) / 1e6, 46);
  assert.deepEqual(met.face.normal.toArray().map(value => Math.round(value * 1e6) / 1e6), [0, 0, 1]);
  assert.equal(met.object.userData.partId, "field");
  // A renderer that cannot draw to floats picks nothing.
  const plain = buildFieldScene(THREE, payload());
  drawn(plain).onBeforeRender(pickingRenderer(ballMarch, { floats: false }), null, camera);
  assert.equal(plain.pick(new THREE.Ray(new THREE.Vector3(0, 0, 50), new THREE.Vector3(0, 0, -1))), null);
});

test("a field is measured in millimetres, drawn as its depth for what reads the view's depth, and caps its own cut", () => {
  const scene = buildFieldScene(THREE, payload());
  assert.deepEqual(scene.units, { unit: "mm", perWorld: 1 });
  const { depthMaterial, capsItself } = drawn(scene).userData;
  assert.equal(capsItself, true);
  assert.match(depthMaterial.fragmentShader, /gl_FragColor = vec4\(-\(uSceneToView \* vec4\(point, 1\.0\)\)\.z/);
  assert.equal(depthMaterial.uniforms, drawn(scene).material.uniforms, "the same uniforms as the field drawn");
  const camera = new THREE.PerspectiveCamera();
  camera.position.set(0, 0, 30);
  camera.updateMatrixWorld();
  drawn(scene).onBeforeRender({ getCurrentViewport: target => target.set(0, 0, 10, 10) }, null, camera);
  assert.equal(new THREE.Vector3(0, 0, 0).applyMatrix4(depthMaterial.uniforms.uSceneToView.value).z, -30);
});

test("a field on screen is a draft while what it shows moves, refined a frame at a time once it is still; the first frame is whole", () => {
  let time = 0;
  const scene = buildFieldScene(THREE, payload(), {}, { now: () => time });
  const owed = [];
  scene.setFrameRequest(decision => owed.push(decision.refine));
  const mesh = drawn(scene);
  const renderer = { getCurrentViewport: target => target.set(0, 0, 800, 500), getRenderTarget: () => null };
  const camera = new THREE.PerspectiveCamera(50, 1.6, 0.1, 1000);
  camera.position.set(0, 0, 40);
  camera.updateMatrixWorld();
  const draw = () => { time += 16; mesh.onBeforeRender(renderer, null, camera); return mesh.material.uniforms.uStepScale.value; };
  assert.equal(draw(), 1, "the first frame is the whole picture");
  assert.equal(draw(), 1, "nothing moved");
  assert.deepEqual(owed, []);
  // The camera moves: a draft, a frame owed; still again, refined to the whole picture.
  camera.position.set(5, 0, 40);
  camera.updateMatrixWorld();
  assert.equal(draw(), 0.75);
  assert.deepEqual([draw(), draw()], [1, 1]);
  assert.deepEqual(owed, [true]);
  // A slider moved is the view moving too.
  scene.setParameter("r", 6);
  assert.equal(draw(), 0.75);
  assert.equal(draw(), 1);
  // A render elsewhere (the ink's depth, a pick) is no frame on screen: the policy is not asked.
  const before = scene.quality.level;
  scene.setParameter("r", 7);
  mesh.onBeforeRender({ ...renderer, getRenderTarget: () => ({}) }, null, camera);
  assert.equal(scene.quality.level, before);
  assert.equal(scene.quality.pixelRatioCap(true), 1);
  assert.equal(scene.quality.pixelRatioCap(false), null);
});

test("a field is framed by the model's own bounds where the engine gives them, else by the box it marches", () => {
  const boxed = buildFieldScene(THREE, payload({ bounds: [-4, -3, -2, 4, 3, 2] }));
  assert.deepEqual([boxed.bounds, boxed.restBounds], [{ min: [-4, -3, -2], max: [4, 3, 2] }, { min: [-4, -3, -2], max: [4, 3, 2] }]);
  // The march still covers the whole box: a slider may grow the model past its bounds.
  assert.deepEqual(drawn(boxed).material.uniforms.uBoxMin.value.toArray(), [-10, -10, -10]);
  for (const bounds of [null, undefined, [1, 2, 3], [0, 0, 0, -1, 1, 1], [0, 0, 0, 1, 1, Number.NaN]]) {
    assert.deepEqual(buildFieldScene(THREE, payload({ bounds })).bounds, { min: [-10, -10, -10], max: [10, 10, 10] }, String(bounds));
  }
});

test("a field's bodies are its rows, named as the model returns them, each hidden, isolated and lit on its own", () => {
  const hook = "bool gsl_isShapeVisible(uint shapeIndex) {\n    return true;\n}\n";
  const scene = buildFieldScene(THREE, payload({ code: hook,
    bodies: [{ index: 1, name: "gear1" }, { index: 2, name: "body 2" }, { index: 3, name: "b1" }] }));
  // A name a reference can carry is the body's id; any other, its index.
  assert.deepEqual(scene.nodeTree, [
    { id: "gear1", label: "gear1", part: "gear1", children: [] }, { id: "b2", label: "body 2", part: "b2", children: [] },
    { id: "b3", label: "b1", part: "b3", children: [] }]);
  assert.deepEqual([scene.hasPart("gear1"), scene.hasPart("b2"), scene.hasPart("field"), scene.nameOf("b2")], [true, true, false, "body 2"]);
  assert.deepEqual(scene.describePart("b2").facts.map(fact => fact.value), ["2 of 3"]);
  // The hook gsl's union asks is answered by the bodies left out, a bit each.
  const material = drawn(scene).material;
  assert.equal(scene.hideable, true);
  assert.match(material.fragmentShader, /uniform int uFieldHidden;\nbool gsl_isShapeVisible\(uint shapeIndex\) \{\n  return shapeIndex > 30u/);
  scene.setHiddenParts(["b2", "nothing"]);
  assert.deepEqual([material.uniforms.uFieldHidden.value, scene.hiddenParts(), drawn(scene).visible], [1 << 2, ["b2"], true]);
  scene.setFocusedParts(["gear1"]);
  assert.equal(material.uniforms.uFieldHidden.value, (1 << 2) | (1 << 3));
  // Every body left out: nothing is drawn, framed or reached.
  scene.setHiddenParts(["gear1"]);
  assert.deepEqual([drawn(scene).visible, scene.shownBounds()], [false, null]);
  scene.setFocusedParts([]);
  scene.setHiddenParts([]);
  assert.deepEqual([material.uniforms.uFieldHidden.value, drawn(scene).visible], [0, true]);
  // A selected body is pulled toward the selection's blue; the others keep their colour.
  const before = material.uniforms.uSurface.value.map(colour => colour.toArray());
  scene.setHighlight({ selected: ["b2"] });
  const after = material.uniforms.uSurface.value.map(colour => colour.toArray());
  assert.notDeepEqual(after[2], before[2]);
  assert.deepEqual([after[1], after[3]], [before[1], before[3]]);
  scene.setHighlight({});
  assert.deepEqual(material.uniforms.uSurface.value.map(colour => colour.toArray()), before);
  // A model that names no bodies is one, the first; a gsl without the hook cannot leave one out alone.
  const plain = buildFieldScene(THREE, payload());
  assert.deepEqual([plain.nodeTree.map(row => row.id), plain.hideable], [["b1"], false]);
});
