// A cadgen engine document's scene (`../viewer/sceneContract.js`): the ONE builder of an
// `.xbf`'s scene. The viewer's xbf renderer (`@cad/ui` renderers/xbf) and the parity
// page's headless stage (`common/headlessScene.js`) both call it, so neither can draw a document
// the other does not.
//
// It is drawn from what the engine serves and nothing else (`xbfDocument.js`):
//
// - One `BufferGeometry` per prototype, its attributes the part buffer's own typed-array views
//   (positions, the surface's normals, the triangle indices), built once and kept on the part,
//   so every instance, every version that keeps the part and every sibling scene draws the one
//   upload (`sharedGeometry.js`). A prototype with painted faces wears its paints as groups of a
//   geometry over those same buffers.
// - One placed group per instance at its world matrix, holding a `Mesh` over the prototype's
//   geometry and its CAD edges.
// - CAD edges from the edge table and its polylines, as line segments grouped by class: feature
//   (boundary and non-manifold edges drawn as feature edges), tangent and seam, each a line of
//   its own weight (`cadInk.js`'s palette), never the tessellation's triangles.
// - Faces by the face table's index ranges, edges by the edge table's polylines; every element
//   named by its ordinal, with the element name the document gives it. A pick takes the face
//   under the pointer unless one of that face's own edges is within a few pixels of it, and an
//   edge near the pointer where no face is under it, as a STEP's Select does.
// - A face the mesher left without triangles is not drawn and is reported (`unmeshed`).
// - A material's texture maps are not drawn (the part's buffer has no UVs): its scalar look is, and the
//   structure's `untextured` (the engine's, by part and material) is reported as the scene's.
// - Each instance's placed group hangs in a carrier of its own, which Explode moves
//   (`sceneExplode.js`, a STEP's layout over the document's tree).
//
// The display modes are the shared view settings' (`common/viewSettings.js`), resolved by the
// host as for any family: the surface look (`setSurfaceLook`: Solid, Shaded, Parts, X-ray; Hidden
// line's depth-only surfaces and Wireframe's none) and the edges the mode draws (`setEdgeLook`).
// They are drawn as the engine draws them (`xbfLook.js`, the look the engine serves beside the
// document): the scene brings its own `rig`, which the stage lights it with in place of the
// theme's, and its surfaces wear the look's colour rule and finish.
// Selection is drawn as a STEP's is: a lit part blended toward the highlight with its edges in
// it (`setHighlight`), a picked face filled and outlined and a picked edge drawn heavy in the
// highlight colour (`setElementHighlight`), an isolated part's neighbours dimmed (`setFocusedParts`).

import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";
import { resolveCadEdgeSettings } from "../../common/cadInk.js";
import { createScreenSpaceLineSegments, topologyLineDepthBiasForWidth } from "../../common/renderEdges.js";
import { syncMaterialClipPlanes } from "../viewer/clipPlane.js";
import { boxSamplePoints, segmentInBox, trianglePoints, triangleTouchesBox } from "../viewer/boxSelect.js";
import { worldUnitsPerPixelAtDistance } from "../viewer/pickingThresholds.js";
import { ensureGeometryBvh, scheduleRuntimeRaycastBvh } from "../viewer/raycastBvh.js";
import { selectionColorsFor } from "../viewportTheme.js";
import { createSceneExplode } from "../viewer/sceneExplode.js";
import { PART_HOVER_HIGHLIGHT_BLEND } from "../viewer/partHighlight.js";
import { createSceneHighlight } from "../viewer/sceneHighlight.js";
import { createSurfaceLook, surfaceOffset } from "../viewer/surfaceLook.js";
import { previewOpacity, transmittedOpacity } from "../render/previewOpacity.js";
import { releaseGeometry, shareGeometry } from "../render/sharedGeometry.js";
import { xbfLookRig, xbfLookSurface, xbfLookXray, xbfLookXrayRig, xbfLookXraySurface } from "./xbfLook.js";
import { placeXbfPoint, placeXbfSurface, xbfEdgePolyline, xbfFaceNodes, xbfFaceSurface, xbfVertexPoint } from "./xbfEntities.js";
import { XBF_EDGE_CLASS_NAMES, xbfEdgeLine, xbmFaceRow, xbmEdgeRow, xbmTriangleFaceRows } from "./xbm.js";
import { xbfKinematics, xbfPosedMatrices } from "./xbfKinematics.js";
import { createXbfConcepts } from "./xbfConcepts.js";

export const XBF_SCENE_UNITS = Object.freeze({ unit: "mm", perWorld: 1 });
export const XBF_EDGE_LINES = Object.freeze(["feature", "tangent", "seam"]);
// A STEP's Select's edge pick, as the STEP renderer took one: how near the pointer, in CSS pixels, an
// edge is taken -- a press's, a resting pointer's, a touch's -- and, over a face, how near one
// of THAT face's own edges must be to win over it (an edge the face does not own never does). And
// how near an edge a press is ON it, as it is drawn (`edgeDrawn`): where Box select's box may not
// start, the model drawn under the pointer, never the empty space beside it.
export const XBF_PICK_PIXELS = Object.freeze({ edge: 10, edgeHover: 6, edgeTouch: 20, edgeTouchOverFace: 16, edgeDrawn: 2 });
// An isolated part's neighbours' surfaces: all but gone (`setFocusedParts`).
const FOCUSED_DIMMED_SURFACE_OPACITY = 0.035;
// The world reach of a STEP's edge raycast: the model's radius over 320, at least 0.65, never
// wider than the pixel reach at the surface's distance; and how far behind the nearest surface
// an edge may lie and still be picked (0.75 of that reach, at least 0.08).
const EDGE_REACH_PER_RADIUS = 1 / 320;
const EDGE_REACH_MIN = 0.65;
const EDGE_OCCLUSION_FACTOR = 0.75;
const EDGE_OCCLUSION_MIN = 0.08;
// A box's own rays (`pickBox`), beyond its grid: at most this many, for the faces, edges or parts the
// grid passed between; at most this many looks in the box at each face or part it passed between (a
// sliver of it showing along a side of the box is one), and along each edge; how far behind the surface
// in front an edge may lie and still be visible, in screen pixels at its depth (an edge is the border
// of the faces either side, give or take the tessellation).
const BOX_PROBE_MAX = 3000;
const BOX_LOOKS = 32;
const BOX_EDGE_LOOKS = 3;
const BOX_EDGE_OCCLUSION_PIXELS = 3;
// The tiles, in screen pixels, a box sorts the parts its rays may meet into by where they lie on the screen.
const BOX_RAY_TILE = 32;
// The most of a face's or a part's triangles in the box a box keeps, to spread its looks over.
const BOX_TRIANGLES_KEPT = 4096;
const DEFAULT_SURFACE = 0xb8bcc4;
// The edges lie on the surfaces: a surface that writes depth steps back a hair so the edges on it win the depth
// test; a see-through one, which writes none, a hair forward instead (`surfaceLook.js`'s `surfaceOffset`).
const EDGES_WIN = Object.freeze({ polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
const HIGHLIGHT_ORDER = 30;
// A STEP's reference highlight (`cadInk.js`): one colour, opaque, its lines this many
// drawing-buffer pixels wide, whether the element is picked or under the pointer.
const INK = resolveCadEdgeSettings();
const EDGE_HIGHLIGHT_PIXELS = INK.highlightThickness;

/** An element's id: its instance, its kind and its ordinal (`i3/face/12`). An instance's is `i3`. */
export function xbfElementId(instance, kind, ordinal) {
  return kind ? `i${instance}/${kind}/${ordinal}` : `i${instance}`;
}

/** The parts of an element or instance id, or null. */
export function parseXbfElementId(id) {
  const match = /^i(\d+)(?:\/(face|edge|vertex)\/(\d+))?$/.exec(String(id || ""));
  if (!match) return null;
  return { instance: Number(match[1]), kind: match[2] || null, ordinal: match[3] ? Number(match[3]) : null };
}

function linearColor(THREE, rgba) {
  return new THREE.Color().setRGB(Number(rgba[0]) || 0, Number(rgba[1]) || 0, Number(rgba[2]) || 0, THREE.LinearSRGBColorSpace);
}

const finite = (value, fallback) => (Number.isFinite(Number(value)) && value !== null && value !== "" ? Number(value) : fallback);

/**
 * The `MeshPhysicalMaterial` parameters of a look: its base colour (`rgba`, linear, alpha its
 * opacity) and, for a part or a face given a material, the material's look as glTF carries it --
 * metalness, roughness, IOR, anisotropy and its rotation, transmission through `thickness`
 * millimetres with its attenuation (the material's depth is in metres), clear coat, emission.
 * A look without a material is its colour alone, as every part was before materials. Its texture
 * maps and their transforms are left out (no UVs to draw them by): the engine's still and GLB draw
 * the same scalar look (`finish.py`, `export/glb.py`) and the structure names them (`untextured`).
 *
 * A transmissive look is one fade, as its GLB is: drawn with its transmission at the alpha the GLB
 * writes (`transmittedOpacity`: its PBR fade, else 1), and in a look that draws no transmission
 * (`surfaceLook.js`) at its preview, `userData.cadPreviewOpacity` (`previewOpacity`), the alpha the
 * engine's still draws it at. Its colour's alpha, build123d's own inference of that preview or a value
 * that cannot be told from one, is not applied again.
 */
export function xbfLookParameters(THREE, rgba, material = null, thickness = 0) {
  const alpha = rgba ? Math.min(Math.max(finite(rgba[3], 1), 0), 1) : 1;
  const parameters = { color: rgba ? linearColor(THREE, rgba) : new THREE.Color(DEFAULT_SURFACE),
    transparent: alpha < 1, opacity: alpha, depthWrite: alpha >= 1 };
  if (!material) return parameters;
  material = material.pbr.values;
  Object.assign(parameters, {
    metalness: finite(material.metalness, 0), roughness: finite(material.roughness, 0.5), ior: finite(material.ior, 1.5),
    anisotropy: finite(material.anisotropy, 0), anisotropyRotation: finite(material.anisotropyRotation, 0),
    clearcoat: finite(material.clearcoat, 0), clearcoatRoughness: finite(material.clearcoatRoughness, 0),
    emissiveIntensity: finite(material.emissiveIntensity, 1)
  });
  // The diffuse layer as rough as the surface (three's EON, an energy-preserving rough diffuse): a
  // matte plastic or rubber stays lit toward its silhouette, as a real one does, where Lambert's
  // darkens it. Only a material's own look takes it (the regular modes draw OCCT's model).
  if (parameters.metalness < 1) parameters.diffuseRoughness = parameters.roughness;
  for (const key of ["sheen", "sheenRoughness", "specularIntensity", "iridescence", "iridescenceIOR", "dispersion", "alphaTest"]) {
    if (material[key] != null) parameters[key] = material[key];
  }
  for (const key of ["sheenColor", "specularColor"]) {
    if (material[key]) parameters[key] = linearColor(THREE, material[key]);
  }
  if (material.iridescenceThicknessRange) parameters.iridescenceThicknessRange = material.iridescenceThicknessRange;
  const transmission = finite(material.transmission, 0);
  if (transmission > 0) {
    const opacity = transmittedOpacity(material.opacity);
    Object.assign(parameters, { transparent: opacity < 1, opacity, depthWrite: opacity >= 1,
      userData: { cadPreviewOpacity: previewOpacity(opacity, transmission) } });
    parameters.transmission = transmission;
    parameters.thickness = Math.max(finite(thickness, 0), 0);
    if (finite(material.attenuationDistance, 0) > 0) {
      parameters.attenuationDistance = material.attenuationDistance * 1000;
      parameters.attenuationColor = linearColor(THREE, material.attenuationColor || [1, 1, 1]);
    }
  }
  if ((material.emissive || []).some(value => finite(value, 0) > 0)) parameters.emissive = linearColor(THREE, material.emissive);
  return parameters;
}

/** A look's identity: its colour, its material's scalar look and, where it transmits, its part's thickness. */
function lookKey(rgba, material, thickness) {
  return JSON.stringify([rgba || null, material?.pbr?.values ?? null, thickness]);
}

/**
 * A tangent per vertex for an anisotropic look, which has no UVs to take one from: across the
 * normal around the part's Z axis, along its Y where the normal is Z itself (the GLB export's
 * `tangents`, so the file and the viewer brush a part alike).
 */
export function xbfTangents(normals) {
  const tangents = new Float32Array((normals.length / 3) * 4);
  for (let at = 0, to = 0; at + 2 < normals.length; at += 3, to += 4) {
    const x = normals[at], y = normals[at + 1], z = normals[at + 2];
    let tx = y, ty = -x, tz = 0;
    if (Math.hypot(tx, ty) < 1e-3) { tx = 0; ty = z; tz = -y; }
    const length = Math.hypot(tx, ty, tz);
    if (length > 0) { tangents[to] = tx / length; tangents[to + 1] = ty / length; tangents[to + 2] = tz / length; }
    else tangents[to] = 1;
    tangents[to + 3] = 1;
  }
  return tangents;
}

/**
 * The geometry of one part, made once over its buffer's views and kept on the part
 * (`part.hold`): the surface, the edges' line geometries by class over one shared point
 * attribute, and the part's own box.
 */
function partGeometry(THREE, part) {
  return part.hold("three:geometry", () => {
    const mesh = part.mesh;
    const surface = new THREE.BufferGeometry();
    surface.name = part.key;
    surface.setAttribute("position", new THREE.BufferAttribute(mesh.positions, 3));
    surface.setAttribute("normal", new THREE.BufferAttribute(mesh.normals, 3));
    surface.setIndex(new THREE.BufferAttribute(mesh.indices, 1));
    const points = new THREE.BufferAttribute(mesh.edgePoints, 3);
    const segments = { feature: [], tangent: [], seam: [] };
    for (let row = 0; row < mesh.edges.length / 4; row += 1) {
      const first = mesh.edges[row * 4 + 1], count = mesh.edges[row * 4 + 2];
      const into = segments[xbfEdgeLine(mesh.edges[row * 4 + 3])];
      for (let at = first; at + 1 < first + count; at += 1) into.push(at, at + 1);
    }
    const lines = {};
    for (const line of XBF_EDGE_LINES) {
      if (!segments[line].length) continue;
      const geometry = new THREE.BufferGeometry();
      geometry.name = `${part.key}:${line}`;
      geometry.setAttribute("position", points);
      geometry.setIndex(new THREE.BufferAttribute(new Uint32Array(segments[line]), 1));
      lines[line] = geometry;
    }
    const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
    const grow = (array, stride, offset) => {
      for (let at = offset; at + 2 < array.length; at += stride) {
        for (let axis = 0; axis < 3; axis += 1) {
          const value = array[at + axis];
          if (value < min[axis]) min[axis] = value;
          if (value > max[axis]) max[axis] = value;
        }
      }
    };
    grow(mesh.positions, 3, 0);
    grow(mesh.edgePoints, 3, 0);
    grow(mesh.vertices, 4, 1);
    const box = new THREE.Box3();
    if (min[0] <= max[0]) box.set(new THREE.Vector3(...min), new THREE.Vector3(...max));
    if (!box.isEmpty()) {
      surface.boundingBox = box.clone();
      surface.boundingSphere = box.getBoundingSphere(new THREE.Sphere());
      for (const geometry of Object.values(lines)) {
        geometry.boundingBox = box.clone();
        geometry.boundingSphere = surface.boundingSphere.clone();
      }
    }
    return { surface, lines, points, box, triangleFaces: null, faceEdges: null };
  }, held => {
    held.surface.dispose();
    for (const geometry of Object.values(held.lines)) geometry.dispose();
  });
}

// Where a part's box (`held.box`, in its frame) falls on the screen, through `at` (a box select's
// projector): [minX, minY, maxX, maxY] round its corners, a pixel wider every way, which holds every
// point of the part on the screen; null where a corner lies behind the eye (it may be anywhere).
const SCREEN_RECT_SLACK = 1;
function screenRect(at, box) {
  if (box.isEmpty()) return [Infinity, Infinity, -Infinity, -Infinity];
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (let corner = 0; corner < 8; corner += 1) {
    const spot = at(corner & 1 ? box.max.x : box.min.x, corner & 2 ? box.max.y : box.min.y, corner & 4 ? box.max.z : box.min.z);
    if (spot.behind) return null;
    if (spot.x < minX) minX = spot.x;
    if (spot.x > maxX) maxX = spot.x;
    if (spot.y < minY) minY = spot.y;
    if (spot.y > maxY) maxY = spot.y;
  }
  return [minX - SCREEN_RECT_SLACK, minY - SCREEN_RECT_SLACK, maxX + SCREEN_RECT_SLACK, maxY + SCREEN_RECT_SLACK];
}

// Where three's own raycast of `mesh` meets triangle `faceIndex` in its order (a mesh of several
// materials by its geometry's groups, in turn): what breaks a tie between two of its hits as near,
// as three's stable sort by distance does. Its index where the groups run in order without overlapping.
const stockRanks = new WeakMap();
function stockRank(mesh, faceIndex) {
  const geometry = mesh.geometry;
  if (!Array.isArray(mesh.material) || !geometry.index) return faceIndex;
  let ranks = stockRanks.get(geometry);
  if (ranks === undefined || ranks?.groups !== geometry.groups.length) {
    const groups = geometry.groups;
    const inOrder = groups.every((group, at) => at === 0 || group.start >= groups[at - 1].start + groups[at - 1].count);
    ranks = { groups: groups.length, order: null };
    if (!inOrder) {
      const count = geometry.index.count, drawStart = geometry.drawRange.start, drawEnd = drawStart + geometry.drawRange.count;
      ranks.order = new Int32Array(Math.ceil(count / 3)).fill(-1);
      let next = 0;
      for (const group of groups) {
        const end = Math.min(count, group.start + group.count, drawEnd);
        for (let at = Math.max(group.start, drawStart); at < end; at += 3) if (ranks.order[at / 3] < 0) ranks.order[at / 3] = next++;
      }
    }
    stockRanks.set(geometry, ranks);
  }
  return ranks.order ? ranks.order[faceIndex] : faceIndex;
}

function triangleFaces(held, part) {
  held.triangleFaces ||= xbmTriangleFaceRows(part.mesh);
  return held.triangleFaces;
}

function faceEdges(held, part) {
  held.faceEdges ||= xbfFaceEdges(part.mesh);
  return held.faceEdges;
}

/**
 * A face's outline, as segment pairs in the part's frame: the sides of its triangles that no
 * other of its triangles shares, read by where their ends are (so a seam the mesher split into
 * two rows of nodes is outlined as a STEP's face boundary is, along the seam too).
 * @returns {Float32Array}
 */
export function xbfFaceOutline(mesh, ordinal) {
  const row = xbmFaceRow(mesh, ordinal);
  if (row < 0 || !mesh.faces[row * 3 + 2]) return new Float32Array(0);
  const first = mesh.faces[row * 3 + 1], count = mesh.faces[row * 3 + 2];
  const p = mesh.positions;
  const key = node => `${p[node * 3]},${p[node * 3 + 1]},${p[node * 3 + 2]}`;
  const sides = new Map();
  for (let at = first; at < first + count; at += 3) {
    const corners = [mesh.indices[at], mesh.indices[at + 1], mesh.indices[at + 2]];
    for (let side = 0; side < 3; side += 1) {
      const a = corners[side], b = corners[(side + 1) % 3];
      const ka = key(a), kb = key(b);
      if (ka === kb) continue;
      const name = ka < kb ? `${ka}|${kb}` : `${kb}|${ka}`;
      const found = sides.get(name);
      if (found) found.uses += 1; else sides.set(name, { a, b, uses: 1 });
    }
  }
  const out = [];
  for (const { a, b, uses } of sides.values()) {
    if (uses !== 1) continue;
    out.push(p[a * 3], p[a * 3 + 1], p[a * 3 + 2], p[b * 3], p[b * 3 + 1], p[b * 3 + 2]);
  }
  return new Float32Array(out);
}

/**
 * Which edges bound which face: face ordinal → the ordinals of its own edges. The part buffer
 * carries no face-to-edge table, so it is read from the mesh, once per part: an edge bounds a face
 * when a segment of its polyline is a side of one of the face's triangles (the mesher draws an
 * edge's polyline through the nodes of the faces it bounds). Nodes are matched by where they are,
 * to a hair of the part's size, so a seam's split rows and a neighbour's own copy of the nodes
 * meet.
 * @returns {Map<number, Set<number>>}
 */
export function xbfFaceEdges(mesh) {
  const p = mesh.positions, q = mesh.edgePoints;
  let extent = 0;
  for (let at = 0; at < p.length; at += 1) extent = Math.max(extent, Math.abs(p[at]));
  const tolerance = Math.max(extent * 1e-5, 1e-9);
  const cells = new Map();
  let ids = 0;
  // The id of the place a point is at: one id for every point within `tolerance` of it.
  const placeOf = (x, y, z, add) => {
    const cx = Math.floor(x / tolerance), cy = Math.floor(y / tolerance), cz = Math.floor(z / tolerance);
    for (let dx = -1; dx <= 1; dx += 1) for (let dy = -1; dy <= 1; dy += 1) for (let dz = -1; dz <= 1; dz += 1) {
      const found = cells.get(`${cx + dx},${cy + dy},${cz + dz}`);
      if (!found) continue;
      for (const place of found) {
        if (Math.abs(place.x - x) <= tolerance && Math.abs(place.y - y) <= tolerance && Math.abs(place.z - z) <= tolerance) return place.id;
      }
    }
    if (!add) return -1;
    const name = `${cx},${cy},${cz}`;
    const place = { x, y, z, id: ids++ };
    if (cells.has(name)) cells.get(name).push(place); else cells.set(name, [place]);
    return place.id;
  };
  const nodes = new Int32Array(p.length / 3);
  for (let node = 0; node < nodes.length; node += 1) nodes[node] = placeOf(p[node * 3], p[node * 3 + 1], p[node * 3 + 2], true);
  const sideKey = (a, b) => (a < b ? a * ids + b : b * ids + a);
  const sides = new Map();
  for (let row = 0; row < mesh.faces.length / 3; row += 1) {
    const ordinal = mesh.faces[row * 3], first = mesh.faces[row * 3 + 1], count = mesh.faces[row * 3 + 2];
    for (let at = first; at + 2 < first + count; at += 3) {
      for (let side = 0; side < 3; side += 1) {
        const a = nodes[mesh.indices[at + side]], b = nodes[mesh.indices[at + (side + 1) % 3]];
        if (a === b) continue;
        const key = sideKey(a, b);
        const owners = sides.get(key);
        if (!owners) sides.set(key, [ordinal]); else if (!owners.includes(ordinal)) owners.push(ordinal);
      }
    }
  }
  const out = new Map();
  for (let row = 0; row < mesh.edges.length / 4; row += 1) {
    const ordinal = mesh.edges[row * 4], first = mesh.edges[row * 4 + 1], count = mesh.edges[row * 4 + 2];
    let previous = count ? placeOf(q[first * 3], q[first * 3 + 1], q[first * 3 + 2], false) : -1;
    for (let at = first + 1; at < first + count; at += 1) {
      const next = placeOf(q[at * 3], q[at * 3 + 1], q[at * 3 + 2], false);
      if (previous >= 0 && next >= 0 && previous !== next) {
        for (const face of sides.get(sideKey(previous, next)) || []) {
          if (!out.has(face)) out.set(face, new Set());
          out.get(face).add(ordinal);
        }
      }
      previous = next;
    }
  }
  return out;
}

/** A part's volume from its triangles (the divergence theorem over the closed mesh): approximate, as a STEP's card says. */
export function xbfMeshVolume(mesh) {
  const p = mesh.positions, index = mesh.indices;
  let sum = 0;
  for (let at = 0; at + 2 < index.length; at += 3) {
    const a = index[at] * 3, b = index[at + 1] * 3, c = index[at + 2] * 3;
    sum += p[a] * (p[b + 1] * p[c + 2] - p[b + 2] * p[c + 1])
      - p[a + 1] * (p[b] * p[c + 2] - p[b + 2] * p[c])
      + p[a + 2] * (p[b] * p[c + 1] - p[b + 1] * p[c]);
  }
  return Math.abs(sum / 6);
}

/**
 * @typedef {object} XbfHit
 * @property {string} id  The element's id (`xbfElementId`), or the instance's for `pick`.
 * @property {"face" | "edge" | null} kind  Null: the instance itself (`pickElement`'s `parts`).
 * @property {number} instance  The instance's index in the structure.
 * @property {string} key  Its prototype's geometry key: what the engine's facts are asked of.
 * @property {number | null} ordinal
 * @property {string} name  The element's name in the document, or "".
 * @property {number[]} point  Where, in world coordinates.
 */

/**
 * The scene of a loaded engine document (`loadXbfDocument`).
 *
 * @param {typeof import("three")} THREE
 * @param {import("./xbfDocument.js").XbfDocument} document  Its parts' geometry is built over
 *   their buffers once and kept on the parts; the scene owns what it adds (materials, painted
 *   groups, lines' materials, highlights) and the document's holder releases the rest.
 * @returns {import("../viewer/sceneContract.js").KitScene & object}
 */
export function createXbfScene(THREE, document) {
  const { structure } = document;
  const prototypes = structure.prototypes;
  // How the engine draws the regular modes: the rig a stage lights this scene with there, and what
  // its surfaces wear there. A document read without the engine's look is drawn under the theme's.
  // X-ray has a rig and a surface of its own: the look's colour-only model.
  const rig = document.look ? xbfLookRig(document.look) : null;
  const lookSurface = document.look ? xbfLookSurface(document.look) : null;
  const xrayRig = document.look ? xbfLookXrayRig(document.look) : null;
  const xraySurface = document.look ? xbfLookXraySurface(document.look) : null;
  const root = new THREE.Group();
  root.name = "xbf-document";
  const ownedGeometries = [];
  // One material per look: a colour, and the document's material where the part or face has one.
  const materials = new Map();
  const material = (rgba, look = null, thickness = 0) => {
    const name = lookKey(rgba, look, thickness);
    let found = materials.get(name);
    if (!found) {
      const parameters = xbfLookParameters(THREE, rgba, look, thickness);
      found = new THREE.MeshPhysicalMaterial({ ...parameters, side: THREE.DoubleSide, ...surfaceOffset(parameters.depthWrite, EDGES_WIN) });
      found.userData.cadSourceColor = Boolean(rgba);
      // A finish the document authored: the shaded modes keep it (`surfaceLook.js`).
      if (look) found.userData.cadAuthoredFinish = true;
      materials.set(name, found);
    }
    return found;
  };
  // Edges draw after the surfaces, in the transparent pass (a see-through X-ray surface would
  // otherwise wash out the edges under it), as a STEP's edge pass does.
  const lineMaterials = Object.fromEntries(XBF_EDGE_LINES.map(line => [line, new THREE.LineBasicMaterial({ color: 0x253443, transparent: true })]));
  const hiddenDepth = new THREE.MeshBasicMaterial({ colorWrite: false, ...EDGES_WIN });

  // A prototype's surface geometry: the part's, or for painted faces one over its buffers with
  // a group per face and a material per paint (its colour, and its material where it has one).
  const surfaces = prototypes.map((prototype) => {
    const part = document.parts.get(String(prototype.key));
    if (!part) throw new Error(`the document names part ${prototype.key} and the engine sent no buffer for it`);
    const held = partGeometry(THREE, part);
    const faceMaterials = prototype.faceMaterials || {};
    // A transmissive look's volume is as thick as its part: the smallest extent of the part's box.
    const thickness = held.box.isEmpty() ? 0 : Math.min(...held.box.getSize(new THREE.Vector3()).toArray());
    if ([prototype.material, ...Object.values(faceMaterials)].some(look => finite(look?.pbr?.values?.anisotropy, 0) > 0)) {
      part.hold("three:tangents", () => {
        held.surface.setAttribute("tangent", new THREE.BufferAttribute(xbfTangents(part.mesh.normals), 4));
        return true;
      });
    }
    const painted = new Map(Object.entries(prototype.faceColors || {}));
    if (!painted.size && !Object.keys(faceMaterials).length) return { part, held, geometry: held.surface, paints: [], thickness };
    const geometry = shareGeometry(THREE, held.surface);
    ownedGeometries.push(geometry);
    const paints = [];
    const slot = new Map();
    const faces = part.mesh.faces;
    for (let row = 0; row < faces.length; row += 3) {
      const ordinal = String(faces[row]);
      const paint = painted.get(ordinal) || null;
      const look = faceMaterials[ordinal] || null;
      let index = 0;
      if (paint || look) {
        const name = lookKey(paint, look, thickness);
        if (!slot.has(name)) { slot.set(name, paints.length + 1); paints.push({ rgba: paint, look }); }
        index = slot.get(name);
      }
      if (faces[row + 2]) geometry.addGroup(faces[row + 1], faces[row + 2], index);
    }
    return { part, held, geometry, paints, thickness };
  });

  // Each instance's place in the document's tree ("o1.2.3", the root "o1"): what Explode's layout
  // groups its levels by, as a STEP's occurrence paths are.
  const treePaths = new Map();
  const walk = (node, path) => {
    if (Number.isInteger(node?.instance)) treePaths.set(node.instance, path);
    (Array.isArray(node?.children) ? node.children : []).forEach((child, at) => walk(child, `${path}.${at + 1}`));
  };
  if (structure.tree) walk(structure.tree, "o1");

  const instances = structure.instances.map((instance, index) => {
    const prototype = prototypes[instance.prototype];
    const surface = surfaces[instance.prototype];
    const rgba = instance.color || prototype.color || null;
    // The carrier is Explode's to move; the placed group under it stands where the structure (or
    // the pose) places the instance.
    const carrier = new THREE.Group();
    carrier.name = `${instance.path} carrier`;
    const group = new THREE.Group();
    group.name = instance.path;
    group.matrixAutoUpdate = false;
    group.matrix.fromArray(instance.matrix);
    group.userData.xbfInstance = index;
    const own = material(rgba, prototype.material || null, surface.thickness);
    const mesh = new THREE.Mesh(surface.geometry, surface.paints.length
      ? [own, ...surface.paints.map(paint => material(paint.rgba ?? rgba, paint.look, surface.thickness))] : own);
    mesh.name = prototype.name || instance.path;
    mesh.castShadow = true;
    // What Parts colours it by, and what a highlight and an annotation name it by.
    mesh.userData.cadFillIndex = index;
    mesh.userData.partId = xbfElementId(index);
    mesh.userData.xbfInstance = index;
    group.add(mesh);
    const lines = {};
    for (const line of XBF_EDGE_LINES) {
      const geometry = surface.held.lines[line];
      if (!geometry) continue;
      const object = new THREE.LineSegments(geometry, lineMaterials[line]);
      object.name = `${line} edges`;
      object.raycast = () => {};
      object.renderOrder = 1;
      lines[line] = object;
      group.add(object);
    }
    carrier.add(group);
    root.add(carrier);
    // `matrix`: where the instance stands now, the structure's placement or the pose's.
    return { index, instance, prototype, surface, carrier, group, mesh, lines, record: { mesh }, matrix: instance.matrix };
  });
  // The GSL concepts the parts name, drawn as their fields beside the exact parts (`xbfConcepts.js`).
  const concepts = createXbfConcepts(THREE, document, instances);
  root.updateMatrixWorld(true);

  const instanceBox = (entry) => {
    const exact = entry.surface.held.box.isEmpty() ? null : entry.surface.held.box.clone().applyMatrix4(entry.group.matrixWorld);
    const concept = concepts.box(entry.index);
    return exact && concept ? exact.union(concept) : exact || concept;
  };
  const measureBounds = () => {
    const box = new THREE.Box3();
    for (const entry of instances) {
      const placed = instanceBox(entry);
      if (placed) box.union(placed);
    }
    return box.isEmpty() ? { min: [0, 0, 0], max: [0, 0, 0] } : { min: box.min.toArray(), max: box.max.toArray() };
  };
  const bounds = measureBounds();
  let posedBounds = bounds;
  // Explode moves the carriers, by the document's tree (`sceneExplode.js`), every instance a part.
  const explode = createSceneExplode(THREE, root, instances
    .filter(entry => treePaths.has(entry.index))
    .sort((left, right) => treePaths.get(left.index).localeCompare(treePaths.get(right.index), "en", { numeric: true }))
    .map(entry => ({ object: entry.carrier, path: treePaths.get(entry.index), meshes: [entry.mesh] })), bounds);
  let explodedBounds = null;
  let explodeAmount = 0;
  const kinematics = xbfKinematics(structure);
  const records = instances.map(entry => entry.record);
  if (records.length) scheduleRuntimeRaycastBvh({ displayRecords: records }, { deferUntilRaycast: true });

  const look = createSurfaceLook(THREE, root);
  const ink = createSceneHighlight(THREE, look, { outlined: true });
  let lastLook = null;
  let surfaceStyle = "shaded";
  let edgeLook = { enabled: true, visibility: "visible", color: null };
  let clipPlanes = [];
  let partInk = { hovered: [], selected: [] };
  const hidden = new Set();
  // Isolation: the instances isolated; every other is dimmed and out of reach, as a STEP's.
  const focused = new Set();
  const dimmed = index => focused.size > 0 && !focused.has(index);
  let disposed = false;
  const overlay = { hovered: null, selected: [] };
  const overlayObjects = new Map();
  // A selected part's edges, as a STEP part's, in the selection's colour; a hovered part's keep their own.
  const partLineMaterials = {
    selected: new THREE.LineBasicMaterial({ color: selectionColorsFor("light").outline, transparent: true, toneMapped: false })
  };

  const applyVisibility = () => {
    for (const entry of instances) {
      const shown = !hidden.has(entry.index);
      entry.group.visible = shown;
      // A baked part shown as its concept draws no exact body; an isolated part's neighbours' concepts
      // are not drawn at all.
      const exact = concepts.exactShown(entry.index);
      concepts.show(entry.index, shown && !dimmed(entry.index));
      entry.mesh.visible = shown && surfaceStyle !== "off" && exact;
      // An isolated part's neighbours keep no edges, as a STEP's do not.
      for (const object of Object.values(entry.lines)) object.visible = shown && exact && edgeLook.enabled && !dimmed(entry.index);
    }
  };
  const applyEdgeLook = () => {
    const palette = resolveCadEdgeSettings(edgeLook.color ? { color: edgeLook.color } : null);
    const onTop = edgeLook.visibility === "all";
    for (const target of [...XBF_EDGE_LINES.map(line => lineMaterials[line]), ...Object.values(partLineMaterials)]) {
      // Hidden edges, where the mode shows them, are drawn through the surfaces.
      if (target.depthTest === onTop) { target.depthTest = !onTop; target.needsUpdate = true; }
      syncMaterialClipPlanes(target, clipPlanes);
    }
    for (const line of XBF_EDGE_LINES) lineMaterials[line].color.set(palette.classes[line]?.color || palette.color);
    applyVisibility();
  };
  const recordsFor = ids => ids.map(id => instances[parseXbfElementId(id)?.instance]?.record).filter(Boolean);
  const indicesOf = ids => new Set(ids.map(id => parseXbfElementId(id)?.instance).filter(index => instances[index]));
  const applySurfaces = () => {
    const visible = ids => ids.filter(id => !dimmed(parseXbfElementId(id)?.instance));
    ink.apply(lastLook, { hovered: recordsFor(visible(partInk.hovered)), selected: recordsFor(visible(partInk.selected)) }, clipPlanes);
    // The concepts wear the look the exact parts were just given.
    concepts.look(lastLook);
    // Hidden line: the surfaces only hide what is behind them, in no colour of their own.
    if (surfaceStyle === "hidden") {
      for (const entry of instances) entry.mesh.material = Array.isArray(entry.mesh.material) ? entry.mesh.material.map(() => hiddenDepth) : hiddenDepth;
    } else if (focused.size) {
      // An isolated part's neighbours: all but gone, as a STEP's are.
      for (const entry of instances) {
        if (!dimmed(entry.index)) continue;
        for (const paint of Array.isArray(entry.mesh.material) ? entry.mesh.material : [entry.mesh.material]) {
          if (!paint.transparent || paint.depthWrite) { paint.transparent = true; paint.depthWrite = false; paint.needsUpdate = true; }
          Object.assign(paint, surfaceOffset(false));
          paint.opacity = Math.min(paint.opacity, FOCUSED_DIMMED_SURFACE_OPACITY);
        }
      }
    }
    syncMaterialClipPlanes(hiddenDepth, clipPlanes);
    // A selected part's edges in its ink.
    const selected = indicesOf(visible(partInk.selected));
    for (const entry of instances) {
      const state = selected.has(entry.index) ? "selected" : null;
      for (const [line, object] of Object.entries(entry.lines)) {
        object.material = state ? partLineMaterials[state] : lineMaterials[line];
        // Over the lit surface, which is drawn after its neighbours (`sceneHighlight.js`).
        object.renderOrder = state ? 24 : 1;
      }
    }
    syncPartOutlines(selected);
    applyVisibility();
  };

  // --- picking -------------------------------------------------------------------------

  const raycaster = new THREE.Raycaster();
  const kept = point => clipPlanes.every(plane => plane.distanceToPoint(point) >= 0);
  // What a pick can reach: a shown instance, not dimmed by an isolation (a STEP's isolation keeps
  // its neighbours out of reach), with surfaces drawn.
  const reachable = entry => !hidden.has(entry.index) && !dimmed(entry.index);
  const visibleMeshes = () => instances.filter(entry => reachable(entry) && surfaceStyle !== "off").map(entry => entry.mesh);
  const surfaceHit = (ray) => {
    raycaster.ray.copy(ray);
    return raycaster.intersectObjects(visibleMeshes(), false).find(hit => kept(hit.point)) || null;
  };
  // The concept the ray meets before any triangle (`hit`, a surface's or null), as the hit of its part.
  const conceptHit = (ray, hit) => {
    const found = concepts.hit(ray, index => reachable(instances[index]));
    if (!found || (hit && hit.distance <= found.distance + 1e-3) || !kept(found.point)) return null;
    const entry = instances[found.index];
    return { id: xbfElementId(entry.index), kind: null, instance: entry.index, key: String(entry.prototype.key), ordinal: null,
      name: entry.prototype.name || entry.instance.path, point: found.point.toArray(), path: entry.instance.path,
      partName: entry.prototype.name || "" };
  };
  const faceOf = (entry, hit) => {
    const rows = triangleFaces(entry.surface.held, entry.surface.part);
    const row = rows[hit.faceIndex] ?? -1;
    return row < 0 ? null : entry.surface.part.mesh.faces[row * 3];
  };
  const elementHit = (entry, kind, ordinal, point) => ({
    id: xbfElementId(entry.index, kind, ordinal), kind, instance: entry.index, key: String(entry.prototype.key), ordinal,
    name: kind === "face" ? (entry.prototype.faceNames || {})[String(ordinal)] || ""
      : kind === "edge" ? (entry.prototype.edgeNames || {})[String(ordinal)] || "" : "",
    point: point.toArray(), path: entry.instance.path, partName: entry.prototype.name || ""
  });

  /**
   * The edge of `entry` a STEP's edge pick takes (as the STEP renderer's did): of
   * the edges whose polyline passes within `reach.threshold` of the ray (in the scene's units),
   * not clipped, not behind the nearest surface by more than `reach.allowance` (`reach.nearest`:
   * that surface's distance along the ray, Infinity for none) and within `reach.pixels` of the
   * pointer on screen (`pointer`, CSS pixels), the nearest on screen, then the nearest to the ray,
   * then the nearest along it.
   */
  function nearestEdgeOnScreen(entry, ray, view, reach, pointer) {
    const { camera, width, height } = view;
    const project = new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse);
    const world = entry.group.matrixWorld;
    const p = entry.surface.part.mesh.edgePoints, e = entry.surface.part.mesh.edges;
    const start = new THREE.Vector3(), end = new THREE.Vector3(), onRay = new THREE.Vector3(), onSegment = new THREE.Vector3();
    const screen = new THREE.Vector3();
    const limitSq = reach.threshold * reach.threshold;
    let found = null;
    for (let row = 0; row < e.length / 4; row += 1) {
      const first = e[row * 4 + 1], count = e[row * 4 + 2];
      for (let at = first; at + 1 < first + count; at += 1) {
        start.set(p[at * 3], p[at * 3 + 1], p[at * 3 + 2]).applyMatrix4(world);
        end.set(p[at * 3 + 3], p[at * 3 + 4], p[at * 3 + 5]).applyMatrix4(world);
        const errorSq = ray.distanceSqToSegment(start, end, onRay, onSegment);
        if (errorSq > limitSq || !kept(onSegment)) continue;
        const distance = ray.origin.distanceTo(onRay);
        if (distance > reach.nearest + reach.allowance) continue;
        screen.copy(onSegment).applyMatrix4(project);
        if (!(screen.z >= -1 && screen.z <= 1)) continue;
        const pixels = Math.hypot((screen.x * 0.5 + 0.5) * width - pointer[0], (-screen.y * 0.5 + 0.5) * height - pointer[1]);
        if (pixels > reach.pixels) continue;
        const error = Math.sqrt(errorSq);
        if (found && !(Math.abs(pixels - found.pixels) > 0.25 ? pixels < found.pixels
          : Math.abs(error - found.error) > 1e-4 ? error < found.error : distance < found.distance)) continue;
        found = { ...elementHit(entry, "edge", e[row * 4], onSegment), pixels, error, distance };
      }
    }
    return found;
  }

  // --- element highlights --------------------------------------------------------------

  // A STEP's reference highlight (`useStepHighlights.js`): a face filled in the highlight colour,
  // opaque, and outlined in its deeper edge blue; an edge drawn in that, heavy and over everything -- its lines the
  // screen-space lines a STEP's are (`renderEdges.js`), so they are as wide at every pixel ratio.
  // A face under the pointer is washed in the hover blue as a hovered part is, without an outline.
  // In the brand of the viewport's scheme (`setSurfaceLook`'s `scheme`, `wearSelectionColors`).
  let selectionColors = selectionColorsFor("light");
  const fillMaterial = new THREE.MeshBasicMaterial({ color: selectionColors.fill, transparent: INK.highlightOpacity < 0.999, opacity: INK.highlightOpacity,
    depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2, side: THREE.DoubleSide, toneMapped: false });
  const hoverFillMaterial = fillMaterial.clone();
  hoverFillMaterial.color.set(selectionColors.hover);
  hoverFillMaterial.transparent = true;
  hoverFillMaterial.opacity = PART_HOVER_HIGHLIGHT_BLEND;
  // Every screen-space line material the scene has made, registered with the viewport that shows
  // it (`setLineRegistry`), as a STEP scene's are: the viewport keeps their `resolution` at its
  // drawing buffer's size across resizes and pixel-ratio changes, and keeps its pixel ratio while
  // the camera moves so their widths do not jump.
  const screenSpaceLineMaterials = new Set();
  let lineRegistry = null;
  const lineContext = {
    LineSegments2, LineSegmentsGeometry, LineMaterial,
    registerScreenSpaceLineMaterial: material => lineRegistry?.registerScreenSpaceLineMaterial?.(material),
    unregisterScreenSpaceLineMaterial: material => lineRegistry?.unregisterScreenSpaceLineMaterial?.(material)
  };
  const highlightLine = (positions, onTop) => {
    const line = createScreenSpaceLineSegments(lineContext, positions, {
      color: selectionColors.outline, opacity: INK.highlightOpacity, lineWidth: EDGE_HIGHLIGHT_PIXELS, renderOrder: HIGHLIGHT_ORDER + 1,
      depthTest: !onTop, depthWrite: false, depthBias: topologyLineDepthBiasForWidth(EDGE_HIGHLIGHT_PIXELS)
    }, screenSpaceLineMaterials);
    if (!line) return null;
    line.raycast = () => {};
    syncMaterialClipPlanes(line.material, clipPlanes);
    return line;
  };
  const outlines = new Map();
  const outlineOf = (entry, ordinal) => {
    const key = `${entry.prototype.key}:${ordinal}`;
    if (!outlines.has(key)) outlines.set(key, xbfFaceOutline(entry.surface.part.mesh, ordinal));
    return outlines.get(key);
  };
  function overlayFor(id, state) {
    const parsed = parseXbfElementId(id);
    const entry = parsed && instances[parsed.instance];
    if (!entry || !parsed.kind) return null;
    const mesh = entry.surface.part.mesh;
    const object = new THREE.Group();
    if (parsed.kind === "face") {
      const row = xbmFaceRow(mesh, parsed.ordinal);
      if (row < 0 || !mesh.faces[row * 3 + 2]) return null;
      // The part's own positions, and its index buffer's range for this face: a view, no copy.
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", entry.surface.held.surface.getAttribute("position"));
      const first = mesh.faces[row * 3 + 1], count = mesh.faces[row * 3 + 2];
      geometry.setIndex(new THREE.BufferAttribute(mesh.indices.subarray(first, first + count), 1));
      geometry.userData.xbfSharedPosition = true;
      const fill = new THREE.Mesh(geometry, state === "selected" ? fillMaterial : hoverFillMaterial);
      fill.renderOrder = HIGHLIGHT_ORDER;
      fill.raycast = () => {};
      object.add(fill);
      // Only a picked face is outlined: one under the pointer is the fill alone.
      const outline = state === "selected" ? outlineOf(entry, parsed.ordinal) : [];
      const line = outline.length ? highlightLine(outline, false) : null;
      if (line) object.add(line);
    } else if (parsed.kind === "edge") {
      const row = xbmEdgeRow(mesh, parsed.ordinal);
      if (row < 0) return null;
      const first = mesh.edges[row * 4 + 1], count = mesh.edges[row * 4 + 2];
      const points = mesh.edgePoints;
      const pairs = new Float32Array(Math.max(count - 1, 0) * 6);
      for (let at = 0; at + 1 < count; at += 1) pairs.set(points.subarray((first + at) * 3, (first + at + 2) * 3), at * 6);
      const line = highlightLine(pairs, true);
      if (line) object.add(line);
    } else {
      return null;
    }
    object.name = `${state} ${parsed.kind}`;
    entry.group.add(object);
    return object;
  }
  function dropOverlay(object) {
    object.removeFromParent();
    for (const child of object.children) {
      const geometry = child.geometry;
      // A face's fill draws the part's own positions: a renderer frees the buffers of every
      // attribute a disposed geometry holds, so that one is let go of first.
      if (geometry.userData.xbfSharedPosition) geometry.deleteAttribute("position");
      geometry.dispose();
      // A line's material is its own, registered with the viewport until now; the fill's is shared.
      child.userData.beforeDispose?.();
      if (child.material !== fillMaterial && child.material !== hoverFillMaterial) child.material.dispose();
    }
  }
  // A selected part's outline: its edges drawn as a picked face's outline is, as wide and in its blue,
  // whether or not edges are shown, and hidden behind what stands in front of it.
  const partOutlines = new Map();
  const partOutlinePairs = new Map();
  const outlinePairsOf = entry => {
    const key = entry.prototype.key;
    if (!partOutlinePairs.has(key)) {
      const mesh = entry.surface.part.mesh, points = mesh.edgePoints, pairs = [];
      for (let row = 0; row < mesh.edges.length / 4; row += 1) {
        const first = mesh.edges[row * 4 + 1], count = mesh.edges[row * 4 + 2];
        for (let at = first; at + 1 < first + count; at += 1) pairs.push(...points.subarray(at * 3, (at + 2) * 3));
      }
      partOutlinePairs.set(key, new Float32Array(pairs));
    }
    return partOutlinePairs.get(key);
  };
  function syncPartOutlines(selected) {
    for (const [index, object] of partOutlines) {
      if (!selected.has(index)) { dropOverlay(object); partOutlines.delete(index); }
    }
    for (const index of selected) {
      if (partOutlines.has(index)) continue;
      const entry = instances[index];
      const pairs = outlinePairsOf(entry);
      const line = pairs.length ? highlightLine(pairs, false) : null;
      if (!line) continue;
      const object = new THREE.Group();
      object.name = "selected outline";
      object.add(line);
      entry.group.add(object);
      partOutlines.set(index, object);
    }
    for (const object of partOutlines.values()) for (const child of object.children) syncMaterialClipPlanes(child.material, clipPlanes);
  }
  // The selection's colours for a viewport scheme, onto what is drawn already and what is drawn next.
  function wearSelectionColors(scheme) {
    const next = selectionColorsFor(scheme);
    if (next === selectionColors) return;
    selectionColors = next;
    fillMaterial.color.set(next.fill);
    hoverFillMaterial.color.set(next.hover);
    partLineMaterials.selected.color.set(next.outline);
    for (const object of [...overlayObjects.values(), ...partOutlines.values()]) {
      for (const child of object.children) if (child.material !== fillMaterial && child.material !== hoverFillMaterial) child.material.color?.set(next.outline);
    }
  }
  function applyOverlays() {
    const wanted = new Map();
    for (const id of overlay.selected) wanted.set(id, "selected");
    // One drawing per element: picked and under the pointer, it is drawn once.
    if (overlay.hovered && !wanted.has(overlay.hovered)) wanted.set(overlay.hovered, "hovered");
    for (const [id, object] of overlayObjects) {
      if (wanted.get(id) !== object.userData.state) { dropOverlay(object); overlayObjects.delete(id); }
    }
    for (const [id, state] of wanted) {
      if (overlayObjects.has(id)) continue;
      const object = overlayFor(id, state);
      if (object) { object.userData.state = state; overlayObjects.set(id, object); }
    }
    syncOverlayClipPlanes();
  }
  function syncOverlayClipPlanes() {
    syncMaterialClipPlanes(fillMaterial, clipPlanes);
    syncMaterialClipPlanes(hoverFillMaterial, clipPlanes);
    for (const object of [...overlayObjects.values(), ...partOutlines.values()]) {
      for (const child of object.children) syncMaterialClipPlanes(child.material, clipPlanes);
    }
  }

  const unmeshed = surfaces.flatMap((surface, index) => surface.part.unmeshed.length
    ? [{ prototype: index, key: String(prototypes[index].key), name: prototypes[index].name || "", faces: surface.part.unmeshed }] : []);
  const untextured = prototypes.flatMap((prototype, index) => prototype.untextured && Object.keys(prototype.untextured).length
    ? [{ prototype: index, key: String(prototype.key), name: prototype.name || "", materials: prototype.untextured }] : []);
  const triangleCount = surfaces.reduce((sum, surface) => sum + Math.floor(surface.part.mesh.indices.length / 3), 0);

  const scene = {
    object3D: root,
    /** Where the instances stand now: posed, or exploded. */
    get bounds() { return explodedBounds || posedBounds; },
    restBounds: bounds,
    /** The document's mechanism (`xbfKinematics.js`), or null: what Position poses. */
    kinematics,
    /**
     * Pose the mechanism: each instance's placed group moved to where the mechanism stands at
     * `values` (pair label → its values; null puts every instance back where the structure places
     * it). Nothing is fetched or rebuilt; picks and highlights follow the groups. Throws, by
     * name, for a mechanism that is not a tree.
     */
    setPose(values) {
      if (disposed || !kinematics) return;
      const matrices = values ? xbfPosedMatrices(structure, values) : structure.instances.map(instance => instance.matrix);
      for (const entry of instances) {
        entry.matrix = matrices[entry.index];
        entry.group.matrix.fromArray(entry.matrix);
      }
      concepts.pose();
      root.updateMatrixWorld(true);
      posedBounds = measureBounds();
    },
    /** How many parts Explode moves apart: none for a document of one instance. */
    explodeParts: explode.parts,
    /** Explode's amount (0..1); true when it moved anything. */
    setExplode(amount) {
      if (disposed || !explode.parts) return false;
      const value = Math.min(Math.max(Number(amount) || 0, 0), 1);
      if (value === explodeAmount) return false;
      explodeAmount = value;
      explodedBounds = value > 0 ? explode.set(value) : (explode.set(0), null);
      return true;
    },
    /** The GSL concepts drawn (`xbfConcepts.js`): each `{ id, name, role, representation, parameters }`, by its part's id. */
    concepts: () => concepts.list().map(({ index, ...rest }) => ({ id: xbfElementId(index), ...rest })),
    /** Whether a concept reads its clock (GSL's `time`), and the clock itself, in seconds: true when it moved. */
    conceptsTimed: concepts.timed,
    setConceptTime: seconds => !disposed && concepts.setTime(seconds),
    /** Show a baked part as "exact", "concept" or "both"; true when that changed what is drawn. */
    setRepresentation(id, value) {
      if (disposed || !concepts.setRepresentation(parseXbfElementId(id)?.instance, value)) return false;
      applyVisibility();
      return true;
    },
    units: XBF_SCENE_UNITS,
    /** How many parts Parts colours: every placed instance its own. */
    partCount: instances.length,
    document,
    structure,
    version: document.version,
    /** Faces the mesher left without triangles, by prototype: reported, not drawn. */
    unmeshed,
    /** Parts whose materials' texture maps are not drawn, by prototype (the structure's `untextured`):
     * map names by material name; each part wears its material's scalar look. */
    untextured,
    triangleCount,
    /** The lighting of the regular modes (`sceneContract.js`): the engine's look's (`xbfLookRig`). */
    rig,
    /** The lighting under a surface look: X-ray's colour-only rig (`xbfLookXrayRig`), else `rig`. */
    rigFor(next) {
      return xbfLookXray(next) && next?.authored !== true ? xrayRig : rig;
    },
    // A part or face the document gave a material keeps its finish in the shaded modes and in
    // Preview, reflecting the scene's environment (the rig's in the regular modes, the studio's in
    // Preview); every other surface wears the look's finish over its colour. In the regular modes
    // that is the engine's look (`xbfLookSurface`): its plain finish, the colour of a surface
    // without a finish raised to its power, nothing graded; X-ray wears the look's colour-only
    // model (`xbfLookXraySurface`): no finish at all; photographic Render's look (`authored`) is
    // worn as any scene wears it.
    setSurfaceLook(next) {
      if (disposed) return;
      wearSelectionColors(next?.scheme);
      const regular = Boolean(next && lookSurface) && next.authored !== true;
      lastLook = next ? { ...next, authored: false } : null;
      if (regular) {
        const worn = xbfLookXray(next) ? xraySurface : lookSurface;
        lastLook.colorPower = worn.colorPower;
        lastLook.brdf = worn.brdf;
        if (worn.finishes === false) lastLook.finishes = false;
        lastLook.materialSettings = { ...next.materialSettings, ...worn.materialSettings };
      }
      surfaceStyle = next?.surface?.style === "hidden" || next?.surface?.style === "off" ? next.surface.style : "shaded";
      applySurfaces();
    },
    /** The edges the display mode draws (`resolveViewSettings`'s `edges`): on or off, through the surfaces or not, their ink. */
    setEdgeLook(next) {
      if (disposed) return;
      edgeLook = { enabled: next?.enabled !== false, visibility: next?.visibility === "all" ? "all" : "visible", color: next?.color || null };
      applyEdgeLook();
    },
    setClipPlanes(planes) {
      if (disposed) return;
      clipPlanes = Array.isArray(planes) ? planes : [];
      concepts.setClipPlanes(clipPlanes);
      look.setClipPlanes(clipPlanes);
      syncMaterialClipPlanes(hiddenDepth, clipPlanes);
      for (const line of XBF_EDGE_LINES) syncMaterialClipPlanes(lineMaterials[line], clipPlanes);
      for (const paint of Object.values(partLineMaterials)) syncMaterialClipPlanes(paint, clipPlanes);
      syncOverlayClipPlanes();
    },
    /** Whether `id` names an instance (`i3`) of this document. */
    hasPart: id => Boolean(instances[parseXbfElementId(id)?.instance]) && !parseXbfElementId(id)?.kind,
    /** An instance as a chip names it. */
    describePart(id) {
      const entry = instances[parseXbfElementId(id)?.instance];
      if (!entry) return null;
      return { name: entry.prototype.name || entry.instance.path, path: entry.instance.path, prototype: entry.instance.prototype };
    },
    /**
     * What a chip's card measures of instances (ids `i3`): the box they make where they stand
     * now, their volume from their triangles (approximate, as a STEP's is), and their mass in kg,
     * each volume by its material's density -- null when none has a material, `unweighed` the
     * instances without one. Null for none.
     */
    measureParts(ids) {
      const box = new THREE.Box3();
      let volume = 0;
      let mass = 0;
      let parts = 0;
      let unweighed = 0;
      for (const index of indicesOf(ids)) {
        const entry = instances[index];
        const placed = instanceBox(entry);
        if (placed) box.union(placed);
        const own = entry.surface.held.volume ??= xbfMeshVolume(entry.surface.part.mesh);
        volume += own;
        parts += 1;
        // Its mass: the volume (mm³) times its material's density (kg/m³).
        const density = finite(entry.prototype.material?.material?.density, 0);
        if (density > 0) mass += own * 1e-9 * density;
        else unweighed += 1;
      }
      if (!parts) return null;
      return { size: box.isEmpty() ? null : box.getSize(new THREE.Vector3()).toArray(), volume,
        mass: unweighed < parts ? mass : null, unweighed };
    },
    /** An element as a chip names it: its kind and ordinal, its class, its name, its part. */
    describeElement(id) {
      const parsed = parseXbfElementId(id);
      const entry = parsed && instances[parsed.instance];
      if (!entry || !parsed.kind || parsed.kind === "vertex") return null;
      const mesh = entry.surface.part.mesh;
      let edgeClass = "";
      if (parsed.kind === "edge") {
        const row = xbmEdgeRow(mesh, parsed.ordinal);
        if (row < 0) return null;
        edgeClass = XBF_EDGE_CLASS_NAMES[mesh.edges[row * 4 + 3]] || "";
      } else if (xbmFaceRow(mesh, parsed.ordinal) < 0) {
        return null;
      }
      const names = parsed.kind === "face" ? entry.prototype.faceNames : entry.prototype.edgeNames;
      return { id, kind: parsed.kind, ordinal: parsed.ordinal, instance: parsed.instance, key: String(entry.prototype.key),
        name: (names || {})[String(parsed.ordinal)] || "", edgeClass, path: entry.instance.path, partName: entry.prototype.name || "",
        matrix: entry.matrix };
    },
    /**
     * An element (`i3/face/12`, `i3/edge/4`, `i3/vertex/2`) whole, where its instance stands now
     * (the pose and Explode included), in the scene's coordinates (`xbfEntities.js`): a face's
     * surface (`{ kind: "face", surface }`, and its nodes as `points` where `points` is asked for), an
     * edge's polyline (`{ kind: "edge", points }`), a vertex's place (`{ kind: "vertex", point }`).
     * What Measure and Look at take an element as. Null for an id that names none.
     * @param {string} id
     * @param {{ points?: boolean }} [options]
     */
    elementGeometry(id, { points = false } = {}) {
      const parsed = parseXbfElementId(id);
      const entry = parsed && instances[parsed.instance];
      if (disposed || !entry || !parsed.kind) return null;
      const mesh = entry.surface.part.mesh;
      entry.group.updateWorldMatrix(true, false);
      const matrix = entry.group.matrixWorld.elements;
      if (parsed.kind === "vertex") {
        const at = xbfVertexPoint(mesh, parsed.ordinal);
        return at ? { kind: "vertex", id, point: placeXbfPoint(matrix, at) } : null;
      }
      if (parsed.kind === "edge") {
        const line = xbfEdgePolyline(mesh, parsed.ordinal);
        return line ? { kind: "edge", id, points: line.map(point => placeXbfPoint(matrix, point)) } : null;
      }
      // A face's surface is read once per part (every instance and version holding it shares it).
      const surfaces = entry.surface.part.hold("xbf:surfaces", () => new Map());
      if (!surfaces.has(parsed.ordinal)) surfaces.set(parsed.ordinal, xbfFaceSurface(mesh, parsed.ordinal));
      const surface = surfaces.get(parsed.ordinal);
      if (!surface) return null;
      const placed = { kind: "face", id, surface: placeXbfSurface(matrix, surface) };
      if (points) placed.points = (xbfFaceNodes(mesh, parsed.ordinal)?.points || []).map(point => placeXbfPoint(matrix, point));
      return placed;
    },
    /** The box, where they stand now, of what is shown: every part but the hidden ones and, while some are isolated, those alone. What Zoom to fit frames. */
    shownBounds() {
      const box = new THREE.Box3();
      for (const entry of instances) {
        if (!entry || hidden.has(entry.index) || dimmed(entry.index)) continue;
        const placed = instanceBox(entry);
        if (placed) box.union(placed);
      }
      return box.isEmpty() ? null : { min: box.min.toArray(), max: box.max.toArray() };
    },
    /** The box, in the scene's coordinates where they stand now, of instances and elements (ids `i3`, `i3/face/12`): what Zoom to selection frames. */
    selectionBounds(ids) {
      const box = new THREE.Box3();
      for (const id of ids) {
        const parsed = parseXbfElementId(id);
        const entry = parsed && instances[parsed.instance];
        if (!entry) continue;
        if (!parsed.kind) { const placed = instanceBox(entry); if (placed) box.union(placed); continue; }
        const mesh = entry.surface.part.mesh;
        const local = new THREE.Box3();
        if (parsed.kind === "face") {
          const row = xbmFaceRow(mesh, parsed.ordinal);
          if (row < 0) continue;
          const first = mesh.faces[row * 3 + 1], count = mesh.faces[row * 3 + 2];
          for (let at = first; at < first + count; at += 1) {
            const node = mesh.indices[at];
            local.expandByPoint(new THREE.Vector3(mesh.positions[node * 3], mesh.positions[node * 3 + 1], mesh.positions[node * 3 + 2]));
          }
        } else {
          const row = xbmEdgeRow(mesh, parsed.ordinal);
          if (row < 0) continue;
          const first = mesh.edges[row * 4 + 1], count = mesh.edges[row * 4 + 2];
          for (let at = first; at < first + count; at += 1) {
            local.expandByPoint(new THREE.Vector3(mesh.edgePoints[at * 3], mesh.edgePoints[at * 3 + 1], mesh.edgePoints[at * 3 + 2]));
          }
        }
        if (!local.isEmpty()) box.union(local.applyMatrix4(entry.group.matrixWorld));
      }
      return box.isEmpty() ? null : { min: box.min.toArray(), max: box.max.toArray() };
    },
    /** Light instances (ids `i3`): the part under the pointer and the parts picked, as a STEP lights its parts. */
    setHighlight({ hovered = [], selected = [] } = {}) {
      if (disposed) return;
      partInk = { hovered: hovered.filter(id => scene.hasPart(id)), selected: selected.filter(id => scene.hasPart(id)) };
      concepts.ink(indicesOf(partInk.hovered), indicesOf(partInk.selected));
      applySurfaces();
    },
    /**
     * The viewport the scene is shown in, as its screen-space lines' registry
     * (`registerScreenSpaceLineMaterial` / `unregisterScreenSpaceLineMaterial`, a viewer runtime's),
     * or null: every line material the scene holds moves to it, and every one it makes later is
     * registered with it, as a STEP scene's are.
     */
    setLineRegistry(registry) {
      const next = disposed ? null : registry || null;
      if (next === lineRegistry) return;
      for (const found of screenSpaceLineMaterials) lineRegistry?.unregisterScreenSpaceLineMaterial?.(found);
      lineRegistry = next;
      for (const found of screenSpaceLineMaterials) lineRegistry?.registerScreenSpaceLineMaterial?.(found);
    },
    /** How many screen-space line materials the scene holds now. */
    get screenSpaceLineMaterialCount() { return screenSpaceLineMaterials.size; },
    /** Light elements (ids `i3/face/12`): the one under the pointer and those picked. */
    setElementHighlight({ hovered = null, selected = [] } = {}) {
      if (disposed) return;
      overlay.hovered = hovered || null;
      overlay.selected = [...selected];
      applyOverlays();
    },
    /** Hide instances by id; every other is shown. */
    setHiddenParts(ids = []) {
      if (disposed) return;
      hidden.clear();
      for (const index of indicesOf(ids)) hidden.add(index);
      applyVisibility();
    },
    hiddenParts: () => [...hidden].map(index => xbfElementId(index)),
    /** Isolate instances by id (none: no isolation): every other is dimmed and out of reach. */
    setFocusedParts(ids = []) {
      if (disposed) return;
      focused.clear();
      for (const index of indicesOf(ids)) focused.add(index);
      applySurfaces();
    },
    /** The instance under the ray (the scene contract's pick): `{ id: "i3", point }`. */
    pick(ray) {
      if (disposed) return null;
      const hit = surfaceHit(ray);
      const concept = conceptHit(ray, hit);
      if (concept) return { id: concept.id, name: concept.name, point: concept.point };
      if (!hit) return null;
      const index = hit.object.userData.xbfInstance;
      return { id: xbfElementId(index), name: instances[index].prototype.name || instances[index].instance.path, point: hit.point.toArray() };
    },
    /**
     * What a STEP's Select takes under the pointer (as the STEP renderer's did): the face under
     * it is found first; the edge nearest the pointer
     * within `XBF_PICK_PIXELS` (a press's, `hover` a resting pointer's, `touch` a finger's) wins
     * over that face only when it is one of the face's own edges (`xbfFaceEdges`) and within the
     * face's priority distance -- an edge the face does not own loses to it, however near; with
     * no face under the pointer the edge is taken (a silhouette, an edge in Wireframe). Each only
     * where `faces` / `edges` say so and only on an instance whose elements can be picked
     * (`elements`: a set of instance indices, or null for every one); else, where `parts` says
     * so, the instance under it (`{ id: "i3", kind: null }`). `view` is the camera and the
     * viewport's size in CSS pixels, what "near on screen" is measured in; `pixels`, how near an
     * edge is taken in them, in place of a press's, a resting pointer's or a touch's.
     * @param {{ faces?: boolean, edges?: boolean, parts?: boolean, elements?: Set<number> | null, hover?: boolean, touch?: boolean, pixels?: number | null }} [options]
     * @returns {XbfHit | null}
     */
    pickElement(ray, view, { faces = true, edges = true, parts = false, elements = null, hover = false, touch = false, pixels: reachPixels = null } = {}) {
      if (disposed || !view?.camera) return null;
      const hit = surfaceHit(ray);
      // A concept has no face or edge to take: the part it is, whatever the filter picks.
      const concept = conceptHit(ray, hit);
      if (concept) return concept;
      const open = entry => !elements || elements.has(entry.index);
      const entry = hit ? instances[hit.object.userData.xbfInstance] : null;
      const faceOrdinal = entry && faces && open(entry) ? faceOf(entry, hit) : null;
      const face = faceOrdinal != null ? elementHit(entry, "face", faceOrdinal, hit.point) : null;
      let edge = null;
      if (edges) {
        const camera = view.camera;
        const pixels = reachPixels ?? (touch ? XBF_PICK_PIXELS.edgeTouch : hover ? XBF_PICK_PIXELS.edgeHover : XBF_PICK_PIXELS.edge);
        const sphere = new THREE.Box3(new THREE.Vector3(...bounds.min), new THREE.Vector3(...bounds.max)).getBoundingSphere(new THREE.Sphere());
        const distance = hit ? hit.distance : camera.getWorldPosition(new THREE.Vector3()).distanceTo(sphere.center) || 1;
        const perPixel = worldUnitsPerPixelAtDistance(camera, view.height, distance);
        const base = Math.max(sphere.radius * EDGE_REACH_PER_RADIUS, EDGE_REACH_MIN);
        const threshold = perPixel > 0 ? Math.min(base, perPixel * pixels) : base;
        const reach = { threshold, pixels, nearest: hit ? hit.distance : Infinity,
          allowance: Math.max(EDGE_OCCLUSION_MIN, threshold * EDGE_OCCLUSION_FACTOR) };
        const pointerAt = ray.at(Math.max(camera.near || 0, 1e-3) * 2, new THREE.Vector3())
          .applyMatrix4(new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse));
        const pointer = [(pointerAt.x * 0.5 + 0.5) * view.width, (-pointerAt.y * 0.5 + 0.5) * view.height];
        const reachSphere = new THREE.Sphere();
        for (const candidate of instances) {
          if (!reachable(candidate) || !open(candidate) || candidate.surface.held.box.isEmpty()) continue;
          candidate.surface.held.box.getBoundingSphere(reachSphere).applyMatrix4(candidate.group.matrixWorld);
          reachSphere.radius = reachSphere.radius * 1.05 + threshold;
          if (!ray.intersectsSphere(reachSphere)) continue;
          const near = nearestEdgeOnScreen(candidate, ray, view, reach, pointer);
          if (near && (!edge || (Math.abs(near.pixels - edge.pixels) > 0.25 ? near.pixels < edge.pixels
            : Math.abs(near.error - edge.error) > 1e-4 ? near.error < edge.error : near.distance < edge.distance))) edge = near;
        }
        if (edge && face) {
          const priority = touch ? XBF_PICK_PIXELS.edgeTouchOverFace : pixels;
          const owned = edge.instance === entry.index
            && faceEdges(entry.surface.held, entry.surface.part).get(faceOrdinal)?.has(edge.ordinal);
          if (!owned || edge.pixels > priority) edge = null;
        }
      }
      if (edge) {
        const { pixels: _pixels, error: _error, distance: _distance, ...found } = edge;
        return found;
      }
      if (face) return face;
      if (!hit || !parts) return null;
      return { id: xbfElementId(entry.index), kind: null, instance: entry.index, key: String(entry.prototype.key), ordinal: null,
        name: entry.prototype.name || entry.instance.path, point: hit.point.toArray(), path: entry.instance.path, partName: entry.prototype.name || "" };
    },
    /**
     * What a box takes under Select's Box select tool (`../viewer/boxSelect.js`), by a click's
     * rules (`pickElement`'s options): what is VISIBLE in the box. On an instance whose elements can
     * be picked, its faces (`faces`) and edges (`edges`); else, where `parts` says so, the instance.
     * A face or a part is visible where a ray of a grid over the box meets it first, or, where the grid
     * passed between it, a ray at one of up to `BOX_LOOKS` points of it in the box, spread over it
     * (`trianglePoints`: a sliver of it along a side of the box, thinner than the grid, among them); an
     * edge where no surface stands nearer than it. The box takes anything visible in it, touching it
     * even in part, whichever way it was drawn. `box` is in the viewport's CSS pixels, its top-left
     * (0, 0), as `view` measures them.
     * @param {{ left: number, top: number, right: number, bottom: number }} box
     * @param {{ faces?: boolean, edges?: boolean, parts?: boolean, elements?: Set<number> | null }} [options]
     * @returns {{ id: string, kind: "face" | "edge" | null, instance: number, key: string, ordinal: number | null }[]}
     */
    pickBox(box, view, { faces = true, edges = true, parts = false, elements = null } = {}) {
      if (disposed || !view?.camera || !(view.width > 0 && view.height > 0)) return [];
      const { camera, width, height } = view;
      camera.updateMatrixWorld();
      const project = new THREE.Matrix4().multiplyMatrices(camera.projectionMatrix, camera.matrixWorldInverse).elements;
      const ndc = new THREE.Vector2();
      const ray = new THREE.Raycaster();
      // The ray through a point of the view, and what it meets first.
      const castAt = (x, y) => {
        ray.setFromCamera(ndc.set((x / width) * 2 - 1, 1 - (y / height) * 2), camera);
        return ray.ray;
      };
      // A point of the part's frame on the screen, `behind` the eye or not.
      const projector = (world) => {
        const m = project, o = world.elements;
        return (x, y, z) => {
          const wx = o[0] * x + o[4] * y + o[8] * z + o[12], wy = o[1] * x + o[5] * y + o[9] * z + o[13], wz = o[2] * x + o[6] * y + o[10] * z + o[14];
          const w = m[3] * wx + m[7] * wy + m[11] * wz + m[15];
          if (!(w > 1e-9)) return { x: 0, y: 0, behind: true, wx, wy, wz };
          return { x: ((m[0] * wx + m[4] * wy + m[8] * wz + m[12]) / w + 1) * 0.5 * width,
            y: (1 - (m[1] * wx + m[5] * wy + m[9] * wz + m[13]) / w) * 0.5 * height, behind: false, wx, wy, wz };
        };
      };
      // What `surfaceHit` finds, to the last tie, but quick enough for the thousands of rays a box
      // casts. A ray tests only the meshes whose bounds it passes through, on the screen (`rect`) and
      // then along it (`enter`: where it enters the part's box, a hair wider, in the world's units,
      // its direction a unit one), nearest first, and stops at the first whose box it enters beyond
      // the nearest hit yet; each through its BVH (`../viewer/raycastBvh.js`), built here the first time
      // a ray needs it where the idle build has not reached it yet (three's own raycast tests every
      // triangle of a mesh). `targets` are `surfaceHit`'s meshes in its order. Of the hits the cut
      // keeps, the nearest, and of hits as near, the one three's stable sort by distance puts first:
      // the earlier mesh's, then the first in the order its raycast meets the mesh's triangles (`stockRank`).
      const targets = surfaceStyle === "off" ? [] : instances.filter(reachable).map((entry) => {
        const bounds = entry.surface.held.box;
        const pad = bounds.isEmpty() ? 0 : bounds.min.distanceTo(bounds.max) * 1e-6 + 1e-9;
        return { at: 0, mesh: entry.mesh, ready: false, enter: 0,
          rect: screenRect(projector(entry.mesh.matrixWorld), bounds),
          inverse: new THREE.Matrix4().copy(entry.mesh.matrixWorld).invert().elements,
          min: [bounds.min.x - pad, bounds.min.y - pad, bounds.min.z - pad], max: [bounds.max.x + pad, bounds.max.y + pad, bounds.max.z + pad] };
      });
      targets.forEach((target, at) => { target.at = at; });
      // The targets whose `rect` reaches each BOX_RAY_TILE-pixel tile of the view, made the first time a ray
      // asks: a ray in the view looks at its tile's, one outside it at every target.
      const columns = Math.max(1, Math.ceil(width / BOX_RAY_TILE)), rowCount = Math.max(1, Math.ceil(height / BOX_RAY_TILE));
      let tiles = null;
      const tileOf = (value, count) => Math.min(count - 1, Math.max(0, Math.floor(value / BOX_RAY_TILE)));
      const targetsAt = (x, y) => {
        if (!(x >= 0 && x < width && y >= 0 && y < height)) return targets;
        if (!tiles) {
          tiles = Array.from({ length: columns * rowCount }, () => []);
          for (const target of targets) {
            const rect = target.rect;
            if (rect && (rect[2] < 0 || rect[0] >= width || rect[3] < 0 || rect[1] >= height)) continue;
            const [left, right] = rect ? [tileOf(rect[0], columns), tileOf(rect[2], columns)] : [0, columns - 1];
            const [top, bottom] = rect ? [tileOf(rect[1], rowCount), tileOf(rect[3], rowCount)] : [0, rowCount - 1];
            for (let row = top; row <= bottom; row += 1) for (let column = left; column <= right; column += 1) tiles[row * columns + column].push(target);
          }
        }
        return tiles[Math.floor(y / BOX_RAY_TILE) * columns + Math.floor(x / BOX_RAY_TILE)];
      };
      const hits = [], near = [];
      // Where the ray (origin o, unit direction d) enters the target's box: its distance along it, or -1 where it misses.
      const entering = (target, ox, oy, oz, dx, dy, dz) => {
        const e = target.inverse;
        const origin = [e[0] * ox + e[4] * oy + e[8] * oz + e[12], e[1] * ox + e[5] * oy + e[9] * oz + e[13], e[2] * ox + e[6] * oy + e[10] * oz + e[14]];
        const towards = [e[0] * dx + e[4] * dy + e[8] * dz, e[1] * dx + e[5] * dy + e[9] * dz, e[2] * dx + e[6] * dy + e[10] * dz];
        let first = 0, last = Infinity;
        for (let axis = 0; axis < 3; axis += 1) {
          const from = origin[axis], step = towards[axis], low = target.min[axis], high = target.max[axis];
          if (step === 0) {
            if (from < low || from > high) return -1;
            continue;
          }
          let a = (low - from) / step, b = (high - from) / step;
          if (a > b) { const swap = a; a = b; b = swap; }
          if (a > first) first = a;
          if (b < last) last = b;
          if (first > last) return -1;
        }
        return first;
      };
      const before = (hit, at, best, bestAt) => hit.distance < best.distance || (hit.distance === best.distance
        && (at < bestAt || (at === bestAt && stockRank(targets[at].mesh, hit.faceIndex) < stockRank(targets[at].mesh, best.faceIndex))));
      const frontHit = (x, y) => {
        const cast = castAt(x, y);
        raycaster.ray.copy(cast);
        const { x: ox, y: oy, z: oz } = cast.origin, { x: dx, y: dy, z: dz } = cast.direction;
        near.length = 0;
        for (const target of targetsAt(x, y)) {
          const rect = target.rect;
          if (rect && !(x >= rect[0] && x <= rect[2] && y >= rect[1] && y <= rect[3])) continue;
          if (!target.mesh.layers.test(raycaster.layers)) continue;
          const enter = entering(target, ox, oy, oz, dx, dy, dz);
          if (enter < 0) continue;
          target.enter = enter;
          // Nearest first (an insertion: a ray passes through a few parts' boxes).
          let slot = near.length;
          while (slot > 0 && near[slot - 1].enter > enter) { near[slot] = near[slot - 1]; slot -= 1; }
          near[slot] = target;
        }
        let best = null, bestAt = -1;
        for (const target of near) {
          if (best && target.enter > best.distance * (1 + 1e-9)) break;
          const mesh = target.mesh;
          if (!target.ready) { target.ready = true; ensureGeometryBvh(mesh.geometry); }
          hits.length = 0;
          mesh.raycast(raycaster, hits);
          for (const hit of hits) {
            if (best && !before(hit, target.at, best, bestAt)) continue;
            if (!kept(hit.point)) continue;
            best = hit;
            bestAt = target.at;
          }
        }
        hits.length = 0;
        near.length = 0;
        return best;
      };
      const frontAt = (x, y) => {
        const hit = frontHit(x, y);
        if (!hit) return null;
        const entry = instances[hit.object.userData.xbfInstance];
        return { entry, hit, distance: hit.distance };
      };
      const open = entry => !elements || elements.has(entry.index);
      const takesElements = entry => (faces || edges) && open(entry);
      // The grid: the faces and the instances it meets first.
      const seenFaces = new Set(), seenParts = new Set();
      for (const sample of boxSamplePoints(box)) {
        const front = frontAt(sample.x, sample.y);
        if (!front) continue;
        seenParts.add(front.entry.index);
        if (faces && open(front.entry)) {
          const ordinal = faceOf(front.entry, front.hit);
          if (ordinal != null) seenFaces.add(xbfElementId(front.entry.index, "face", ordinal));
        }
      }
      let probes = 0;
      const taken = [];
      // A part's vertices on the screen, each once, as `projector(world)` puts them: x, y, and whether it is behind the eye.
      const onScreen = (world, positions) => {
        const m = project, o = world.elements;
        const count = Math.floor(positions.length / 3);
        const xs = new Float64Array(count), ys = new Float64Array(count), behind = new Uint8Array(count);
        for (let vertex = 0; vertex < count; vertex += 1) {
          const x = positions[vertex * 3], y = positions[vertex * 3 + 1], z = positions[vertex * 3 + 2];
          const wx = o[0] * x + o[4] * y + o[8] * z + o[12], wy = o[1] * x + o[5] * y + o[9] * z + o[13], wz = o[2] * x + o[6] * y + o[10] * z + o[14];
          const w = m[3] * wx + m[7] * wy + m[11] * wz + m[15];
          if (!(w > 1e-9)) { behind[vertex] = 1; continue; }
          xs[vertex] = ((m[0] * wx + m[4] * wy + m[8] * wz + m[12]) / w + 1) * 0.5 * width;
          ys[vertex] = (1 - (m[1] * wx + m[5] * wy + m[9] * wz + m[13]) / w) * 0.5 * height;
        }
        return { xs, ys, behind };
      };
      // An element's triangles on the screen (six numbers each), at most BOX_TRIANGLES_KEPT of them, every one past them dropped.
      const keepTriangle = (list, ax, ay, bx, by, cx, cy) => { if (list.length < BOX_TRIANGLES_KEPT * 6) list.push(ax, ay, bx, by, cx, cy); };
      // Whether an element the grid passed between shows in the box: a ray at any of up to BOX_LOOKS
      // points of its triangles in it, spread over them (a sliver along a side of the box among them,
      // `trianglePoints`). Past the ray budget it is not taken.
      const showsInside = (triangles, shows) => {
        const points = trianglePoints(box, triangles);
        const stride = Math.max(1, Math.ceil(points.length / BOX_LOOKS));
        for (let index = 0; index < points.length; index += stride) {
          if (probes >= BOX_PROBE_MAX) return false;
          probes += 1;
          if (shows(points[index])) return true;
        }
        return false;
      };
      for (const entry of instances) {
        if (!reachable(entry)) continue;
        entry.group.updateWorldMatrix(true, false);
        const at = projector(entry.group.matrixWorld);
        // Wholly off the box on the screen, and met by no ray of the grid: nothing of it can be taken
        // (no triangle, edge or vertex of it is in the box), and it costs no ray.
        const rect = screenRect(at, entry.surface.held.box);
        if (rect && !seenParts.has(entry.index)
          && (rect[0] > box.right || rect[2] < box.left || rect[1] > box.bottom || rect[3] < box.top)) continue;
        const mesh = entry.surface.part.mesh;
        const key = String(entry.prototype.key);
        if (takesElements(entry)) {
          if (faces && surfaceStyle !== "off") {
            // Each face touching the box, with its triangles there (none for one the grid has met).
            const rows = triangleFaces(entry.surface.held, entry.surface.part);
            const touched = new Map();
            const index = mesh.indices;
            const { xs, ys, behind } = onScreen(entry.group.matrixWorld, mesh.positions);
            const ids = [];
            for (let triangle = 0; triangle * 3 + 2 < index.length; triangle += 1) {
              const row = rows[triangle] ?? -1;
              if (row < 0) continue;
              const id = ids[row] ??= xbfElementId(entry.index, "face", mesh.faces[row * 3]);
              if (touched.has(id) && seenFaces.has(id)) continue;
              const a = index[triangle * 3], b = index[triangle * 3 + 1], c = index[triangle * 3 + 2];
              if (behind[a] || behind[b] || behind[c]) continue;
              const ax = xs[a], ay = ys[a], bx = xs[b], by = ys[b], cx = xs[c], cy = ys[c];
              if (!triangleTouchesBox(box, ax, ay, bx, by, cx, cy)) continue;
              if (!touched.has(id)) touched.set(id, []);
              if (!seenFaces.has(id)) keepTriangle(touched.get(id), ax, ay, bx, by, cx, cy);
            }
            const faceAt = (point, id) => {
              const front = frontAt(point.x, point.y);
              return Boolean(front) && front.entry === entry && xbfElementId(entry.index, "face", faceOf(entry, front.hit)) === id;
            };
            for (const [id, inBox] of touched) {
              if (seenFaces.has(id) || showsInside(inBox, point => faceAt(point, id))) taken.push({ id, kind: "face", instance: entry.index, key, ordinal: parseXbfElementId(id).ordinal });
            }
          }
          if (edges) {
            // Each edge with a stretch of it in the box: visible where no surface stands nearer.
            const points = mesh.edgePoints, table = mesh.edges;
            const world = new THREE.Vector3();
            // Whether an edge shows at a point of it on the screen: kept by the cut, no surface nearer.
            const edgeShows = (spot) => {
              world.set(spot.wx, spot.wy, spot.wz);
              if (!kept(world)) return false;
              const front = frontHit(spot.x, spot.y);
              const depth = ray.ray.origin.distanceTo(world);
              const allowance = Math.max(1e-6, (worldUnitsPerPixelAtDistance(camera, height, depth) || 0) * BOX_EDGE_OCCLUSION_PIXELS);
              return !front || front.distance + allowance >= depth;
            };
            for (let row = 0; row < table.length / 4; row += 1) {
              const first = table[row * 4 + 1], count = table[row * 4 + 2];
              const looks = [];
              // Each point once: a segment's start is the one before's end.
              let b = null;
              for (let point = first; point + 1 < first + count && looks.length < BOX_EDGE_LOOKS * 4; point += 1) {
                const a = b ?? at(points[point * 3], points[point * 3 + 1], points[point * 3 + 2]);
                b = at(points[point * 3 + 3], points[point * 3 + 4], points[point * 3 + 5]);
                const span = a.behind || b.behind ? null : segmentInBox(box, a.x, a.y, b.x, b.y);
                if (!span) continue;
                // The middle of the stretch in the box: a long edge across it may have no end in it.
                const t = (span[0] + span[1]) / 2;
                const lerp = axis => points[point * 3 + axis] + (points[point * 3 + 3 + axis] - points[point * 3 + axis]) * t;
                looks.push(at(lerp(0), lerp(1), lerp(2)));
              }
              if (!looks.length) continue;
              const stride = Math.max(1, Math.floor(looks.length / BOX_EDGE_LOOKS));
              let visible = false;
              for (let look = 0; look < looks.length && probes < BOX_PROBE_MAX && !visible; look += stride) {
                world.set(looks[look].wx, looks[look].wy, looks[look].wz);
                if (!kept(world)) continue;
                probes += 1;
                visible = edgeShows(looks[look]);
              }
              if (visible) taken.push({ id: xbfElementId(entry.index, "edge", table[row * 4]), kind: "edge", instance: entry.index, key, ordinal: table[row * 4] });
            }
          }
          continue;
        }
        if (!parts || surfaceStyle === "off") continue;
        let visible = seenParts.has(entry.index);
        if (!visible) {
          // Its triangles in the box, for one the grid passed between.
          const index = mesh.indices, inBox = [];
          const { xs, ys, behind } = onScreen(entry.group.matrixWorld, mesh.positions);
          for (let triangle = 0; triangle * 3 + 2 < index.length; triangle += 1) {
            const a = index[triangle * 3], b = index[triangle * 3 + 1], c = index[triangle * 3 + 2];
            if (behind[a] || behind[b] || behind[c]) continue;
            const ax = xs[a], ay = ys[a], bx = xs[b], by = ys[b], cx = xs[c], cy = ys[c];
            if (triangleTouchesBox(box, ax, ay, bx, by, cx, cy)) keepTriangle(inBox, ax, ay, bx, by, cx, cy);
          }
          visible = showsInside(inBox, point => frontAt(point.x, point.y)?.entry === entry);
        }
        if (visible) taken.push({ id: xbfElementId(entry.index), kind: null, instance: entry.index, key, ordinal: null });
      }
      return taken;
    },
    /**
     * A second scene of the same document (the viewer's Preview beside its editor): its own
     * objects and materials over the same part geometry, which the document keeps.
     */
    createSibling() {
      const sibling = createXbfScene(THREE, document);
      sibling.setHiddenParts(scene.hiddenParts());
      for (const { id, role, representation } of scene.concepts()) {
        if (role === "baked") sibling.setRepresentation(id, representation);
      }
      return sibling;
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      root.removeFromParent();
      for (const object of [...overlayObjects.values(), ...partOutlines.values()]) dropOverlay(object);
      overlayObjects.clear();
      concepts.dispose();
      partOutlines.clear();
      for (const found of screenSpaceLineMaterials) lineRegistry?.unregisterScreenSpaceLineMaterial?.(found);
      screenSpaceLineMaterials.clear();
      lineRegistry = null;
      ink.dispose();
      look.dispose();
      for (const found of materials.values()) found.dispose();
      for (const found of Object.values(lineMaterials)) found.dispose();
      for (const found of Object.values(partLineMaterials)) found.dispose();
      hiddenDepth.dispose();
      fillMaterial.dispose();
      hoverFillMaterial.dispose();
      for (const geometry of ownedGeometries) releaseGeometry(geometry);
    }
  };
  applyEdgeLook();
  return scene;
}
