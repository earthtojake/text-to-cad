import { scheduleRuntimeRaycastBvh } from "../viewer/raycastBvh.js";
import { createSceneHighlight } from "../viewer/sceneHighlight.js";
import { UNITLESS_SCENE_UNITS, threeMfSceneUnits } from "../viewer/sceneUnits.js";
import { createSurfaceLook } from "../viewer/surfaceLook.js";
import { buildMeshObjects } from "./meshObjects.js";
import { releaseGeometry, shareGeometry } from "./sharedGeometry.js";

function boundsOf(THREE, objects) {
  const box = new THREE.Box3();
  for (const { geometry } of objects) {
    if (!geometry.boundingBox) geometry.computeBoundingBox();
    box.union(geometry.boundingBox);
  }
  if (box.isEmpty()) return { min: [0, 0, 0], max: [0, 0, 0] };
  return { min: box.min.toArray(), max: box.max.toArray() };
}

/**
 * A mesh file's scene (`../viewer/sceneContract.js`): one `Mesh` per object of the
 * file, and nothing else. STL and colour-only 3MF objects wear the viewer's surface
 * in Solid and the studio's in Render. A 3MF can also author metallicness/roughness
 * display properties, kept in both, and base-colour alpha, kept under every look.
 * An object without a source colour is marked
 * `userData.cadSourceColor = false` and takes the viewer's surface colour.
 *
 * @param {typeof import("three")} THREE
 * @param {import("./meshObjects.js").MeshObject[]} objects  `buildMeshObjects`.
 *   The scene owns their geometries from here on (a sibling's share its source's: `createSibling`).
 * @param {{ units?: import("../viewer/sceneUnits.js").SceneUnits, name?: string }} [options]  What the file measures in,
 *   and the name of an STL's one unnamed body (the file's: its single row in the view's panel).
 * @returns {import("../viewer/sceneContract.js").KitScene & { meshCount: number }}
 *   A 3MF's objects (those with a `path`) are picked, named and lit by their place in its build:
 *   `o2.1`, the second build item's first component, as a STEP names an occurrence.
 */
export function createMeshScene(THREE, objects, { units = UNITLESS_SCENE_UNITS, name = "" } = {}) {
  const root = new THREE.Group();
  root.name = "mesh-document";
  const materials = objects.map((object) => {
    const opacity = Number.isFinite(object.opacity) ? object.opacity : 1;
    const material = new THREE.MeshPhysicalMaterial({ color: object.color || 0xffffff, side: THREE.DoubleSide,
      ...object.finish, opacity, transparent: opacity < 1, depthWrite: opacity >= 1 });
    material.userData.cadSourceColor = Boolean(object.color);
    if (object.finish) material.userData.cadAuthoredFinish = true;
    const mesh = new THREE.Mesh(object.geometry, material);
    mesh.name = object.name;
    mesh.castShadow = true;
    // Where "Color by part" deals this object its palette colour.
    mesh.userData.cadFillIndex = object.paletteIndex;
    // A 3MF's object by its place in the build (`o2.1`); an STL's body by its number (`b3`, `stlBodies.js`).
    mesh.userData.objectPath = object.path ? `o${object.path.join(".")}` : `b${object.body || root.children.length + 1}`;
    // What Annotate hangs a mark on, here and in a snapshot (`annotation.js`): the object or body a pick names.
    mesh.userData.partId = mesh.userData.objectPath;
    root.add(mesh);
    return material;
  });
  const look = createSurfaceLook(THREE, root);
  const ink = createSceneHighlight(THREE, look);
  const bounds = boundsOf(THREE, objects);
  // A 3MF's objects, by their place in the build; an object of several materials is several meshes.
  const records = root.children.map(mesh => ({ mesh }));
  const byPath = new Map();
  for (const record of records) {
    const path = record.mesh.userData.objectPath;
    if (path) byPath.set(path, [...(byPath.get(path) || []), record]);
  }
  const pickable = records.filter(record => record.mesh.userData.objectPath).map(record => record.mesh);
  // A name several objects share is told apart by the object's place.
  const nameCounts = new Map();
  for (const [path, [{ mesh }]] of byPath) nameCounts.set(mesh.name || path, (nameCounts.get(mesh.name || path) || 0) + 1);
  // An object the file left unnamed has only its reader's stand-in ("3mf:2"): it is named by its place.
  // An STL's one body, unnamed, is named for the file (`name`); one of several unnamed, by its number.
  const objectName = (path, given) => (path.startsWith("b") ? given || (byPath.size === 1 && name) || `Body ${path.slice(1)}`
    : !given || /^3mf:\d+$/.test(given) ? `Object ${path}` : nameCounts.get(given) > 1 ? `${given} (${path})` : given);
  if (pickable.length) scheduleRuntimeRaycastBvh({ displayRecords: records }, { deferUntilRaycast: true });
  const raycaster = new THREE.Raycaster();
  let lastLook = null;
  let clipPlanes = [];
  let highlight = { hovered: [], selected: [] };
  // What a person hid, and what they isolated (every other object left out): by place, as a pick names them.
  const hidden = new Set();
  const focused = new Set();
  const shown = path => !hidden.has(path) && (!focused.size || focused.has(path));
  // A left-out object is drawn by no camera and reached by no ray (its layers none), its own mesh kept where it is.
  const applyVisibility = () => { for (const { mesh } of records) mesh.layers.mask = shown(mesh.userData.objectPath) ? 1 : 0; };
  const known = ids => (Array.isArray(ids) ? ids : []).map(String).filter(path => byPath.has(path));
  const recordsFor = paths => paths.filter(shown).flatMap(path => byPath.get(path) || []);
  const applyHighlight = () => ink.apply(lastLook, { hovered: recordsFor(highlight.hovered), selected: recordsFor(highlight.selected) }, clipPlanes);
  const boxOf = paths => {
    const box = new THREE.Box3();
    for (const path of paths) if (shown(path)) for (const { mesh } of byPath.get(path) || []) box.union(new THREE.Box3().setFromObject(mesh, true));
    return box.isEmpty() ? null : { min: box.min.toArray(), max: box.max.toArray() };
  };
  let disposed = false;
  return {
    meshCount: objects.length,
    ...(objects.some(object => object.finish) ? { keepsAuthoredFinish: true } : {}),
    object3D: root,
    bounds,
    restBounds: bounds,
    units,
    // Use the studio's fallback for ordinary mesh objects; marked 3MF finishes
    // retain their own PBR channels through surfaceLook's authored-finish branch.
    setSurfaceLook(next) {
      if (disposed) return;
      lastLook = next ? { ...next, authored: false } : null;
      applyHighlight();
    },
    setClipPlanes(planes) {
      if (disposed) return;
      clipPlanes = Array.isArray(planes) ? planes : [];
      look.setClipPlanes(clipPlanes);
    },
    /** The file's objects as the view's panel lists them, one row each in build order (`{ id, label, part, children }`): a 3MF's objects, an STL's bodies. */
    nodeTree: [...byPath.keys()].map(path => ({ id: path, label: objectName(path, byPath.get(path)[0].mesh.name), part: path, children: [] })),
    /** Whether `path` (`o2.1`, an STL's `b3`) is an object of this file. */
    hasPart: path => byPath.has(path),
    /** A 3MF object's name alone, as its chip says it, counting nothing: the hover tip's. "" for none. */
    nameOf(path) {
      const records = byPath.get(path);
      return records ? objectName(path, records[0].mesh.name) : "";
    },
    /** A 3MF object, as Quick Edit's chip says it: its name, and its place in the build. */
    describePart(path) {
      const records = byPath.get(path);
      if (!records) return null;
      const places = path.slice(1).split(".");
      const count = records.reduce((sum, { mesh }) => sum + Math.floor((mesh.geometry.index?.count ?? mesh.geometry.getAttribute("position").count) / 3), 0);
      // An STL's body has no place in a build: its number and its triangles.
      if (path.startsWith("b")) return { name: objectName(path, records[0].mesh.name), facts: [
        { label: "Body", key: "part.body", value: `${places[0]} of ${byPath.size}` },
        { label: "Triangles", key: "part.triangles", value: count.toLocaleString("en-US") }
      ] };
      return { name: objectName(path, records[0].mesh.name), facts: [
        { label: "Build item", key: "part.buildItem", value: places.length > 1 ? `${places[0]}, component ${places.slice(1).join(".")}` : places[0] },
        { label: "Triangles", key: "part.triangles", value: count.toLocaleString("en-US") }
      ] };
    },
    /** The box, where they stand now, of the shown 3MF objects or STL bodies among `paths`: what Zoom to selection frames. */
    selectionBounds: paths => boxOf(paths),
    /** The box of what is shown now, hidden objects left out and an isolated one alone: what Zoom to fit frames. */
    shownBounds: () => boxOf([...byPath.keys()]),
    /** Leave out objects by place (`o2.1`, `b3`); none shows them all. A place the file has not is ignored. */
    setHiddenParts(ids) {
      if (disposed) return;
      hidden.clear();
      for (const path of known(ids)) hidden.add(path);
      applyVisibility();
      applyHighlight();
    },
    hiddenParts: () => [...hidden],
    /** Isolate objects by place: every other is left out, and out of reach. None: no isolation. */
    setFocusedParts(ids) {
      if (disposed) return;
      focused.clear();
      for (const path of known(ids)) focused.add(path);
      applyVisibility();
      applyHighlight();
    },
    /** Light 3MF objects: `hovered` and `selected` are their places. */
    setHighlight({ hovered = [], selected = [] } = {}) {
      if (disposed) return;
      highlight = { hovered: hovered.filter(path => byPath.has(path)), selected: selected.filter(path => byPath.has(path)) };
      applyHighlight();
    },
    // The object (a 3MF's) or body (an STL's) under the ray, and the point hit.
    pick(ray) {
      if (disposed || !pickable.length) return null;
      raycaster.ray.copy(ray);
      // The first surface Clip has not cut away.
      const hit = raycaster.intersectObjects(pickable, false).find(candidate => shown(candidate.object.userData.objectPath)
        && clipPlanes.every(plane => plane.distanceToPoint(candidate.point) >= 0));
      if (!hit) return null;
      const path = hit.object.userData.objectPath;
      return { id: path, name: objectName(path, hit.object.name), point: hit.point.toArray() };
    },
    /**
     * A second scene of the same file (the viewer's Preview beside its editor): its own meshes,
     * materials and look over this scene's geometry (`sharedGeometry.js`). This scene stays the
     * geometry's owner, so the sibling is disposed first.
     */
    createSibling() {
      return createMeshScene(THREE, objects.map(object => ({ ...object, geometry: shareGeometry(THREE, object.geometry) })), { units, name });
    },
    dispose() {
      if (disposed) return;
      disposed = true;
      root.removeFromParent();
      ink.dispose();
      look.dispose();
      for (const material of materials) material.dispose();
      for (const { geometry } of objects) releaseGeometry(geometry);
    }
  };
}

/**
 * An STL's or a 3MF's scene from its decode (`meshDocument.js`'s `loadMeshDocument`), or null when the
 * file holds no triangles. The ONE builder of a mesh file's scene: the viewer's mesh
 * renderer and the parity page's headless stage both call it, so neither can draw an
 * STL or a 3MF the other does not.
 *
 * @param {typeof import("three")} THREE
 * @param {object} meshData  `buildMeshDataFromStlBuffer` / `buildMeshDataFrom3MfBuffer` output.
 * @param {{ name?: string }} [options]  `name`: the file's, which an STL's one unnamed body takes (its single row).
 */
export function buildMeshScene(THREE, meshData, { name = "" } = {}) {
  const objects = buildMeshObjects(THREE, meshData);
  // A 3MF says the unit its numbers are in; an STL says none.
  const units = meshData?.unit ? threeMfSceneUnits(meshData.unit) : UNITLESS_SCENE_UNITS;
  return objects.length ? createMeshScene(THREE, objects, { units, name }) : null;
}
