// Scribble: the picture a view has drawn, redrawn as a sketch on paper.
//
// The frame is drawn as any shaded frame is, by the caller (`drawScene`), and copied off the
// canvas. The model's surfaces are then drawn once more into a float target, each fragment its
// view-space normal and its distance from the eye, and one pass over the canvas draws the sketch
// from the two: ink wherever the surface turns or steps (a crease, a silhouette, one part in front
// of another), a wash of the frame's own colours in a few flat tones, hatching on the sides turned
// from the light, all on paper. Nothing in the scene changes for it, so it draws whatever the view
// can shade: a STEP's faces, a mesh's triangles, a robot's links.
//
// What makes it read as drawn by hand is that nothing is where a ruler would put it. Every line is
// looked up through a slow two-octave warp of the screen, so a straight edge wanders; its width
// follows a third noise, the pen's pressure; a second, lighter stroke is drawn through a warp of
// its own and crosses the first; and the wash is looked up a little off the ink, so the colour
// misses its lines. The warps are seeded by `seed`, the hand that drew it: the same seed is the same
// drawing, so a drawing holds still as the camera turns. `boil` moves the ink alone, by under half
// a pixel: a caller that steps it while the camera moves gets the slight shiver of an animator's
// in-betweens, and no more.

const GEOMETRY_VERTEX = /* glsl */ `
#include <common>
#include <batching_pars_vertex>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <logdepthbuf_pars_vertex>
#include <clipping_planes_pars_vertex>
varying vec3 vViewNormal;
varying vec3 vViewPosition;
void main() {
  #include <batching_vertex>
  #include <beginnormal_vertex>
  #include <morphinstance_vertex>
  #include <morphnormal_vertex>
  #include <skinbase_vertex>
  #include <skinnormal_vertex>
  #include <defaultnormal_vertex>
  vViewNormal = transformedNormal;
  #include <begin_vertex>
  #include <morphtarget_vertex>
  #include <skinning_vertex>
  #include <project_vertex>
  #include <logdepthbuf_vertex>
  #include <clipping_planes_vertex>
  vViewPosition = -mvPosition.xyz;
}
`;

// A geometry without normals is given its face's, from the surface's own slope on screen.
const GEOMETRY_FRAGMENT = /* glsl */ `
#include <common>
#include <logdepthbuf_pars_fragment>
#include <clipping_planes_pars_fragment>
varying vec3 vViewNormal;
varying vec3 vViewPosition;
void main() {
  #include <clipping_planes_fragment>
  #include <logdepthbuf_fragment>
  vec3 normal = vViewNormal;
  if (dot(normal, normal) < 1e-8) normal = cross(dFdx(vViewPosition), dFdy(vViewPosition));
  else if (!gl_FrontFacing) normal = -normal;
  gl_FragColor = vec4(normalize(normal), max(vViewPosition.z, 1e-6));
}
`;

const SKETCH_VERTEX = /* glsl */ `
void main() {
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`;

const SKETCH_FRAGMENT = /* glsl */ `
uniform sampler2D uFrame;
uniform highp sampler2D uGeometry;
uniform vec2 uResolution;
uniform float uScale;
uniform float uSeed;
uniform float uBoil;
uniform float uInk;
uniform float uDark;
uniform vec3 uPaper;
uniform vec3 uInkColor;
// World units a device pixel spans: at any depth (orthographic), or per unit of depth (perspective).
uniform float uPixelWorld;
uniform float uPerspective;
uniform float uFocus;

float hash(vec2 p) {
  vec3 q = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
  q += dot(q, q.yzx + 33.33);
  return fract((q.x + q.y) * q.z);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1.0, 0.0)), u.x), mix(hash(i + vec2(0.0, 1.0)), hash(i + vec2(1.0, 1.0)), u.x), u.y);
}
// A wander in [-1, 1] on both axes.
vec2 wander(vec2 p) {
  return vec2(noise(p), noise(p + vec2(41.3, 17.9))) * 2.0 - 1.0;
}

vec4 geometry(vec2 pixel) {
  return texture2D(uGeometry, pixel / uResolution);
}
vec4 frame(vec2 pixel) {
  return texture2D(uFrame, pixel / uResolution);
}
float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

// Off the model the eye sees to infinity.
float depthOf(vec4 g) { return g.w > 0.0 ? g.w : 1e7; }

// How strongly the surface breaks across 'pixel', looked at 'reach' device pixels either side:
// 'x' where it steps in depth (a silhouette, a part in front of another), 'y' where it turns (a
// crease). The step is a second difference, which a flat face seen at any slant leaves at zero.
vec2 breaks(vec2 pixel, float reach) {
  vec4 c = geometry(pixel);
  float dc = depthOf(c);
  float world = max(uPixelWorld * mix(1.0, min(dc, 1e6), uPerspective) * reach, 1e-9);
  float gap = 0.0, turn = 0.0;
  for (int i = 0; i < 4; i++) {
    vec2 dir = i == 0 ? vec2(1.0, 0.0) : i == 1 ? vec2(0.0, 1.0) : i == 2 ? vec2(0.7071, 0.7071) : vec2(-0.7071, 0.7071);
    vec4 a = geometry(pixel + dir * reach), b = geometry(pixel - dir * reach);
    float da = depthOf(a), db = depthOf(b);
    gap = max(gap, abs(da + db - 2.0 * dc) / world);
    // Only the nearer side of a step draws its turn: the far side's normal is another surface's.
    turn = max(turn, 1.0 - dot(a.xyz, b.xyz));
  }
  return vec2(smoothstep(1.6, 3.2, gap), smoothstep(0.12, 0.38, turn) * step(0.0, c.w + geometry(pixel + reach).w + geometry(pixel - reach).w - 1e-6));
}

// One stroke of the pen: the breaks under a warp of the page, as wide as the pressure on it.
float stroke(vec2 pixel, float seed, float width, float wobble) {
  vec2 css = pixel / uScale;
  vec2 warp = wander(css / 85.0 + seed) * 3.0 + wander(css / 21.0 - seed * 1.7) * 1.0
    + wander(css / 34.0 + seed + uBoil * 2.3) * 0.4;
  vec2 at = pixel + warp * wobble * uScale;
  float pressure = noise(css / 55.0 + seed * 3.1);
  float reach = width * uScale * mix(0.55, 1.2, pressure);
  vec4 g = geometry(at);
  // Ink thins with distance, so far detail does not close up into a blot.
  float distant = mix(1.0, clamp(uFocus / max(depthOf(g), 1e-6), 0.45, 1.25), uPerspective);
  reach = max(reach * distant, 0.75);
  vec2 outline = breaks(at, reach);
  vec2 inner = breaks(at, max(reach * 0.62, 0.75));
  float ink = max(outline.x, inner.y * 0.92);
  // The pen lifts now and then.
  return ink * smoothstep(0.08, 0.3, pressure + 0.25 * noise(css / 9.0 - seed));
}

void main() {
  vec2 pixel = gl_FragCoord.xy;
  vec2 css = pixel / uScale;
  float grow = uInk * uInk * (3.0 - 2.0 * uInk);

  // Paper: a tone, its tooth, and a faint mottle.
  float tooth = noise(css * 1.7) * 0.6 + noise(css * 0.55 + 9.0) * 0.4;
  float mottle = noise(css / 140.0 + 3.0);
  vec3 paper = uPaper * (1.0 - (0.045 * (tooth - 0.5) + 0.03 * (mottle - 0.5)) * mix(1.0, -2.2, uDark));

  // The wash: the frame's colour looked up off its lines, in a few flat tones whose borders wander.
  vec2 fillAt = pixel + (wander(css / 120.0 + uSeed * 0.37 + 7.0) * 2.6 + vec2(1.4, -1.0)) * uScale * grow;
  vec4 shaded = frame(fillAt);
  vec4 under = geometry(fillAt);
  float inside = step(1e-6, under.w);
  vec3 colour = shaded.a > 0.0 ? shaded.rgb / shaded.a : uPaper;
  float light = luma(colour);
  // A tone is chosen from the light around a point, so a glint does not make a tone of its own.
  float soft = light * 0.4;
  for (int i = 0; i < 4; i++) {
    vec2 to = (i == 0 ? vec2(1.0, 0.4) : i == 1 ? vec2(-1.0, -0.4) : i == 2 ? vec2(-0.4, 1.0) : vec2(0.4, -1.0)) * 7.0 * uScale;
    vec4 near = frame(fillAt + to);
    soft += 0.15 * (near.a > 0.0 ? luma(near.rgb / near.a) : light);
  }
  // Tones are steps of the square root of the light, so a deep colour (a red is a quarter as
  // light as a white) steps as gently as a pale one and never falls to black beside itself.
  float tones = 8.0;
  float toned = (floor(sqrt(soft) * tones + (noise(css / 26.0 + uSeed) - 0.5) * 0.05) + 0.5) / tones;
  vec3 flat_ = colour * clamp(toned * toned / max(light, 1e-3), 0.7, 1.3);
  // Marker on paper: the paper shows through, most where the pen ran dry.
  float dry = smoothstep(0.55, 0.95, noise(vec2(css.x + css.y, css.x - css.y) / vec2(7.0, 160.0) + uSeed * 0.11)) * 0.12 * smoothstep(0.06, 0.4, light);
  vec3 wash = mix(flat_ * mix(uPaper / max(luma(uPaper), 1e-3), vec3(1.0), 0.55), paper, dry);
  wash = mix(colour, wash, grow);

  // Off the model the frame's own lines (a grid) are kept, as pencil on the paper.
  vec2 ruleAt = pixel + wander(css / 70.0 + 2.0) * 1.2 * uScale;
  float around = 0.0, clear = 1.0 - step(1e-6, geometry(ruleAt).w);
  for (int i = 0; i < 4; i++) {
    vec2 to = (i == 0 ? vec2(1.0, 0.0) : i == 1 ? vec2(-1.0, 0.0) : i == 2 ? vec2(0.0, 1.0) : vec2(0.0, -1.0)) * 5.0 * uScale;
    around += 0.25 * luma(frame(ruleAt + to).rgb);
    clear *= 1.0 - step(1e-6, geometry(ruleAt + to * 1.6).w);
  }
  float rule = clamp(abs(around - luma(frame(ruleAt).rgb)) * 5.0, 0.0, 0.4) * clear;
  vec3 page = mix(paper, uInkColor, rule * 0.55);
  vec3 backdrop = shaded.a > 0.0 ? frame(pixel).rgb / max(frame(pixel).a, 1e-3) : uPaper;
  page = mix(backdrop, page, grow);

  vec3 result = mix(page, wash, inside);

  // Hatching on the sides turned from the light (over the viewer's left shoulder), and again,
  // crossed, on the darkest.
  vec3 normal = under.xyz;
  float lit = dot(normal, normalize(vec3(-0.45, 0.6, 0.66)));
  float shade = inside * smoothstep(0.3, -0.25, lit);
  vec2 hatchAt = css + wander(css / 60.0 + uSeed * 0.53) * 2.4;
  float pitch = 5.2;
  // Each direction's strokes: 'x' across them (which stroke), 'y' along (how far down it).
  vec2 one = vec2(hatchAt.x + hatchAt.y * 0.62, hatchAt.x * 0.62 - hatchAt.y);
  vec2 two = vec2(hatchAt.x * 0.5 - hatchAt.y, hatchAt.x + hatchAt.y * 0.5);
  float line1 = smoothstep(0.3, 0.1, abs(fract(one.x / pitch + noise(hatchAt / 31.0) * 0.6) - 0.5))
    * smoothstep(0.25, 0.5, noise(vec2(floor(one.x / pitch + noise(hatchAt / 31.0) * 0.6) * 7.3, one.y / 70.0) + uSeed * 0.29));
  float line2 = smoothstep(0.3, 0.1, abs(fract(two.x / (pitch * 1.2) + noise(hatchAt / 27.0 + 5.0) * 0.6) - 0.5))
    * smoothstep(0.3, 0.55, noise(vec2(floor(two.x / (pitch * 1.2) + noise(hatchAt / 27.0 + 5.0) * 0.6) * 5.1, two.y / 60.0) - uSeed * 0.31));
  float hatch = shade * max(line1 * smoothstep(0.1, 0.55, shade), line2 * smoothstep(0.62, 0.95, shade));
  result = mix(result, uInkColor, hatch * 0.6 * grow);

  // The ink: one firm stroke and a lighter one that wanders off it.
  float first = stroke(pixel, uSeed, 1.45 * grow, 1.0);
  float second = stroke(pixel + vec2(1.2, 0.9) * uScale, uSeed + 13.7, 0.85 * grow, 2.1) * 0.6;
  float ink = clamp(max(first, second) * (0.82 + 0.18 * tooth), 0.0, 1.0) * step(0.02, grow);
  result = mix(result, uInkColor, ink * 0.94);

  gl_FragColor = vec4(result, 1.0);
}
`;

/** The paper and ink of each appearance. */
export const SCRIBBLE_PALETTE = Object.freeze({
  light: Object.freeze({ paper: "#f6f1e5", ink: "#23262e" }),
  dark: Object.freeze({ paper: "#22262e", ink: "#ece7da" })
});

/** Whether `object` is a surface the sketch is drawn from: a mesh the frame draws opaque, not a line, a cap or an overlay. */
function drawsSurface(object) {
  if (!object.isMesh) return !(object.isLine || object.isPoints || object.isSprite);
  if (object.geometry?.isLineSegmentsGeometry || object.isLineSegments2) return false;
  const materials = Array.isArray(object.material) ? object.material : [object.material];
  return materials.some(material => material && material.visible !== false && material.colorWrite !== false
    && material.stencilWrite !== true && !(material.transparent === true && material.opacity < 0.5));
}

function floatTargetType(THREE, renderer) {
  const has = name => renderer?.extensions?.has?.(name) === true;
  if (has("EXT_color_buffer_float") && has("OES_texture_float_linear")) return THREE.FloatType;
  if (has("EXT_color_buffer_float") || has("EXT_color_buffer_half_float")) return THREE.HalfFloatType;
  return null;
}

/**
 * The frame a scribble view is drawn through.
 * `render(renderer, scene, camera, options)` draws one frame on the canvas:
 * - `drawScene()` draws the shaded frame there first, as the view draws any frame;
 * - `surfaces` is the object whose meshes the sketch is made from (the model), everything else in
 *   `scene` staying out of its lines;
 * - `appearance` picks the paper, `seed` the warps, `ink` (0..1) how far the drawing has come in;
 * - `focus` is the distance the eye looks at, where a perspective's ink is its full width;
 * - `clippingPlanes` cut the sketch as they cut the scene.
 * Returns false, having drawn the shaded frame alone, where the renderer cannot hold the geometry.
 */
export function createScribbleFrame(THREE) {
  let target = null;
  let copy = null;
  let disposed = false;
  const size = new THREE.Vector2();
  const geometryMaterial = new THREE.ShaderMaterial({
    vertexShader: GEOMETRY_VERTEX, fragmentShader: GEOMETRY_FRAGMENT, side: THREE.DoubleSide, clipping: true,
    blending: THREE.NoBlending, toneMapped: false
  });
  const uniforms = {
    uFrame: { value: null }, uGeometry: { value: null }, uResolution: { value: new THREE.Vector2(1, 1) },
    uScale: { value: 1 }, uSeed: { value: 0 }, uBoil: { value: 0 }, uInk: { value: 1 }, uDark: { value: 0 },
    uPaper: { value: new THREE.Color() }, uInkColor: { value: new THREE.Color() },
    uPixelWorld: { value: 1 }, uPerspective: { value: 0 }, uFocus: { value: 1 }
  };
  const sketchMaterial = new THREE.ShaderMaterial({
    uniforms, vertexShader: SKETCH_VERTEX, fragmentShader: SKETCH_FRAGMENT,
    depthTest: false, depthWrite: false, blending: THREE.NoBlending, toneMapped: false
  });
  const triangle = new THREE.BufferGeometry();
  triangle.setAttribute("position", new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const pass = new THREE.Mesh(triangle, sketchMaterial);
  pass.frustumCulled = false;
  const passScene = new THREE.Scene();
  passScene.add(pass);
  const passCamera = new THREE.Camera();
  const clear = new THREE.Color();

  function ensure(renderer) {
    renderer.getDrawingBufferSize(size);
    const width = Math.max(1, size.x), height = Math.max(1, size.y);
    if (target && target.width === width && target.height === height) return true;
    const type = floatTargetType(THREE, renderer);
    if (type === null) return false;
    target?.dispose();
    copy?.dispose();
    target = new THREE.WebGLRenderTarget(width, height, {
      type, format: THREE.RGBAFormat, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter,
      depthBuffer: true, stencilBuffer: false, generateMipmaps: false, colorSpace: THREE.NoColorSpace
    });
    copy = new THREE.FramebufferTexture(width, height);
    copy.minFilter = copy.magFilter = THREE.LinearFilter;
    copy.generateMipmaps = false;
    return true;
  }

  // The model's surfaces alone, wearing the geometry material.
  function drawGeometry(renderer, scene, camera, surfaces, clippingPlanes) {
    const hidden = [];
    const hide = (object) => { if (object.visible) { object.visible = false; hidden.push(object); } };
    if (surfaces) for (const child of scene.children) if (child !== surfaces && !child.isLight) hide(child);
    (surfaces || scene).traverseVisible((object) => { if (object.isMesh || object.isLine || object.isPoints || object.isSprite) { if (!drawsSurface(object)) hide(object); } });
    const kept = { target: renderer.getRenderTarget(), override: scene.overrideMaterial, background: scene.background,
      alpha: renderer.getClearAlpha(), autoClear: renderer.autoClear };
    renderer.getClearColor(clear);
    geometryMaterial.clippingPlanes = clippingPlanes?.length ? clippingPlanes : null;
    try {
      scene.overrideMaterial = geometryMaterial;
      scene.background = null;
      renderer.setRenderTarget(target);
      renderer.setClearColor(0x000000, 0);
      renderer.autoClear = true;
      renderer.render(scene, camera);
    } finally {
      scene.overrideMaterial = kept.override;
      scene.background = kept.background;
      renderer.setRenderTarget(kept.target);
      renderer.setClearColor(clear, kept.alpha);
      renderer.autoClear = kept.autoClear;
      for (const object of hidden) object.visible = true;
    }
  }

  return {
    render(renderer, scene, camera, { drawScene, surfaces = null, appearance = "light", seed = 0, boil = 0, ink = 1, focus = null, clippingPlanes = null } = {}) {
      drawScene();
      if (disposed || renderer.getRenderTarget() !== null || !ensure(renderer)) return false;
      renderer.copyFramebufferToTexture(copy);
      drawGeometry(renderer, scene, camera, surfaces, clippingPlanes);
      const palette = SCRIBBLE_PALETTE[appearance === "dark" ? "dark" : "light"];
      uniforms.uFrame.value = copy;
      uniforms.uGeometry.value = target.texture;
      uniforms.uResolution.value.set(target.width, target.height);
      uniforms.uScale.value = renderer.getPixelRatio();
      uniforms.uSeed.value = (Number(seed) || 0) % 977;
      uniforms.uBoil.value = (Number(boil) || 0) % 977;
      uniforms.uInk.value = Math.min(Math.max(Number(ink), 0), 1);
      uniforms.uDark.value = appearance === "dark" ? 1 : 0;
      uniforms.uPaper.value.set(palette.paper).convertLinearToSRGB();
      uniforms.uInkColor.value.set(palette.ink).convertLinearToSRGB();
      if (camera.isOrthographicCamera) {
        uniforms.uPerspective.value = 0;
        uniforms.uPixelWorld.value = (camera.top - camera.bottom) / Math.max(camera.zoom, 1e-9) / target.height;
      } else {
        uniforms.uPerspective.value = 1;
        uniforms.uPixelWorld.value = 2 * Math.tan((camera.fov * Math.PI / 180) / 2) / Math.max(camera.zoom, 1e-9) / target.height;
      }
      uniforms.uFocus.value = Number(focus) > 0 ? Number(focus) : 1e6;
      const autoClear = renderer.autoClear;
      renderer.autoClear = false;
      try {
        renderer.render(passScene, passCamera);
      } finally {
        renderer.autoClear = autoClear;
      }
      return true;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      target?.dispose();
      copy?.dispose();
      target = copy = null;
      triangle.dispose();
      geometryMaterial.dispose();
      sketchMaterial.dispose();
    }
  };
}
