// A field's scene: an implicit model drawn by marching it, with no mesh.
//
// The engine answers what the page marches a GSL model with (`GET
// /api/v1/documents/gsl/<id>/field`): a GLSL ES 3.00 library that defines
// `gsl_march` (the first surface along a ray, written by omega's gsl), one
// std140 uniform block carrying time and the model's sliders with the byte
// each sits at, the textures the field reads, and the box to march. This
// builds the kit scene of it (`viewer/sceneContract.js`): one triangle that
// covers the view, whose fragment shader casts a ray for its pixel through the
// camera three draws with, marches the field along it, shades what it meets
// and writes that point's depth, so the field stands among the stage's own
// objects (grid, ground, ink) as any opaque surface does.
//
// Nothing here knows GSL: the library is taken as it is, and a slider is a
// number written into the block.
//
// A field is lit as a mesh is: its material is three's physical one, whose fragment is given the
// marched point, normal and body in place of a triangle's, so the stage's lights, its environment,
// its tone curve and the surface look the host resolves (`setSurfaceLook`: its finish, its fills,
// Flat, X-ray's opacity, a surface model) reach it as they reach a mesh, and Preview's studio too.
// The edges a display mode draws are found on the field itself (`fieldEdge`, `setEdgeLook`).

import { resolveColorGrading } from "../../common/colorGrading.js";
import { PART_HOVER_HIGHLIGHT_BLEND, PART_SELECTED_HIGHLIGHT_BLEND } from "../viewer/partHighlight.js";
import { FIELD_SCENE_UNITS } from "../viewer/sceneUnits.js";
import { SECTION_CAP_COLOR } from "../viewer/sectionCaps.js";
import { SURFACE_BRDFS } from "../viewer/surfaceBrdf.js";
import { createSafeColor } from "../viewer/stageTheme.js";
import { resolveMaterialFillBaseColor, shapeSourceColor } from "../viewer/surfaceMaterials.js";
import { selectionColorsFor } from "../viewportTheme.js";
import { createFieldQuality } from "./fieldQuality.js";

export const FIELD_SCHEMA_VERSION = 1;

// The ink of an edge a mode asks for without a colour: the viewer's own (`common/viewSettings.js`).
const EDGE_INK = "#253443";

// The block's members by their WGSL type: how many floats, as three holds them.
const COMPONENTS = { "f32": 1, "vec2<f32>": 2, "vec3<f32>": 3, "vec4<f32>": 4 };

const VERTEX = "void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }";

// The fragment's own half, after the library: the ray of this pixel in the
// scene's frame, the march, a plain shading of the hit by its gradient, and
// its depth. A perspective ray is measured from the eye, an orthographic one
// from its own point on the near plane; `pixelScale` is the size of a pixel a
// unit from the eye (of every pixel, orthographic), which the march's
// tolerances follow.
// A section's planes, for a field: what stands behind one (its negative side) is cut away. A ray is
// kept to the part of it in front of every plane, and where it enters through a plane into the solid
// (the field below zero there) the cut itself is what it meets: `cap` is that plane's normal, else zero.
// The planes are given in the field's own frame (`writeFieldClip`). A library without `gsl_field`
// (an older gsl's) is cut and not capped.
export const FIELD_CLIP_PLANES = 4;
// How many bodies have a colour of their own, by their index: one past it shares the colour of the one 32 before it.
export const FIELD_SURFACE_SLOTS = 32;

/**
 * A field's **Detail** (the Display card's, and Preview's): how much of the model each ray asks for. `rungs`, in pixels on
 * screen, are where gsl's march lets a feature go (`gsl_march`'s `detail`): a displacement narrower than x, a texture
 * finer than y, a body smaller than z (drawn as its `.simple` stand-in, where it has one) and a body smaller than w (left
 * out); 0 keeps it. `steps` scales the march's step budget, under the draft's own (`fieldQuality.js`). Full asks for
 * everything; Balanced lets go what a pixel cannot show, at the rungs gsl's own viewer uses; Fast lets go twice as much
 * and takes fewer steps.
 */
export const FIELD_DETAILS = Object.freeze({
  full: Object.freeze({ rungs: Object.freeze([0, 0, 0, 0]), steps: 1 }),
  balanced: Object.freeze({ rungs: Object.freeze([128, 16, 32, 4]), steps: 1 }),
  fast: Object.freeze({ rungs: Object.freeze([256, 32, 64, 8]), steps: 0.75 })
});
export const FIELD_DETAIL_DEFAULT = "full";
export const FIELD_CLIP_GLSL = `
uniform vec4 uClip[${FIELD_CLIP_PLANES}];
uniform int uClipCount;
bool fieldClipped(vec3 origin, vec3 direction, inout float tEntry, inout float tExit, out vec3 cap) {
  cap = vec3(0.0);
  for (int i = 0; i < ${FIELD_CLIP_PLANES}; i++) {
    if (i >= uClipCount) { break; }
    float side = dot(uClip[i].xyz, origin) + uClip[i].w;
    float along = dot(uClip[i].xyz, direction);
    if (abs(along) < 1e-9) { if (side < 0.0) { return true; } continue; }
    float t = -side / along;
    if (along > 0.0) { if (t > tEntry) { tEntry = t; cap = uClip[i].xyz; } } else { tExit = min(tExit, t); }
  }
  return uClipCount > 0 && tExit <= tEntry;
}
`;

/** The uniforms `FIELD_CLIP_GLSL` reads, none cutting. */
export function fieldClipUniforms(THREE) {
  return { uClip: { value: Array.from({ length: FIELD_CLIP_PLANES }, () => new THREE.Vector4()) }, uClipCount: { value: 0 } };
}

/** Write `planes` (three's, the scene's coordinates) into a field's clip uniforms, in the frame `toLocal` takes the scene to. */
export function writeFieldClip(THREE, uniforms, planes, toLocal) {
  const given = (planes || []).slice(0, FIELD_CLIP_PLANES);
  const normalMatrix = new THREE.Matrix3().getNormalMatrix(toLocal);
  given.forEach((plane, at) => {
    const local = plane.clone().applyMatrix4(toLocal, normalMatrix);
    uniforms.uClip.value[at].set(local.normal.x, local.normal.y, local.normal.z, local.constant);
  });
  uniforms.uClipCount.value = given.length;
}

// What a ray meets, in the field's frame: within the box marched and in front of every clip plane, the
// first surface, or the cut itself where the ray enters the solid through a plane. False where it meets
// none. Each pixel's ray asks it (`SURFACE`), and so does one ray a pick asks of (`PICK_FRAGMENT`).
const CAST = `
uniform vec3 uBoxMin;
uniform vec3 uBoxMax;
uniform float uOrthographic;
uniform vec4 uDetail;
uniform float uDetailSteps;
bool fieldCut = false;

bool fieldCast(vec3 origin, vec3 direction, float pixelScale, float stepScale, out float t, out vec3 normal, out int shape) {
  vec3 a = (uBoxMin - origin) / direction;
  vec3 b = (uBoxMax - origin) / direction;
  vec3 lower = min(a, b);
  vec3 upper = max(a, b);
  float tEntry = max(max(lower.x, lower.y), lower.z);
  float tExit = min(min(upper.x, upper.y), upper.z);
  vec3 cap;
  shape = -1;
  t = 0.0;
  normal = vec3(0.0);
  if (fieldClipped(origin, direction, tEntry, tExit, cap)) { return false; }
#ifdef FIELD_CAPS
  if (cap != vec3(0.0)) {
    // The cut through the solid: the plane itself, facing what was cut away, in its body's colour.
    gsl_shape cut = gsl_field(origin + direction * tEntry);
    if (cut.distance_ < 0.0) { t = tEntry; normal = -cap; shape = int(cut.shapeIndex); fieldCut = true; return true; }
  }
#endif
  gsl_hit hit = gsl_march(origin, direction, tEntry, tExit, pixelScale, uOrthographic, stepScale * uDetailSteps, uDetail);
  if (!hit.hit) { return false; }
  t = hit.t;
  normal = normalize(hit.gradient);
  shape = int(hit.shapeIndex);
  return true;
}
`;

// The surface this pixel's ray meets, in the scene's frame: where, its normal, the ray's direction
// and its body. A pixel whose ray meets none is discarded; one that meets it writes its depth.
// `fieldRay`: the ray through a point of the view, in pixels. `fieldPixel`: the size of a pixel where
// the ray met the surface, and `fieldCut` whether it met the cut Clip caps (what `fieldEdge` reads).
const SURFACE = `
uniform mat4 uProjectionInverse;
uniform mat4 uCameraToScene;
uniform mat4 uSceneToClip;
uniform vec4 uViewport;
uniform float uStepScale;
uniform vec3 uSurface[${FIELD_SURFACE_SLOTS}];
float fieldPixel = 0.0;

void fieldRay(vec2 pixel, out vec3 origin, out vec3 direction, out float pixelScale) {
  vec2 ndc = (pixel - uViewport.xy) / uViewport.zw * 2.0 - 1.0;
  vec4 nearView = uProjectionInverse * vec4(ndc, -1.0, 1.0);
  vec4 farView = uProjectionInverse * vec4(ndc, 1.0, 1.0);
  vec3 nearPoint = (uCameraToScene * vec4(nearView.xyz / nearView.w, 1.0)).xyz;
  vec3 farPoint = (uCameraToScene * vec4(farView.xyz / farView.w, 1.0)).xyz;
  vec3 eye = (uCameraToScene * vec4(0.0, 0.0, 0.0, 1.0)).xyz;
  direction = normalize(farPoint - nearPoint);
  origin = mix(eye, nearPoint, uOrthographic);
  pixelScale = 2.0 * abs(uProjectionInverse[1][1]) / uViewport.w;
}

void fieldSurface(out vec3 point, out vec3 normal, out vec3 direction, out int shape) {
  vec3 origin;
  float pixelScale;
  fieldRay(gl_FragCoord.xy, origin, direction, pixelScale);
  float t;
  if (!fieldCast(origin, direction, pixelScale, uStepScale, t, normal, shape)) { discard; }
  point = origin + direction * t;
  fieldPixel = pixelScale * mix(max(t, 1.0), 1.0, uOrthographic);
  vec4 clip = uSceneToClip * vec4(point, 1.0);
  gl_FragDepth = clamp(clip.z / clip.w * 0.5 + 0.5, 0.0, 1.0);
}
`;

// The field's depth along the view, for what reads the view's surfaces as depth (Annotate's ink, which
// lies on what is drawn): `userData.ownDepthMaterial`, drawn in place of the depth shader a mesh takes.
const DEPTH_FRAGMENT = `
uniform mat4 uSceneToView;

void main() {
  vec3 point;
  vec3 normal;
  vec3 direction;
  int shape;
  fieldSurface(point, normal, direction, shape);
  gl_FragColor = vec4(-(uSceneToView * vec4(point, 1.0)).z, 0.0, 0.0, 1.0);
}
`;

// One ray, cast for a pick: two texels, the first where along the ray it met the field (t, its body,
// 1 for a hit), the second the surface's normal there, both in the field's frame. Marched at full
// steps, at the tolerance of a pixel of the view last drawn.
const PICK_FRAGMENT = `
uniform vec3 uRayOrigin;
uniform vec3 uRayDirection;
uniform float uRayPixelScale;

void main() {
  float t;
  vec3 normal;
  int shape;
  if (!fieldCast(uRayOrigin, uRayDirection, uRayPixelScale, 1.0, t, normal, shape)) { gl_FragColor = vec4(0.0); return; }
  gl_FragColor = gl_FragCoord.x < 1.0 ? vec4(t, float(shape), 1.0, 0.0) : vec4(normal, 1.0);
}
`;

// The edges a mode draws, found where each pixel's surface is: its outline, where it turns from the view, and its
// creases, where the field folds (a box's edges, where two bodies meet). A field has no edges to draw as a mesh has
// its CAD edges; this finds them in the field itself, each pixel apart. The rays of the pixels around this one meet
// the plane its surface is tangent to: where the surface holds to that plane under them, the field is near nothing
// there (a face, flat or round), and where it does not (the face ends, folds, or turns away) the field is far from
// it, or a neighbour's ray never meets the plane in front: an edge. On a cut (Clip's cap) only its rim is one, where
// the plane leaves the solid. Five more evaluations of the field a pixel, none of a march; what lies behind the
// first surface is never seen, so X-ray draws the edges of that surface only.
const EDGE = `
float fieldEdge(vec3 point, vec3 normal) {
  float reach = 1.5;
  float most = 0.0;
  // The march stops short of the surface by up to half a pixel: the plane is held at the field's value here (a
  // cut's plane at none: the rim is where it leaves the solid).
  float own = gsl_field(point).distance_;
  for (int k = 0; k < 4; k++) {
    vec2 step = k == 0 ? vec2(reach, 0.0) : k == 1 ? vec2(-reach, 0.0) : k == 2 ? vec2(0.0, reach) : vec2(0.0, -reach);
    vec3 origin;
    vec3 direction;
    float pixelScale;
    fieldRay(gl_FragCoord.xy + step, origin, direction, pixelScale);
    float facing = dot(direction, normal);
    float along = facing < -1e-4 ? dot(point - origin, normal) / facing : -1.0;
    if (along <= 0.0) { return 1.0; }
    float apart = gsl_field(origin + direction * along).distance_;
    most = max(most, fieldCut ? apart : abs(apart - own));
  }
  float size = reach * fieldPixel;
  return smoothstep(0.2 * size, 0.4 * size, most);
}
`;

// A body's own colour and material, where gsl wrote them (`entry.color`, `entry.material`: `cad_bodyColor`,
// `cad_bodyMaterial`, asked at the point, so a colour may vary over a body). A colour is sRGB (alpha 0: none of its
// own), worn as a mesh part's source colour is (`viewer/surfaceLook.js`): as written in an authored look (Preview),
// else tinted and graded by the look's settings as `shapeSourceColor` does (tint, then saturation in HSL, contrast and
// brightness), raised to the look's colour power unless its finish is worn, the look's fill in its place when the look
// paints every part (`uOwnColors` 0), and pulled toward the selection's colour as its body is (`uBodyLit`: the colour
// and blend). A material's finish (roughness, metalness, glow) is worn where a mesh's authored finish is kept
// (`uOwnFinish`); its ior, transmission, absorption and displacement are not drawn.
const OWN = `
vec3 fieldLinear(vec3 srgb) {
  vec3 c = clamp(srgb, 0.0, 1.0);
  return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}
vec3 fieldGraded(vec3 color) {
  vec3 c = uTintBlend > 0.5 ? mix(color, uTint.rgb, uTint.w) : mix(color, color * uTint.rgb, uTint.w);
  // HSL's saturation scaled at its hue and lightness: each channel's distance from the lightness, scaled.
  float high = max(max(c.r, c.g), c.b), low = min(min(c.r, c.g), c.b);
  float light = (high + low) * 0.5, span = 1.0 - abs(2.0 * light - 1.0);
  if (high > low && span > 0.0) {
    float saturation = (high - low) / span;
    c = vec3(light) + (c - vec3(light)) * (min(saturation * uGrade.x, 1.0) / saturation);
  }
  return clamp(((c - 0.5) * uGrade.y + 0.5) * uGrade.z, 0.0, 1.0);
}
`;

// The field lit as a mesh is: three's physical program, its triangle's position, normal and colour
// replaced by the marched surface's. Each pair is one replacement of three's own text, written against
// three r187's `meshphysical` chunks: a three whose program has not the text a replacement names is
// refused by that text (`rewritten`), and `fieldScene.test.js` holds every replacement to the three
// installed, so a three that moves a chunk fails there, by name, never as a blank view.
const LIT_UNIFORMS = `
uniform mat4 uSceneToView;
uniform float uLift;
uniform float uFlat;
uniform float uEdges;
uniform vec3 uEdgeColor;
uniform float uCapSection;
uniform vec3 uCapColor;
uniform float uOwnColors;
uniform float uOwnRaw;
uniform float uOwnFinish;
uniform vec4 uGrade;
uniform vec4 uTint;
uniform float uTintBlend;
uniform vec4 uBodyLit[${FIELD_SURFACE_SLOTS}];
${EDGE}${OWN}`;
export const FIELD_LIT_FRAGMENT = Object.freeze([
  // The view position is the marched point's, not a varying of the triangle that covers the view.
  ["varying vec3 vViewPosition;", "vec3 vViewPosition;"],
  ["void main() {", `void main() {
  vec3 fieldPoint;
  vec3 fieldNormal;
  vec3 fieldDirection;
  int fieldShape;
  fieldSurface(fieldPoint, fieldNormal, fieldDirection, fieldShape);
  float fieldInk = uEdges > 0.5 ? fieldEdge(fieldPoint, fieldNormal) : 0.0;
  bool fieldSection = fieldCut && uCapSection > 0.5;
  vec3 fieldColor = fieldSection ? uCapColor : uSurface[fieldShape % ${FIELD_SURFACE_SLOTS}];
  bool fieldFinish = false;
#ifdef FIELD_OWN_MATERIAL
  gsl_material fieldMaterial = cad_bodyMaterial(fieldPoint, uint(fieldShape));
  fieldFinish = !fieldSection && uOwnFinish > 0.5 && fieldMaterial.present > 0.5;
#endif
#ifdef FIELD_OWN_COLOR
  if (!fieldSection && uOwnColors > 0.5) {
    vec4 fieldOwn = cad_bodyColor(fieldPoint, uint(fieldShape));
    if (fieldOwn.a > 0.0) {
      vec3 fieldWorn = fieldLinear(fieldOwn.rgb);
      if (uOwnRaw < 0.5) fieldWorn = fieldGraded(fieldWorn);
      if (!fieldFinish) fieldWorn = pow(fieldWorn, vec3(uGrade.w));
      vec4 fieldLit = uBodyLit[fieldShape % ${FIELD_SURFACE_SLOTS}];
      fieldColor = mix(fieldWorn, fieldLit.rgb, fieldLit.a);
    }
  }
#endif
  vViewPosition = -(uSceneToView * vec4(fieldPoint, 1.0)).xyz;
  fieldNormal = normalize(mat3(uSceneToView) * fieldNormal);`],
  // Each body's colour (`fieldColor`: its fill, or its own; a cut, Clip's cap, in the one section colour unless Part
  // colours are on: then in its body's, as every surface is).
  ["vec4 diffuseColor = vec4( diffuse, opacity );", "vec4 diffuseColor = vec4( fieldColor, opacity );"],
  // A body's own finish, where it is worn.
  ["#include <roughnessmap_fragment>", "#include <roughnessmap_fragment>\n#ifdef FIELD_OWN_MATERIAL\n\tif ( fieldFinish ) roughnessFactor = clamp( fieldMaterial.surface.x, 0.045, 1.0 );\n#endif"],
  ["#include <metalnessmap_fragment>", "#include <metalnessmap_fragment>\n#ifdef FIELD_OWN_MATERIAL\n\tif ( fieldFinish ) metalnessFactor = clamp( fieldMaterial.surface.y, 0.0, 1.0 );\n#endif"],
  // A section cuts the field along its ray (`fieldClipped`), never the triangle.
  ["#include <clipping_planes_fragment>", ""],
  // The look's lift: a trace of the surface's own colour (`surfaceLook.js`).
  ["vec3 totalEmissiveRadiance = emissive;", `vec3 totalEmissiveRadiance = diffuseColor.rgb * uLift;
#ifdef FIELD_OWN_MATERIAL
	if ( fieldFinish ) totalEmissiveRadiance += fieldLinear( fieldMaterial.emissive.rgb ) * fieldMaterial.emissive.w;
#endif`],
  ["#include <normal_fragment_begin>", "float faceDirection = 1.0;\n\tvec3 normal = fieldNormal;\n\tvec3 nonPerturbedNormal = normal;"],
  // "Flat": colour without shading. An edge the mode draws (`fieldEdge`) in its ink, opaque through X-ray's surface.
  ["#include <opaque_fragment>", `if ( uFlat > 0.5 ) { outgoingLight = diffuseColor.rgb; }
	outgoingLight = mix( outgoingLight, uEdgeColor, fieldInk );
	diffuseColor.a = mix( diffuseColor.a, 1.0, fieldInk );
	#include <opaque_fragment>`]
]);
export const FIELD_LIT_VERTEX = Object.freeze([
  ["#include <project_vertex>", "vec4 mvPosition = vec4( transformed, 1.0 );\n\tgl_Position = vec4( position.xy, 0.0, 1.0 );"]
]);

function rewritten(text, replacements) {
  for (const [found, put] of replacements) {
    if (!text.includes(found)) throw new Error(`A field is drawn by three's physical program, and this three's has no \`${found}\`.`);
    text = text.replace(found, put);
  }
  return text;
}

// A short digest of a library's text: what a field's program is cached by, so a second scene of the same field (its
// Preview) compiles nothing.
function digest(text) {
  let hash = 0x811c9dc5;
  for (let at = 0; at < text.length; at += 1) hash = Math.imul(hash ^ text.charCodeAt(at), 0x01000193);
  return `${(hash >>> 0).toString(16)}:${text.length}`;
}

// The field's lit material: three's physical one over the field's own uniforms and block. `setModel`: the surface
// model its lighting is drawn by (`viewer/surfaceBrdf.js`'s), or three's own for none.
function litMaterial(THREE, uniforms, group, fragment) {
  const material = new THREE.MeshPhysicalMaterial({ name: "field", side: THREE.FrontSide, roughness: 1, metalness: 0 });
  const key = digest(fragment);
  let model = null;
  material.uniforms = uniforms;
  material.uniformsGroups = [group];
  material.onBeforeCompile = (shader, renderer) => {
    Object.assign(shader.uniforms, uniforms);
    shader.vertexShader = rewritten(shader.vertexShader, FIELD_LIT_VERTEX);
    shader.fragmentShader = `${fragment}\n${LIT_UNIFORMS}\n${rewritten(shader.fragmentShader, FIELD_LIT_FRAGMENT)}`;
    model?.onBeforeCompile(shader, renderer);
  };
  material.customProgramCacheKey = () => `field:${key}:${model ? model.customProgramCacheKey() : ""}`;
  return {
    material,
    setModel(next = null) {
      if (model === next) return;
      model = next;
      material.needsUpdate = true;
    }
  };
}

const clamp01 = (value, fallback = 0) => {
  const number = Number(value);
  return Number.isFinite(number) ? Math.min(Math.max(number, 0), 1) : fallback;
};

// Each body's colour, by its index (0 is no body): the first a neutral grey, as a part with no
// colour of its own is drawn, the rest told apart, six colours round.
const NEUTRAL = [0.72, 0.74, 0.77];
const TOLD_APART = [[0.86, 0.55, 0.33], [0.36, 0.60, 0.84], [0.48, 0.74, 0.47], [0.80, 0.48, 0.66], [0.83, 0.76, 0.40], [0.45, 0.72, 0.74]];
const SURFACES = Array.from({ length: FIELD_SURFACE_SLOTS }, (_, slot) => (slot < 2 ? NEUTRAL : TOLD_APART[(slot - 2) % TOLD_APART.length]));

// The hook gsl's union asks of each body it takes (`gsl_min`): a body it is told is not visible stands out of the
// field, so the march goes through where it was, and a pick and a cut with it. gsl writes one that answers true; a
// field's own reads the bodies left out (`uFieldHidden`, a bit a body, the first 30).
const VISIBLE_HOOK = /bool gsl_isShapeVisible\(uint shapeIndex\) \{\s*return true;\s*\}/;
const VISIBLE_BY_MASK = `uniform int uFieldHidden;
bool gsl_isShapeVisible(uint shapeIndex) {
  return shapeIndex > 30u || (uFieldHidden & (1 << int(shapeIndex))) == 0;
}`;
// A body's name is its id where a reference can carry it (a label, once in the file), else its index (`b2`).
const LABEL = /^[A-Za-z_][A-Za-z0-9_]*$/;

/** The bodies a model returns, `{ index, name, id }` each in the payload's order; one, the first, where it names none. */
function fieldBodies(given) {
  const listed = (Array.isArray(given) ? given : []).filter(body => Number.isInteger(body?.index) && body.index > 0)
    .map(body => ({ index: body.index, name: typeof body.name === "string" && body.name.trim() ? body.name.trim() : `Body ${body.index}` }));
  const bodies = listed.length ? listed : [{ index: 1, name: "Body 1" }];
  const counts = new Map();
  for (const { name } of bodies) counts.set(name, (counts.get(name) || 0) + 1);
  return bodies.map(body => ({ ...body,
    id: LABEL.test(body.name) && counts.get(body.name) === 1 && !/^b\d+$/.test(body.name) ? body.name : `b${body.index}` }));
}

function assertPayload(payload) {
  if (payload?.schema !== FIELD_SCHEMA_VERSION) {
    throw new Error(`The viewer received a field at schema ${JSON.stringify(payload?.schema)}, but this build of the app reads schema ${FIELD_SCHEMA_VERSION}.`);
  }
  if (payload.target !== "glsl-es300" || typeof payload.code !== "string" || payload.entry?.march !== "gsl_march") {
    throw new Error("The field is not a GLSL ES 3.00 library that defines gsl_march.");
  }
  if (!boxOf(payload.region)) {
    throw new Error("The field names no box to march.");
  }
}

// `[x0, y0, z0, x1, y1, z1]` as a box (`{ min, max }`), or null for anything else: a box turned inside out, or a
// point (no extent along any axis: nothing a view could frame; a flat plate has extent along two).
function boxOf(numbers) {
  if (!Array.isArray(numbers) || numbers.length !== 6 || !numbers.every(Number.isFinite)) return null;
  const [x0, y0, z0, x1, y1, z1] = numbers;
  if (x1 < x0 || y1 < y0 || z1 < z0 || (x1 === x0 && y1 === y0 && z1 === z0)) return null;
  return { min: [x0, y0, z0], max: [x1, y1, z1] };
}

function texture3d(THREE, described, bytes) {
  const [width, height, depth] = described.size;
  const half = described.format === "r16float";
  const data = half ? new Uint16Array(bytes) : new Uint8Array(bytes);
  if (data.length !== width * height * depth * (half ? 1 : 4)) {
    throw new Error(`The field's texture ${described.name} is ${data.byteLength} bytes, not the ${width} x ${height} x ${depth} of ${described.format} it is described as.`);
  }
  const texture = new THREE.Data3DTexture(data, width, height, depth);
  texture.format = half ? THREE.RedFormat : THREE.RGBAFormat;
  texture.type = half ? THREE.HalfFloatType : THREE.UnsignedByteType;
  texture.minFilter = texture.magFilter = described.filter === "linear" ? THREE.LinearFilter : THREE.NearestFilter;
  texture.wrapS = texture.wrapT = texture.wrapR = THREE.ClampToEdgeWrapping;
  texture.unpackAlignment = 1;
  texture.needsUpdate = true;
  return texture;
}

/**
 * What this GPU allows less of than the field needs, or null: the size of a 3D texture the field reads, the bytes of its
 * block, how many textures a fragment shader may read. Omega's shader is drawn as it is written or not at all: a GPU
 * that falls short is said to, never drawn around.
 *
 * @param {WebGL2RenderingContext} gl
 * @param {object} payload  `GET .../field`'s answer.
 * @returns {{ limit: string, needs: number, has: number } | null}
 */
export function fieldShortfall(gl, payload) {
  const textures = payload.textures || [];
  const needs = [
    ["MAX_3D_TEXTURE_SIZE", Math.max(0, ...textures.flatMap(texture => texture.size || []))],
    ["MAX_UNIFORM_BLOCK_SIZE", Number(payload.blockBytes) || 0],
    ["MAX_TEXTURE_IMAGE_UNITS", textures.length]
  ];
  for (const [limit, need] of needs) {
    const has = Number(gl.getParameter(gl[limit]));
    if (need > 0 && Number.isFinite(has) && has > 0 && need > has) return { limit, needs: need, has };
  }
  return null;
}

/**
 * The kit scene of a field (`viewer/sceneContract.js`), from the engine's payload and the bytes of
 * each texture it names.
 *
 * @param {typeof import("three")} THREE
 * @param {object} payload  `GET .../field`'s answer.
 * @param {Record<string, ArrayBuffer>} [textures]  Each texture's raw texels, by its `name`.
 * @param {{ now?: () => number }} [options]  `now`: the clock the frames' cost is read by, in ms.
 * @returns {import("../viewer/sceneContract.js").KitScene & {
 *   parameters: { name: string, value: number, min: number, max: number, integer: boolean }[],
 *   parameterValue: (name: string) => number, setParameter: (name: string, value: number) => boolean,
 *   bodyCount: number }}
 */
export function buildFieldScene(THREE, payload, textures = {}, { now = () => globalThis.performance?.now?.() ?? Date.now() } = {}) {
  assertPayload(payload);
  const [x0, y0, z0, x1, y1, z1] = payload.region;

  // The block, its members in the order of their bytes: three lays a group out as std140 does,
  // which is how the payload's offsets were worked out, and each is checked against it below.
  const members = [
    ...(payload.uniforms || []).map((uniform) => ({ ...uniform, slider: null })),
    ...(payload.sliders || []).map((slider) => ({ name: slider.uniform, type: slider.type, offset: slider.offset, value: [slider.value], slider }))
  ].sort((first, second) => first.offset - second.offset);
  const group = new THREE.UniformsGroup();
  group.setName(payload.uniformBlock);
  const sliders = new Map();
  let expected = 0;
  for (const member of members) {
    const count = COMPONENTS[member.type];
    if (!count) throw new Error(`The field's uniform ${member.name} is a ${member.type}, which this viewer cannot bind.`);
    const align = count === 1 ? 4 : count === 2 ? 8 : 16;
    expected = Math.ceil(expected / align) * align;
    if (member.offset !== expected) {
      throw new Error(`The field's uniform ${member.name} is at byte ${member.offset}, where its block's layout puts it at ${expected}.`);
    }
    expected += count * 4;
    const values = member.value.map(Number);
    member.uniform = new THREE.Uniform(count === 1 ? values[0] : count === 2 ? new THREE.Vector2(...values)
      : count === 3 ? new THREE.Vector3(...values) : new THREE.Vector4(...values));
    group.add(member.uniform);
    if (member.slider) sliders.set(member.slider.name, member);
  }

  const uniforms = {
    uProjectionInverse: { value: new THREE.Matrix4() },
    uCameraToScene: { value: new THREE.Matrix4() },
    uSceneToClip: { value: new THREE.Matrix4() },
    uViewport: { value: new THREE.Vector4(0, 0, 1, 1) },
    uBoxMin: { value: new THREE.Vector3(x0, y0, z0) },
    uBoxMax: { value: new THREE.Vector3(x1, y1, z1) },
    uOrthographic: { value: 0 },
    uStepScale: { value: 1 },
    uDetail: { value: new THREE.Vector4(...FIELD_DETAILS[FIELD_DETAIL_DEFAULT].rungs) },
    uDetailSteps: { value: FIELD_DETAILS[FIELD_DETAIL_DEFAULT].steps },
    uSceneToView: { value: new THREE.Matrix4() },
    uRayOrigin: { value: new THREE.Vector3() },
    uRayDirection: { value: new THREE.Vector3(0, 0, -1) },
    uRayPixelScale: { value: 1e-3 },
    uLift: { value: 0 },
    uFlat: { value: 0 },
    uEdges: { value: 0 },
    uEdgeColor: { value: new THREE.Color(EDGE_INK) },
    uCapSection: { value: 1 },
    uCapColor: { value: new THREE.Color(SECTION_CAP_COLOR) },
    uOwnColors: { value: 1 },
    uOwnRaw: { value: 1 },
    uOwnFinish: { value: 1 },
    uGrade: { value: new THREE.Vector4(1, 1, 1, 1) },
    uTint: { value: new THREE.Vector4(1, 1, 1, 0) },
    uTintBlend: { value: 1 },
    uBodyLit: { value: Array.from({ length: FIELD_SURFACE_SLOTS }, () => new THREE.Vector4()) },
    uSurface: { value: SURFACES.map((rgb) => new THREE.Vector3(...rgb)) },
    uFieldHidden: { value: 0 },
    ...fieldClipUniforms(THREE)
  };
  let clipPlanes = [];
  // The model's clock, where its block carries one (`time`): seconds, 0 until something plays it.
  const clock = members.find(member => !member.slider && member.name === "time") || null;
  const made = [];
  for (const described of payload.textures || []) {
    const bytes = textures[described.name];
    if (!bytes) throw new Error(`The field reads the texture ${described.name}, which was not loaded.`);
    const texture = texture3d(THREE, described, bytes);
    made.push(texture);
    uniforms[described.uniform] = { value: texture };
  }

  // A body is left out of the field where gsl wrote the hook its union asks (`VISIBLE_HOOK`); one that did not can only
  // leave out the whole field.
  const hideable = VISIBLE_HOOK.test(payload.code);
  const code = hideable ? payload.code.replace(VISIBLE_HOOK, VISIBLE_BY_MASK) : payload.code;
  // What the library offers beyond the march: the field itself (a cut is capped by it), a body's own colour and material.
  const defines = [payload.entry?.field === "gsl_field" ? "FIELD_CAPS" : "", payload.entry?.color === "cad_bodyColor" ? "FIELD_OWN_COLOR" : "",
    payload.entry?.material === "cad_bodyMaterial" ? "FIELD_OWN_MATERIAL" : ""].filter(Boolean).map(name => `#define ${name}\n`).join("");
  const library = `precision highp sampler3D;\n${defines}${code}\n${FIELD_CLIP_GLSL}`;
  const dressed = litMaterial(THREE, uniforms, group, `${library}\n${CAST}\n${SURFACE}`);
  const material = dressed.material;
  // The same field drawn as its depth along the view, and one ray of it cast for a pick: the same
  // uniforms, the same block.
  const depthMaterial = new THREE.ShaderMaterial({
    name: "field depth", uniforms, uniformsGroups: [group], vertexShader: VERTEX,
    fragmentShader: `${library}\n${CAST}\n${SURFACE}\n${DEPTH_FRAGMENT}`, depthTest: true, depthWrite: true, toneMapped: false
  });
  const pickMaterial = new THREE.ShaderMaterial({
    name: "field pick", uniforms, uniformsGroups: [group], vertexShader: VERTEX,
    fragmentShader: `${library}\n${CAST}\n${PICK_FRAGMENT}`, depthTest: false, depthWrite: false, toneMapped: false
  });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  // What anything that measures the object should find is the box marched, never the triangle
  // that covers the view.
  geometry.boundingBox = new THREE.Box3(new THREE.Vector3(x0, y0, z0), new THREE.Vector3(x1, y1, z1));
  geometry.boundingSphere = geometry.boundingBox.getBoundingSphere(new THREE.Sphere());
  const mesh = new THREE.Mesh(geometry, material);
  mesh.name = "field";
  mesh.frustumCulled = false;
  mesh.castShadow = false;
  mesh.receiveShadow = false;
  // A ray meets the field where its march does (`pick`), never the triangle, which is the view, not a surface:
  // what casts rays into the scene (Annotate's ink, a zoom's pivot) finds the surface, its normal in the field's frame.
  mesh.raycast = (raycaster, intersects) => {
    const hit = cast(raycaster.ray);
    if (hit && hit.distance >= raycaster.near && hit.distance <= raycaster.far) {
      intersects.push({ distance: hit.distance, point: hit.point, object: mesh, face: { a: 0, b: 0, c: 0, normal: hit.normal, materialIndex: 0 } });
    }
  };
  mesh.userData.partId = "field";
  mesh.userData.depthMaterial = depthMaterial;
  // It caps its own cut (`FIELD_CAPS`): a section's stencil over the triangle would fill the whole view.
  mesh.userData.capsItself = true;
  const projection = new THREE.Matrix4();
  const sceneToWorldInverse = new THREE.Matrix4();
  const viewport = new THREE.Vector4();
  // The renderer that last drew the field, and the size of a pixel a unit from the eye on the screen it last
  // drew: what a pick casts with, at the tolerance the view was drawn at.
  let drawnBy = null;
  let pixelScale = 1e-3;
  // Why this GPU cannot draw the field, once it is known (`setFailureListener`): it falls short of what the field needs
  // (`fieldShortfall`), or the shader omega wrote does not compile or link on it. Each renderer is asked once.
  let failure = null;
  let onFailure = null;
  const fail = (reason) => {
    if (failure) return;
    failure = reason;
    onFailure?.(reason);
  };
  const asked = new WeakSet();
  mesh.onBeforeRender = (renderer, _scene, camera) => {
    if (!asked.has(renderer)) {
      asked.add(renderer);
      const gl = renderer.getContext?.();
      const short = gl && !gl.isContextLost() ? fieldShortfall(gl, payload) : null;
      if (short) fail({ kind: "unsupported", detail: `${short.limit} is ${short.has}; the field needs ${short.needs}.` });
    }
    // The camera three is drawing with now: the view's, a jittered one, a mirror's.
    sceneToWorldInverse.copy(mesh.matrixWorld).invert();
    uniforms.uProjectionInverse.value.copy(camera.projectionMatrixInverse);
    uniforms.uCameraToScene.value.multiplyMatrices(sceneToWorldInverse, camera.matrixWorld);
    projection.multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    uniforms.uSceneToClip.value.multiplyMatrices(projection, mesh.matrixWorld);
    uniforms.uSceneToView.value.multiplyMatrices(camera.matrixWorldInverse, mesh.matrixWorld);
    writeFieldClip(THREE, uniforms, clipPlanes, sceneToWorldInverse);
    uniforms.uOrthographic.value = camera.isOrthographicCamera ? 1 : 0;
    renderer.getCurrentViewport(viewport);
    uniforms.uViewport.value.copy(viewport);
    drawnBy = renderer;
    if (renderer.getRenderTarget?.() == null) {
      pixelScale = 2 * Math.abs(camera.projectionMatrixInverse.elements[5]) / Math.max(viewport.w, 1);
      // A frame on screen: a draft while anything it shows moves, refined once it is still (`fieldQuality.js`).
      const decision = quality.frame(viewMoved(camera));
      uniforms.uStepScale.value = decision.stepScale;
      if (decision.refine || decision.draftChanged) owed?.(decision);
    }
  };

  // three keeps what the driver said of a program it could not link (`diagnostics`, while `debug.checkShaderErrors`).
  mesh.onAfterRender = (renderer, _scene, _camera, _geometry, drawn) => {
    const diagnostics = failure ? null : renderer.properties?.get(drawn)?.currentProgram?.diagnostics;
    if (diagnostics && diagnostics.runnable === false) {
      fail({ kind: "shader", detail: [diagnostics.programLog, diagnostics.fragmentShader?.log, diagnostics.vertexShader?.log].filter(Boolean).join("\n") });
    }
  };

  // What a frame on screen shows, as numbers: the camera, the view's size, the block (time and the sliders) and the
  // cut. The first frame is the whole picture: a view drawn once (a snapshot) is never a draft. A number that differs
  // only in its last bits has not moved: a camera at rest can be written again each frame a rounding apart (WebKit's
  // does), and a draft that refines on it asks for the next frame for ever.
  const quality = createFieldQuality({ now });
  let owed = null;
  let shown = null;
  const same = (a, b) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
  const viewMoved = (camera) => {
    const numbers = [...camera.matrixWorld.elements, ...camera.projectionMatrix.elements, viewport.x, viewport.y, viewport.z, viewport.w,
      ...members.flatMap(member => (typeof member.uniform.value === "number" ? [member.uniform.value] : member.uniform.value.toArray())),
      uniforms.uClipCount.value, ...uniforms.uClip.value.flatMap(plane => plane.toArray())];
    const moved = shown !== null && (shown.length !== numbers.length || numbers.some((value, index) => !same(value, shown[index])));
    shown = numbers;
    return moved;
  };

  // A pick: the one ray marched on the GPU, as the view's pixels are, and read back. The library is GLSL
  // alone, so nothing else could evaluate the field; a renderer that cannot draw to floats picks nothing.
  const pickScene = new THREE.Scene();
  const pickMesh = new THREE.Mesh(geometry, pickMaterial);
  pickMesh.frustumCulled = false;
  pickScene.add(pickMesh);
  const pickCamera = new THREE.OrthographicCamera();
  let pickTarget = null;
  const texels = new Float32Array(8);
  const toLocal = new THREE.Matrix4();
  function cast(ray) {
    const renderer = drawnBy;
    if (!mesh.visible || !renderer?.capabilities?.isWebGL2 || !renderer.extensions?.has?.("EXT_color_buffer_float") || !ray) return null;
    mesh.updateWorldMatrix(true, false);
    toLocal.copy(mesh.matrixWorld).invert();
    const origin = ray.origin.clone().applyMatrix4(toLocal);
    const direction = ray.origin.clone().add(ray.direction).applyMatrix4(toLocal).sub(origin).normalize();
    if (![origin.x, origin.y, origin.z, direction.x, direction.y, direction.z].every(Number.isFinite)) return null;
    uniforms.uRayOrigin.value.copy(origin);
    uniforms.uRayDirection.value.copy(direction);
    uniforms.uRayPixelScale.value = pixelScale;
    pickTarget ||= new THREE.WebGLRenderTarget(2, 1, { type: THREE.FloatType, minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, depthBuffer: false });
    const previous = renderer.getRenderTarget();
    const xr = renderer.xr?.enabled === true;
    try {
      if (renderer.xr) renderer.xr.enabled = false;
      renderer.setRenderTarget(pickTarget);
      renderer.render(pickScene, pickCamera);
      renderer.readRenderTargetPixels(pickTarget, 0, 0, 2, 1, texels);
    } finally {
      renderer.setRenderTarget(previous);
      if (renderer.xr) renderer.xr.enabled = xr;
    }
    if (!(texels[2] > 0.5) || !Number.isFinite(texels[0])) return null;
    const point = origin.addScaledVector(direction, texels[0]).applyMatrix4(mesh.matrixWorld);
    const normal = new THREE.Vector3(texels[4], texels[5], texels[6]);
    return { point, normal: normal.lengthSq() > 0 ? normal.normalize() : new THREE.Vector3(0, 0, 1), distance: point.distanceTo(ray.origin), body: Math.round(texels[1]) };
  }

  // --- the bodies: rows of the view's panel, picked, lit, hidden and isolated -----------------------------------------
  const bodies = fieldBodies(payload.bodies);
  const byId = new Map(bodies.map(body => [body.id, body]));
  const byIndex = new Map(bodies.map(body => [body.index, body]));
  const hidden = new Set();
  const focused = new Set();
  const bodyShown = id => !hidden.has(id) && (!focused.size || focused.has(id));
  const known = ids => (Array.isArray(ids) ? ids : []).map(String).filter(id => byId.has(id));
  // A body left out stands out of the field (`uFieldHidden`); with none left, nothing is drawn or reached.
  const applyVisibility = () => {
    let mask = 0;
    for (const body of bodies) if (!bodyShown(body.id) && body.index <= 30) mask |= 1 << body.index;
    uniforms.uFieldHidden.value = mask;
    mesh.visible = bodies.some(body => bodyShown(body.id));
  };
  // Each body's colour as it is worn (`base`), and as drawn: a selected body pulled toward the selection's blue, the
  // one under the pointer more weakly, in the brand of the viewport's scheme (`setSurfaceLook`'s).
  const base = SURFACES.map(rgb => new THREE.Color(...rgb));
  let scheme = "light";
  let ink = { hovered: [], selected: [] };
  let detail = FIELD_DETAIL_DEFAULT;
  const paint = () => {
    const colors = selectionColorsFor(scheme);
    const hover = new THREE.Color(colors.hover), picked = new THREE.Color(colors.meshFill);
    const pulled = new Map();
    for (const id of ink.hovered) pulled.set(id, [hover, PART_HOVER_HIGHLIGHT_BLEND]);
    for (const id of ink.selected) pulled.set(id, [picked, PART_SELECTED_HIGHLIGHT_BLEND]);
    base.forEach((colour, slot) => {
      const body = [...pulled.keys()].map(id => byId.get(id)).find(candidate => candidate.index % FIELD_SURFACE_SLOTS === slot);
      const worn = body ? colour.clone().lerp(...pulled.get(body.id)) : colour;
      uniforms.uSurface.value[slot].set(worn.r, worn.g, worn.b);
      // A body in its own colour takes the same highlight in the shader (`uBodyLit`).
      const [lit, blend] = body ? pulled.get(body.id) : [colour, 0];
      uniforms.uBodyLit.value[slot].set(lit.r, lit.g, lit.b, blend);
    });
  };
  const object3D = new THREE.Group();
  object3D.name = "field";
  object3D.add(mesh);

  // What the view frames, stands the floor under and lights: the model itself (the engine's `bounds`, the box of the
  // bodies it returns), else the box marched (`region`, the model's `@scene`), which may be far larger.
  const framed = boxOf(payload.bounds) || { min: [x0, y0, z0], max: [x1, y1, z1] };
  return {
    object3D,
    bounds: framed,
    restBounds: framed,
    bodyCount: (payload.bodies || []).length,
    // A GSL model is in millimetres.
    units: FIELD_SCENE_UNITS,
    /**
     * What `ray` (the scene's world coordinates) meets first: the field's surface, or a cut's face, where the
     * view last drawn would show it. Null over nothing, before the field is drawn, or where the renderer
     * cannot draw to floats.
     */
    pick(ray) {
      const hit = cast(ray);
      const body = hit ? byIndex.get(hit.body) || bodies[0] : null;
      return body ? { id: body.id, name: body.name, point: hit.point } : null;
    },
    /** The bodies the model returns as the view's panel lists them, a row each in the model's order (`{ id, label, part, children }`). */
    nodeTree: bodies.map(body => ({ id: body.id, label: body.name, part: body.id, children: [] })),
    /** Whether `id` (`gear1`, `b2`) is a body of this model. */
    hasPart: id => byId.has(id),
    /** A body's name alone, as its chip says it: the hover tip's. "" for none. */
    nameOf: id => byId.get(id)?.name || "",
    /** A body, as Quick Edit's chip says it: its name, and which it is of those the model returns. */
    describePart(id) {
      const body = byId.get(id);
      return body ? { name: body.name, facts: [{ label: "Body", key: "part.body", value: `${bodies.indexOf(body) + 1} of ${bodies.length}` }] } : null;
    },
    /** The box of what is shown now: the model's, while any body is (a body's own box is not known). What Zoom to fit frames. */
    shownBounds: () => (mesh.visible ? framed : null),
    /** Whether a body can be left out alone: gsl wrote the hook its union asks (`VISIBLE_HOOK`). Else hiding shows none or all. */
    hideable,
    /** Leave out bodies by id; none shows them all. An id the model has not is ignored. */
    setHiddenParts(ids) {
      hidden.clear();
      for (const id of known(ids)) hidden.add(id);
      applyVisibility();
    },
    hiddenParts: () => [...hidden],
    /** Isolate bodies by id: every other is left out. None: no isolation. */
    setFocusedParts(ids) {
      focused.clear();
      for (const id of known(ids)) focused.add(id);
      applyVisibility();
    },
    /** Light bodies: `hovered` and `selected` are their ids. */
    setHighlight({ hovered = [], selected = [] } = {}) {
      ink = { hovered: known(hovered), selected: known(selected) };
      paint();
    },
    parameters: [...sliders.values()].map(({ slider }) => ({ name: slider.name, value: slider.value, min: slider.min, max: slider.max, integer: slider.integer === true })),
    parameterValue: (name) => Number(sliders.get(name)?.uniform.value),
    setParameter(name, value) {
      const member = sliders.get(name);
      if (!member || !Number.isFinite(value)) return false;
      member.uniform.value = Math.min(Math.max(value, member.slider.min), member.slider.max);
      return true;
    },
    /** Whether the model reads its clock (the engine's word of its source, `timed`): one that does is played. */
    timed: payload.timed === true && Boolean(clock),
    /** The model's clock, in seconds. True when the model has one and it moved. */
    setTime(seconds) {
      if (!clock || !Number.isFinite(seconds) || clock.uniform.value === seconds) return false;
      clock.uniform.value = seconds;
      return true;
    },
    /**
     * A section's planes (three's, the scene's coordinates): the field is cut by them, and capped where one cuts its
     * solid, the cap in the one section colour unless the view's `clip` has Part colours on (then in its body's).
     * @param {object[]} planes @param {{ partColors?: boolean } | null} [clip]
     */
    setClipPlanes(planes, clip = null) {
      clipPlanes = Array.isArray(planes) ? planes : [];
      uniforms.uCapSection.value = clip?.partColors === true ? 0 : 1;
    },
    /** Whether the cut is drawn in its body's colour (Part colours) or the section colour. */
    capColors() {
      return uniforms.uCapSection.value > 0.5 ? "section" : "parts";
    },
    /**
     * Wear the look the host resolved (`viewer/surfaceLook.js`'s, as a mesh file's bodies wear it): each body the
     * look's fill (Parts: the palette's, by its index), raised to its colour power; its finish, its lift, Flat, its
     * opacity (below 1, X-ray: the first surface along each ray, blended, writing no depth) and its surface model.
     * The body's own colours (told apart) for none. A selection is drawn in the look's scheme.
     */
    setSurfaceLook(look) {
      scheme = look?.scheme === "dark" ? "dark" : "light";
      const settings = look?.materialSettings || {};
      const power = Number(look?.colorPower) > 0 ? Number(look.colorPower) : 1;
      // As a mesh part's colours are (`viewer/surfaceLook.js`): a look that paints every part (Parts, a single colour)
      // fills each body; any other leaves a body its own colour (the shader's, where gsl wrote one) or else the
      // field's own (`SURFACES`), as written in an authored look (Preview) and shaped by the look's settings in any other.
      const authoredLook = !look || look.authored === true;
      const forceFill = Boolean(look) && settings.overrideSourceColors === true;
      base.forEach((colour, slot) => {
        colour.setRGB(...SURFACES[slot]);
        if (!look) return;
        const found = forceFill ? resolveMaterialFillBaseColor(THREE, settings, settings.cycleColors === true ? Math.max(slot - 1, 0) : 0)
          : authoredLook ? colour : shapeSourceColor(THREE, colour, settings);
        colour.setRGB(found.r ** power, found.g ** power, found.b ** power);
      });
      const number = (value, fallback) => (value != null && Number.isFinite(Number(value)) ? Number(value) : fallback);
      const grading = resolveColorGrading(look && !authoredLook ? settings : {});
      const tinted = look && !authoredLook;
      uniforms.uOwnColors.value = forceFill ? 0 : 1;
      uniforms.uOwnRaw.value = tinted ? 0 : 1;
      uniforms.uGrade.value.set(grading.saturation, grading.contrast, grading.brightness, power);
      const tint = createSafeColor(THREE, settings.defaultColor, "#ffffff");
      uniforms.uTint.value.set(tint.r, tint.g, tint.b, tinted ? clamp01(Number(settings.tintStrength) || 0) : 0);
      uniforms.uTintBlend.value = settings.tintMode === "blend" ? 1 : 0;
      material.roughness = look ? clamp01(settings.roughness) : 1;
      material.metalness = look ? clamp01(settings.metalness) : 0;
      material.clearcoat = look ? clamp01(settings.clearcoat) : 0;
      material.clearcoatRoughness = look ? clamp01(settings.clearcoatRoughness) : 0;
      material.specularIntensity = look && settings.specularIntensity !== undefined ? clamp01(settings.specularIntensity) : 1;
      material.envMapIntensity = look ? Math.max(number(settings.envMapIntensity, 0), 0) : 1;
      uniforms.uLift.value = look ? clamp01(settings.emissiveIntensity) : 0;
      uniforms.uFlat.value = look?.surface?.style === "flat" ? 1 : 0;
      const opacity = look?.surface ? clamp01(look.surface.opacity, 1) : 1;
      const seeThrough = opacity < 0.999;
      if (material.transparent !== seeThrough) { material.transparent = seeThrough; material.needsUpdate = true; }
      material.opacity = opacity;
      material.depthWrite = !seeThrough;
      uniforms.uOwnFinish.value = authoredLook || (look.finishes !== false && !forceFill && !seeThrough) ? 1 : 0;
      const model = look?.brdf ? SURFACE_BRDFS[look.brdf] || null : null;
      model?.prepare(THREE);
      dressed.setModel(model);
      paint();
    },
    /**
     * The edges the display mode draws (`resolveViewSettings`' `edges`, as an xbf scene takes them): drawn in their
     * colour where `enabled` is not false (`fieldEdge`, the first surface's alone under X-ray's "all"); none until told.
     * @param {{ enabled?: boolean, color?: string | null } | null} next
     */
    setEdgeLook(next) {
      uniforms.uEdges.value = next?.enabled === false ? 0 : 1;
      uniforms.uEdgeColor.value.setStyle(next?.color || EDGE_INK);
    },
    /** Whether the edges are drawn now, and in what colour (`#rrggbb`). */
    edgeLook() {
      return { enabled: uniforms.uEdges.value > 0.5, color: `#${uniforms.uEdgeColor.value.getHexString()}` };
    },
    // A field takes no shadow, and casts none: three's shadow pass would draw the triangle that covers the view.
    setShadowReception() {},
    /**
     * A second scene of the same field (the viewer's Preview beside its editor): its own materials, uniforms and
     * textures, at the sliders' values and the time this one is drawn at now. Its program is this one's (cached by
     * the library's text), so it compiles nothing.
     */
    createSibling() {
      const sibling = buildFieldScene(THREE, payload, textures, { now });
      for (const [name, member] of sliders) sibling.setParameter(name, Number(member.uniform.value));
      if (clock) sibling.setTime(Number(clock.uniform.value));
      sibling.setDetail(detail);
      return sibling;
    },
    /** The view's Detail (`FIELD_DETAILS`: "full", "balanced", "fast"); another word is Full. */
    setDetail(next) {
      detail = Object.hasOwn(FIELD_DETAILS, next) ? next : FIELD_DETAIL_DEFAULT;
      uniforms.uDetail.value.set(...FIELD_DETAILS[detail].rungs);
      uniforms.uDetailSteps.value = FIELD_DETAILS[detail].steps;
    },
    detail: () => detail,
    /** How much of the GPU a frame takes (`fieldQuality.js`): its draft's pixel ratio cap, read by the view. */
    quality,
    /**
     * Who is told a frame is owed: `refine` while a draft is on screen (the next frame refines it), `draftChanged`
     * when frames' cost moved the draft (its pixel ratio cap with it). Null: no one.
     * @param {((decision: { refine: boolean, draftChanged: boolean }) => void) | null} request
     */
    setFrameRequest(request) {
      owed = typeof request === "function" ? request : null;
    },
    /**
     * Who is told this GPU cannot draw the field (`{ kind: "unsupported" | "shader", detail }`), at once if it is known
     * already. Null: no one. The field is not drawn around it: the view says so (`FieldDevice.jsx`).
     * @param {((failure: { kind: string, detail: string }) => void) | null} listener
     */
    setFailureListener(listener) {
      onFailure = typeof listener === "function" ? listener : null;
      if (failure) onFailure?.(failure);
    },
    dispose() {
      geometry.dispose();
      material.dispose();
      depthMaterial.dispose();
      pickMaterial.dispose();
      pickTarget?.dispose();
      group.dispose();
      for (const texture of made) texture.dispose();
    }
  };
}
