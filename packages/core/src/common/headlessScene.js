// A GLB, an STL, a 3MF, a robot description (URDF, SRDF) or an engine document on the OCCT
// parity bench's headless page, as the SCENE ITS VIEWER RENDERER DRAWS. There is one builder per file
// family and it lives in this package so that both hosts call it: the viewer's renderers
// (`@cad/ui` renderers/mesh and robot) and this stage. A snapshot of those files
// therefore cannot show something the viewer does not — the same loader reads the file,
// the same builder makes the scene, the same look (`resolveSceneSurfaceLook`) dresses it
// and the same pose poses it. What is this stage's own is only what a still has and a
// viewport does not: the camera fit, the studio set up once per output, and PNG encoding
// (`renderMeshScene.js`).
//
// A STEP is drawn as the engine document it opens as (the xbf family below), as the viewer draws it.

import { disposeGlbDocument } from "../lib/render/glbMeshData.js";
import { createGlbScene } from "../lib/render/glbScene.js";
import { loadMeshDocument } from "../lib/render/meshDocument.js";
import { buildMeshScene } from "../lib/render/meshScene.js";
import { loadRobotDocument } from "../lib/urdf/loadRobot.js";
import { createRobotScene } from "../lib/urdf/robotScene.js";
import { isKitScene, sceneFramingBounds } from "../lib/viewer/sceneContract.js";
import { createViewCoreAt } from "../lib/xbf/viewCore.js";
import { ENGINE_LOOK } from "../lib/xbf/look.generated.js";
import { loadXbfDocument } from "../lib/xbf/xbfDocument.js";
import { xbfLookOf } from "../lib/xbf/xbfLook.js";
import { createXbfScene } from "../lib/xbf/xbfScene.js";
import { resolveSceneSurfaceLook } from "./sceneSettings.js";

function jobKind(job) {
  return String(job?.resolved?.kind || job?.kind || "").trim().toLowerCase();
}

function jobUrl(job) {
  const url = String(job?.url || job?.resolved?.url || "").trim();
  if (!url) throw new Error(`a ${jobKind(job).toUpperCase()} render job needs resolved.url`);
  return url;
}

function jobFile(job) {
  return String(job?.resolved?.inputPath || job?.url || job?.resolved?.url || "the file");
}

/**
 * A mesh file's or a robot's job, read as the viewer reads it: its document (`CadDocument`) as the engine at
 * `resolved.url`'s origin reads it, by its file's absolute path (`GET /api/documents?path=`, `resolved.inputPath`), its
 * files read by the names that read lists (`GET /api/documents/<id>/file?name=`).
 */
async function jobFileDocument(job) {
  const path = String(job?.resolved?.inputPath || "").trim();
  if (!path) throw new Error(`a ${jobKind(job).toUpperCase()} render job names its file by resolved.inputPath`);
  const origin = new URL(jobUrl(job)).origin;
  const answer = await fetch(`${origin}/api/documents?path=${encodeURIComponent(path)}`, { cache: "no-store" });
  if (!answer.ok) throw new Error(`${path}: the engine answered ${answer.status}`);
  const read = await answer.json();
  return { ...read, files: Array.isArray(read.files) ? read.files : [],
    async read(name, { signal } = {}) {
      const response = await fetch(`${origin}/api/documents/${encodeURIComponent(read.id)}/file?name=${encodeURIComponent(name)}`, { signal, cache: "no-store" });
      if (!response.ok) throw new Error(`${name}: the engine answered ${response.status}`);
      return new Uint8Array(await response.arrayBuffer());
    } };
}

const GLB_FAMILY = Object.freeze({
  name: "glb",
  // The native document the mesh renderer's reader loads of a GLB: never kept, one owner.
  load: async job => (await loadMeshDocument(await jobFileDocument(job))).glb,
  build: (THREE, document) => createGlbScene(THREE, document),
  release: document => disposeGlbDocument(document)
});

const MESH_FAMILY = Object.freeze({
  name: "mesh",
  // The decode the mesh renderer's reader loads of an STL or a 3MF.
  load: async job => (await loadMeshDocument(await jobFileDocument(job))).meshData,
  build(THREE, meshData, job) {
    const scene = buildMeshScene(THREE, meshData);
    // The viewer's "No geometry to display": a file that parses to no triangles is not a picture.
    if (!scene) throw new Error(`${jobFile(job)} holds no triangles to draw`);
    return scene;
  },
  release: () => {}
});

const ROBOT_FAMILY = Object.freeze({
  name: "robot",
  // The robot the robot renderer's reader loads: its files resolved in the page, and every mesh its visuals name.
  load: async job => loadRobotDocument(await jobFileDocument(job)),
  build(THREE, robot, job) {
    const scene = createRobotScene(THREE, robot);
    // Where the viewer OPENS this robot, with the joints the request names on top: one
    // write through the one path a pose takes (the scene's joint matrices).
    scene.setControlValues(job?.resolved?.controls);
    // The parts a person hid in the viewer, as a Quick Edit's view names them (`selection.hide`).
    const hidden = hiddenPartsOf(job);
    if (hidden.length) {
      const unknown = hidden.filter(id => !scene.hasComponent(id));
      if (unknown.length) {
        scene.dispose();
        throw new Error(`selection.hide names no part of ${jobFile(job)}: ${unknown.join(", ")}. Its parts: ${robot.parts.map(part => part.id).join(", ")}`);
      }
      scene.setHiddenPartIds(hidden);
    }
    return scene;
  },
  release: () => {}
});

// The view core of this page: its module beside the page (`cad-occt/`), as the viewer's.
let headlessCore = null;
// The look, by the engine that serves the job's document: the viewer's record of it (`ENGINE_LOOK`) and its environment
// image, which this page's build does not hold, read from that engine (`GET /api/v1/look/environment`) once.
const looks = new Map();
function headlessLook(url) {
  const base = new URL(url).origin;
  if (!looks.has(base)) {
    const made = fetch(`${base}/api/v1/look/environment`).then(async (response) => {
      if (!response.ok) throw new Error(`the look's environment: the engine answered ${response.status}`);
      return xbfLookOf(ENGINE_LOOK, await response.arrayBuffer());
    });
    made.catch(() => looks.delete(base));
    looks.set(base, made);
  }
  return looks.get(base);
}
/**
 * The job's document as the reader takes every document (`CadDocument`): its one file, the bytes the engine that
 * serves it sends at the job's URL (`<url>/source`), named by the job's file.
 */
function jobDocument(job) {
  const url = jobUrl(job);
  const name = String(job?.resolved?.inputPath || "document.xbf").split(/[\\/]/).pop();
  return {
    id: name, kind: /\.(?:step|stp)$/i.test(name) ? "step" : "xbf", name, version: "", files: [{ name, size: 0, version: "" }],
    async read(_name, { signal } = {}) {
      const response = await fetch(`${url}/source`, { signal, cache: "no-store" });
      if (!response.ok) throw new Error(`${name}: the engine answered ${response.status}`);
      return new Uint8Array(await response.arrayBuffer());
    },
  };
}
const XBF_FAMILY = Object.freeze({
  name: "xbf",
  // The document the xbf renderer loads (its reader, `loadXbfDocument`): its `.xbf`, read from the engine that serves it
  // (`resolved.url`), and its structure and part buffers derived by the view core.
  load: job => loadXbfDocument(jobDocument(job), {
    core: headlessCore || (headlessCore = createViewCoreAt({ origin: globalThis.location?.origin || "" })),
    look: () => headlessLook(jobUrl(job)) }),
  build: (THREE, document) => createXbfScene(THREE, document),
  release: document => document.release()
});

function hiddenPartsOf(job) {
  const hide = job?.selection?.hide ?? job?.resolved?.selection?.hide;
  return Array.isArray(hide) ? hide.map(String) : [];
}

const FAMILY_BY_KIND = Object.freeze({
  glb: GLB_FAMILY,
  stl: MESH_FAMILY,
  "3mf": MESH_FAMILY,
  urdf: ROBOT_FAMILY,
  srdf: ROBOT_FAMILY,
  // The engine's document, a model's (and a STEP, which opens as one).
  xbf: XBF_FAMILY
});

/**
 * The family whose shared builder draws this job's file, or null for a STEP model (and for
 * anything that is not a file family: the caller refuses it).
 *
 * @returns {{ name: string, load: Function, build: Function, release: Function } | null}
 */
export function headlessSceneFamily(job) {
  return FAMILY_BY_KIND[jobKind(job)] || null;
}

/**
 * What a scene wears on this stage, from the job's resolved scene settings: the viewer's look
 * (`resolveSceneSurfaceLook`, the one the viewport resolves) and its shadow rule (the scene takes
 * shadows while the lighting is on), and for a scene with CAD edges of its own the edges the mode
 * draws (`edges`, the view's: the xbf renderer hands its scene the same).
 */
export function headlessSceneDress(sceneSettings) {
  return {
    look: resolveSceneSurfaceLook({
      themeSettings: sceneSettings.theme,
      displaySettings: sceneSettings.display,
      renderMode: sceneSettings.render.enabled,
      renderConfiguration: sceneSettings.render.configuration
    }),
    receiveShadows: sceneSettings.view.lighting.enabled === true,
    edges: sceneSettings.view.edges
  };
}

function worldBox(THREE, object) {
  const box = new THREE.Box3().setFromObject(object, false);
  return box.isEmpty() ? null : { min: box.min.toArray(), max: box.max.toArray() };
}

// The name a builder gives what it drew: a GLB node's authored name (GLTFLoader keeps it in
// `userData.name`, up the node's parents), else the mesh's own name.
function displayName(object) {
  for (let current = object; current; current = current.parent) {
    const name = String(current.userData?.name || "").trim();
    if (name) return name;
  }
  return String(object.name || "");
}

// Its identity: a robot part's id, a node's CAD occurrence (up its parents), else its name.
function partIdentity(object) {
  if (object.userData?.partId) return String(object.userData.partId);
  for (let current = object; current; current = current.parent) {
    const occurrence = String(current.userData?.cadOccurrenceId || "").trim();
    if (occurrence) return occurrence;
  }
  return String(object.name || "");
}

/**
 * A family's scene as the headless stage holds it: dressed exactly as the viewer's viewport
 * dresses a scene it adopts (the look first, then shadow reception, `ShellViewport`), and
 * exposing what `renderModel`/`captureModel` read of any model. The scene is its builder's; this
 * adds nothing to it and owns it from here (`dispose()`).
 *
 * @param {typeof import("three")} THREE
 * @param {import("../lib/viewer/sceneContract.js").KitScene} scene  A family builder's scene.
 * @param {{ look: object | null, receiveShadows: boolean }} dress  `headlessSceneDress`.
 */
export function headlessSceneModel(THREE, scene, { look = null, receiveShadows = false, edges = null } = {}) {
  if (!isKitScene(scene)) {
    throw new Error("the headless stage holds a family's scene: { object3D, bounds, dispose() } (lib/viewer/sceneContract.js)");
  }
  scene.setSurfaceLook?.(look);
  if (edges) scene.setEdgeLook?.(edges);
  if (scene.setShadowReception) scene.setShadowReception(receiveShadows);
  else scene.object3D.traverse((object) => { if (object.isMesh) object.receiveShadow = receiveShadows; });
  const meshes = [];
  scene.object3D.traverse((object) => { if (object.isMesh) meshes.push(object); });
  const model = {
    scene,
    // The look it wears, which the stage asks its rig for (`sceneRig.js`'s `sceneRigFor`).
    look,
    root: scene.object3D,
    get bounds() { return scene.bounds; },
    get restBounds() { return sceneFramingBounds(scene); },
    keepsAuthoredFinish: scene.keepsAuthoredFinish === true,
    // What the still's tight frame fits on and what its mesh count counts: every mesh drawn.
    displayRecords: meshes.map(mesh => ({ mesh })),
    // What the near/far fit may place objects by; a family scene that names none is fitted on its box.
    placedObjects: () => scene.placedObjects?.() || [],
    // A family scene is posed once, as it is built; an output has nothing more to pose.
    update: () => model,
    // `--mode list`: what the scene drew, one row per mesh, placed as posed.
    listParts() {
      scene.object3D.updateMatrixWorld(true);
      return meshes.map((mesh) => {
        const position = mesh.geometry?.getAttribute?.("position");
        const index = mesh.geometry?.getIndex?.();
        const vertexCount = position?.count || 0;
        return {
          id: partIdentity(mesh),
          name: displayName(mesh),
          vertexCount,
          triangleCount: Math.floor((index ? index.count : vertexCount) / 3),
          bounds: worldBox(THREE, mesh)
        };
      });
    },
    dispose: () => scene.dispose()
  };
  return model;
}
