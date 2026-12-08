import assert from "node:assert/strict";
import test from "node:test";
import * as THREE from "three";
import { buildFieldScene, FIELD_CLIP_PLANES, FIELD_DETAILS, fieldClipUniforms, fieldShortfall, writeFieldClip } from "./fieldScene.js";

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
  assert.match(drawn(scene).userData.depthMaterial.fragmentShader, /^precision highp sampler3D;\n#define FIELD_CAPS\n/);
  assert.match(drawn(scene).userData.depthMaterial.fragmentShader, /fieldClipped\(origin, direction, tEntry, tExit, cap\)/);
  scene.setClipPlanes([new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)]);
  drawn(scene).onBeforeRender({ getCurrentViewport: target => target.set(0, 0, 10, 10) }, null, new THREE.PerspectiveCamera());
  assert.equal(drawn(scene).material.uniforms.uClipCount.value, 1);
  scene.setClipPlanes(null);
  drawn(scene).onBeforeRender({ getCurrentViewport: target => target.set(0, 0, 10, 10) }, null, new THREE.PerspectiveCamera());
  assert.equal(drawn(scene).material.uniforms.uClipCount.value, 0);
  const older = buildFieldScene(THREE, payload({ entry: { march: "gsl_march" } }));
  assert.doesNotMatch(drawn(older).userData.depthMaterial.fragmentShader, /#define FIELD_CAPS/);
  // The cap: the one section colour (sectionCaps.js's) unless the view's Part colours are on.
  const plane = [new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)];
  assert.equal(scene.capColors(), "section", "as built");
  assert.equal(`#${drawn(scene).material.uniforms.uCapColor.value.getHexString(THREE.SRGBColorSpace)}`, "#e9a451");
  const capped = clip => { scene.setClipPlanes(plane, clip); return scene.capColors(); };
  assert.deepEqual([capped({ partColors: true }), capped({ partColors: false }), capped({ enabled: true }), capped(null)],
    ["parts", "section", "section", "section"]);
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
  // A camera at rest written again a rounding apart, frame after frame, has not moved: no draft, no frame owed.
  for (const nudge of [1e-13, -1e-13, 1e-13]) {
    camera.matrixWorld.elements[12] += nudge;
    assert.equal(draw(), 1, "a rounding is no move");
  }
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
  assert.deepEqual(buildFieldScene(THREE, payload({ bounds: [-4, -3, 0, 4, 3, 0] })).bounds, { min: [-4, -3, 0], max: [4, 3, 0] }, "a flat plate");
  for (const bounds of [null, undefined, [1, 2, 3], [0, 0, 0, -1, 1, 1], [0, 0, 0, 1, 1, Number.NaN], [0, 0, 0, 0, 0, 0]]) {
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
  assert.match(drawn(scene).userData.depthMaterial.fragmentShader, /uniform int uFieldHidden;\nbool gsl_isShapeVisible\(uint shapeIndex\) \{\n  return shapeIndex > 30u/);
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

test("a field is three's physical material over the marched surface: every replacement is held to the three installed", () => {
  const scene = buildFieldScene(THREE, payload({ code: "// the library" }));
  const material = drawn(scene).material;
  assert.equal(material.isMeshPhysicalMaterial, true);
  assert.equal(material.uniformsGroups.length, 1);
  // Three's own program, as it compiles it, with the triangle's surface replaced by the field's. A three that moves
  // a chunk a replacement names is refused by that chunk, and fails here first.
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.physical.vertexShader, fragmentShader: THREE.ShaderLib.physical.fragmentShader };
  material.onBeforeCompile(shader, null);
  assert.ok(shader.fragmentShader.startsWith("precision highp sampler3D;\n#define FIELD_CAPS\n// the library"));
  assert.match(shader.fragmentShader, /fieldSurface\(fieldPoint, fieldNormal, fieldDirection, fieldShape\);/);
  assert.match(shader.fragmentShader, /vec3 normal = fieldNormal;/);
  assert.match(shader.fragmentShader, /vec3 fieldColor = fieldSection \? uCapColor : uSurface\[fieldShape % 32\];/);
  assert.match(shader.fragmentShader, /vec4 diffuseColor = vec4\( fieldColor, opacity \);/);
  // A library with no colours or materials of its own is drawn without them.
  assert.doesNotMatch(shader.fragmentShader, /#define FIELD_OWN_(COLOR|MATERIAL)/);
  assert.doesNotMatch(shader.fragmentShader, /#include <(clipping_planes_fragment|normal_fragment_begin)>/);
  assert.doesNotMatch(shader.fragmentShader, /varying vec3 vViewPosition;/);
  assert.match(shader.vertexShader, /gl_Position = vec4\( position\.xy, 0\.0, 1\.0 \);/);
  assert.equal(shader.uniforms.uSurface, material.uniforms.uSurface);
  assert.throws(() => material.onBeforeCompile({ uniforms: {}, vertexShader: "void main() {}", fragmentShader: "" }, null),
    /this three's has no `#include <project_vertex>`/);
  // Two scenes of one field share one program (its Preview compiles nothing); another field's is its own.
  assert.equal(drawn(buildFieldScene(THREE, payload({ code: "// the library" }))).material.customProgramCacheKey(), material.customProgramCacheKey());
  assert.notEqual(drawn(buildFieldScene(THREE, payload({ code: "// another" }))).material.customProgramCacheKey(), material.customProgramCacheKey());
});

test("a field draws the edges a mode asks for, found on its surface pixel by pixel, in the mode's ink", () => {
  const scene = buildFieldScene(THREE, payload({ code: "// the library" }));
  const material = drawn(scene).material;
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.physical.vertexShader, fragmentShader: THREE.ShaderLib.physical.fragmentShader };
  material.onBeforeCompile(shader, null);
  // Each pixel's ink, from the field under its neighbours' rays, mixed in before three writes the colour; opaque under X-ray.
  assert.match(shader.fragmentShader, /float fieldInk = uEdges > 0\.5 \? fieldEdge\(fieldPoint, fieldNormal\) : 0\.0;/);
  assert.match(shader.fragmentShader, /fieldRay\(gl_FragCoord\.xy \+ step, origin, direction, pixelScale\);/);
  assert.match(shader.fragmentShader, /outgoingLight = mix\( outgoingLight, uEdgeColor, fieldInk \);\n\tdiffuseColor\.a = mix\( diffuseColor\.a, 1\.0, fieldInk \);\n\t#include <opaque_fragment>/);
  // On a cut, only the rim, where the plane leaves the solid.
  assert.match(shader.fragmentShader, /most = max\(most, fieldCut \? apart : abs\(apart - own\)\);/);
  assert.equal(shader.uniforms.uEdges, material.uniforms.uEdges);
  // None until a mode asks; then the mode's own, or the viewer's ink where it names none.
  assert.deepEqual(scene.edgeLook(), { enabled: false, color: "#253443" });
  scene.setEdgeLook({ enabled: true, visibility: "visible", color: "#c9d3de" });
  assert.deepEqual([scene.edgeLook(), material.uniforms.uEdges.value], [{ enabled: true, color: "#c9d3de" }, 1]);
  scene.setEdgeLook({ enabled: false, color: "#c9d3de" });
  assert.equal(scene.edgeLook().enabled, false);
  scene.setEdgeLook({ visibility: "all" });
  assert.deepEqual(scene.edgeLook(), { enabled: true, color: "#253443" });
  // Preview's sibling draws none, whatever its editor draws.
  assert.equal(scene.createSibling().edgeLook().enabled, false);
});

test("a field wears the host's look: its fill, its finish, Flat, X-ray's opacity and a surface model", () => {
  const scene = buildFieldScene(THREE, payload({ bodies: [{ index: 1, name: "a" }, { index: 2, name: "b" }] }));
  const material = drawn(scene).material;
  const colours = () => material.uniforms.uSurface.value.slice(1, 3).map(colour => colour.toArray().map(value => Math.round(value * 1000) / 1000));
  const told = colours();
  assert.notDeepEqual(told[0], told[1], "as built, the bodies are told apart");
  const look = { materialSettings: { roughness: 0.4, metalness: 0.1, specularIntensity: 0.5, envMapIntensity: 1, emissiveIntensity: 0.05,
    fillColor: "#808080" }, surface: { style: "shaded", opacity: 1 }, scheme: "light" };
  scene.setSurfaceLook(look);
  assert.deepEqual([material.roughness, material.metalness, material.specularIntensity, material.transparent, material.depthWrite],
    [0.4, 0.1, 0.5, false, true]);
  assert.equal(material.uniforms.uLift.value, 0.05);
  // Its own colours (Source: Original), shaped by the look as a mesh part's are: the first neutral, the rest told apart.
  assert.notDeepEqual(colours()[0], colours()[1], "under a look that leaves colours alone, the bodies keep their own");
  assert.deepEqual(material.uniforms.uOwnColors.value, 1);
  // A single colour: every body wears the one fill, as a mesh file's bodies do.
  scene.setSurfaceLook({ ...look, materialSettings: { ...look.materialSettings, overrideSourceColors: true } });
  const [first, second] = colours();
  assert.deepEqual(first, second);
  assert.deepEqual([material.uniforms.uOwnColors.value, material.uniforms.uOwnFinish.value], [0, 0]);
  // Parts: each its own of the palette.
  scene.setSurfaceLook({ ...look, materialSettings: { ...look.materialSettings, overrideSourceColors: true, cycleColors: true, fillColors: ["#d08040", "#4080d0"] } });
  assert.notDeepEqual(colours()[0], colours()[1]);
  // X-ray's opacity: drawn see-through, writing no depth; Flat: colour without shading.
  scene.setSurfaceLook({ ...look, surface: { style: "flat", opacity: 0.3 } });
  assert.deepEqual([material.opacity, material.transparent, material.depthWrite, material.uniforms.uFlat.value], [0.3, true, false, 1]);
  const plain = material.customProgramCacheKey();
  scene.setSurfaceLook({ ...look, brdf: "occt" });
  assert.notEqual(material.customProgramCacheKey(), plain);
  scene.setSurfaceLook(null);
  assert.deepEqual([material.opacity, material.transparent, colours()], [1, false, told]);
});

test("a body wears its own colour and material where the library writes them, asked at the point it is drawn", () => {
  const entry = { march: "gsl_march", field: "gsl_field", color: "cad_bodyColor", material: "cad_bodyMaterial" };
  const scene = buildFieldScene(THREE, payload({ code: "// the library", entry, bodies: [{ index: 1, name: "warm" }, { index: 2, name: "cool" }] }));
  const material = drawn(scene).material;
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.physical.vertexShader, fragmentShader: THREE.ShaderLib.physical.fragmentShader };
  material.onBeforeCompile(shader, null);
  assert.ok(shader.fragmentShader.startsWith("precision highp sampler3D;\n#define FIELD_CAPS\n#define FIELD_OWN_COLOR\n#define FIELD_OWN_MATERIAL\n// the library"));
  // The colour at the hit, in sRGB with alpha 0 for none, decoded to linear; shaped and pulled toward a selection.
  assert.match(shader.fragmentShader, /vec4 fieldOwn = cad_bodyColor\(fieldPoint, uint\(fieldShape\)\);\n\s+if \(fieldOwn\.a > 0\.0\) \{\n\s+vec3 fieldWorn = fieldLinear\(fieldOwn\.rgb\);/);
  assert.match(shader.fragmentShader, /fieldColor = mix\(fieldWorn, fieldLit\.rgb, fieldLit\.a\);/);
  // The finish where authored (present), worn into three's own roughness, metalness and glow.
  assert.match(shader.fragmentShader, /gsl_material fieldMaterial = cad_bodyMaterial\(fieldPoint, uint\(fieldShape\)\);\n\s+fieldFinish = !fieldSection && uOwnFinish > 0\.5 && fieldMaterial\.present > 0\.5;/);
  assert.match(shader.fragmentShader, /#include <roughnessmap_fragment>\n#ifdef FIELD_OWN_MATERIAL\n\tif \( fieldFinish \) roughnessFactor = clamp\( fieldMaterial\.surface\.x, 0\.045, 1\.0 \);/);
  assert.match(shader.fragmentShader, /#include <metalnessmap_fragment>\n#ifdef FIELD_OWN_MATERIAL\n\tif \( fieldFinish \) metalnessFactor = clamp\( fieldMaterial\.surface\.y, 0\.0, 1\.0 \);/);
  assert.match(shader.fragmentShader, /totalEmissiveRadiance \+= fieldLinear\( fieldMaterial\.emissive\.rgb \) \* fieldMaterial\.emissive\.w;/);
  // What the library writes is its own program: the same code without them compiles another.
  const plain = buildFieldScene(THREE, payload({ code: "// the library" }));
  assert.notEqual(drawn(plain).material.customProgramCacheKey(), material.customProgramCacheKey());
  const { uniforms } = material;
  const own = () => [uniforms.uOwnColors.value, uniforms.uOwnRaw.value, uniforms.uOwnFinish.value];
  // As built and in an authored look (Preview): as written. Under the viewer's look: shaped by it, its finish kept.
  assert.deepEqual(own(), [1, 1, 1]);
  const look = { materialSettings: { saturation: 1.2, contrast: 1.1, brightness: 1.05, tintStrength: 0.25, defaultColor: "#ff0000", tintMode: "blend" },
    surface: { style: "shaded", opacity: 1 }, colorPower: 1.1 };
  scene.setSurfaceLook({ ...look, authored: true });
  assert.deepEqual(own(), [1, 1, 1]);
  scene.setSurfaceLook(look);
  assert.deepEqual(own(), [1, 0, 1]);
  assert.deepEqual(uniforms.uGrade.value.toArray(), [1.2, 1.1, 1.05, 1.1]);
  assert.deepEqual([uniforms.uTint.value.toArray(), uniforms.uTintBlend.value], [[1, 0, 0, 0.25], 1]);
  // X-ray's opacity keeps no finish but the look's, as a mesh's; Parts (and a single colour) fill every body.
  scene.setSurfaceLook({ ...look, surface: { style: "shaded", opacity: 0.22 } });
  assert.deepEqual(own(), [1, 0, 0]);
  scene.setSurfaceLook({ ...look, materialSettings: { ...look.materialSettings, overrideSourceColors: true, cycleColors: true } });
  assert.deepEqual(own(), [0, 0, 0]);
  // A selected body's own colour takes the selection's pull, as its fill does.
  scene.setSurfaceLook(null);
  scene.setHighlight({ selected: ["warm"] });
  const [pull, still] = uniforms.uBodyLit.value.slice(1, 3);
  assert.ok(pull.w > 0 && still.w === 0);
});

test("a field's Detail is what each ray asks of gsl's march: everything, or what a pixel can show, at fewer steps", () => {
  const scene = buildFieldScene(THREE, payload({ code: "// the library" }));
  const { uniforms } = drawn(scene).material;
  const asked = () => [scene.detail(), uniforms.uDetail.value.toArray(), uniforms.uDetailSteps.value];
  // Full until told: gsl's vec4(0), nothing let go.
  assert.deepEqual(asked(), ["full", [0, 0, 0, 0], 1]);
  const shader = { uniforms: {}, vertexShader: THREE.ShaderLib.physical.vertexShader, fragmentShader: THREE.ShaderLib.physical.fragmentShader };
  drawn(scene).material.onBeforeCompile(shader, null);
  assert.match(shader.fragmentShader, /gsl_march\(origin, direction, tEntry, tExit, pixelScale, uOrthographic, stepScale \* uDetailSteps, uDetail\);/);
  // Balanced: gsl's own viewer's rungs (displacement, textures, the `.simple` stand-in, vanishing), in pixels.
  scene.setDetail("balanced");
  assert.deepEqual(asked(), ["balanced", [128, 16, 32, 4], 1]);
  scene.setDetail("fast");
  assert.deepEqual(asked(), ["fast", [...FIELD_DETAILS.fast.rungs], 0.75]);
  // Preview's sibling asks as its editor does; a word it does not know is Full.
  assert.equal(scene.createSibling().detail(), "fast");
  scene.setDetail("most");
  assert.deepEqual(asked(), ["full", [0, 0, 0, 0], 1]);
});

// Omega's shader is drawn as it is written or not at all: a GPU that allows less than the field needs, or that cannot
// link the program, is said to once, to whoever listens, and the field is never drawn around it.
test("a GPU that falls short of the field, or cannot link its shader, is said to once, to whoever listens", () => {
  const limits = { MAX_3D_TEXTURE_SIZE: 256, MAX_UNIFORM_BLOCK_SIZE: 16384, MAX_TEXTURE_IMAGE_UNITS: 16 };
  const gl = (overrides = {}, lost = false) => {
    const now = { ...limits, ...overrides };
    return { ...Object.fromEntries(Object.keys(now).map(name => [name, name])), getParameter: name => now[name], isContextLost: () => lost };
  };
  const texture = { name: "t", uniform: "u_t", size: [512, 64, 64], format: "r16float", filter: "linear" };
  assert.equal(fieldShortfall(gl(), payload({ blockBytes: 16 })), null);
  assert.deepEqual(fieldShortfall(gl(), payload({ textures: [texture] })), { limit: "MAX_3D_TEXTURE_SIZE", needs: 512, has: 256 });
  assert.deepEqual(fieldShortfall(gl({ MAX_UNIFORM_BLOCK_SIZE: 8 }), payload({ blockBytes: 16 })), { limit: "MAX_UNIFORM_BLOCK_SIZE", needs: 16, has: 8 });

  const viewport = target => target.set(0, 0, 10, 10);
  const short = buildFieldScene(THREE, payload({ textures: [texture] }), { t: new Uint16Array(512 * 64 * 64).buffer });
  const heard = [];
  short.setFailureListener(failure => heard.push(failure));
  const renderer = { getContext: () => gl(), getCurrentViewport: viewport };
  drawn(short).onBeforeRender(renderer, null, new THREE.PerspectiveCamera());
  drawn(short).onBeforeRender(renderer, null, new THREE.PerspectiveCamera());
  assert.deepEqual(heard, [{ kind: "unsupported", detail: "MAX_3D_TEXTURE_SIZE is 256; the field needs 512." }]);
  // A listener that comes later hears it at once; a lost context says nothing of its limits.
  const late = [];
  short.setFailureListener(failure => late.push(failure.kind));
  assert.deepEqual(late, ["unsupported"]);
  const lost = buildFieldScene(THREE, payload({ textures: [texture] }), { t: new Uint16Array(512 * 64 * 64).buffer });
  lost.setFailureListener(failure => late.push(failure.kind));
  drawn(lost).onBeforeRender({ getContext: () => gl({}, true), getCurrentViewport: viewport }, null, new THREE.PerspectiveCamera());
  assert.deepEqual(late, ["unsupported"]);

  // A program the driver could not link, as three keeps what it said of it.
  const linked = buildFieldScene(THREE, payload());
  const failed = [];
  linked.setFailureListener(failure => failed.push(failure));
  const program = runnable => ({ diagnostics: { runnable, programLog: "", vertexShader: { log: "" }, fragmentShader: { log: runnable ? "" : "ERROR: 0:12: 'gsl_march' : no matching overloaded function" } } });
  const drawnWith = currentProgram => ({ properties: { get: () => ({ currentProgram }) } });
  drawn(linked).onAfterRender(drawnWith(program(true)), null, null, null, drawn(linked).material);
  drawn(linked).onAfterRender(drawnWith(undefined), null, null, null, drawn(linked).material);
  assert.deepEqual(failed, []);
  drawn(linked).onAfterRender(drawnWith(program(false)), null, null, null, drawn(linked).material);
  drawn(linked).onAfterRender(drawnWith(program(false)), null, null, null, drawn(linked).material);
  assert.deepEqual(failed, [{ kind: "shader", detail: "ERROR: 0:12: 'gsl_march' : no matching overloaded function" }]);
  for (const scene of [short, lost, linked]) scene.dispose();
});
