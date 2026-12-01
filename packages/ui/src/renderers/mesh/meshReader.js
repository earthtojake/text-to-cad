import * as THREE from "three";
import { loadMeshDocument } from "@cad/core/lib/render/meshDocument.js";
import { createGlbScene } from "@cad/core/lib/render/glbScene.js";
import { disposeGlbDocument } from "@cad/core/lib/render/glbMeshData.js";
import { buildMeshScene } from "@cad/core/lib/render/meshScene.js";

/** What the page says of a mesh file before its reader has said anything: its read. */
export const MESH_OPENING = Object.freeze({ phase: "read", label: "Reading model", done: 0, total: 0, determinate: false });
const LOADING = Object.freeze({ phase: "geometry", label: "Loading geometry", done: 0, total: 1, determinate: true });

/**
 * The mesh family's reader (`DocumentReader`, `../workspace/document.ts`): an STL, a 3MF or a GLB (`CadDocument`,
 * whatever its backend), its bytes read from its document and decoded by core (`loadMeshDocument`: an STL in the STL
 * worker where there is one, a GLB with the files it names beside it, each by its name among the document's files) and
 * drawn as one scene: an STL's or a 3MF's triangles by `buildMeshScene` (an object a part; an STL's bodies are split
 * after it is on screen, by the renderer), a GLB's native scene by `createGlbScene`. Its value says what differs by
 * format, so one renderer draws all three: `kind`; `scene` (null where the file holds no triangles: `empty`, and of
 * a slicer's print file, a 3MF of G-code, `sliced`); `meshData`, an STL's decode, whose bodies are split from it; and
 * `annotationUnits`, the unit of the scene's coordinates that a prompt's ink is written in. Released by `releaseMesh`.
 * @param {{ name?: string }} [options]  `name`: the file's, an STL's one unnamed body's.
 * @returns {import("../workspace/document.js").DocumentReader<{ kind: string, scene: object | null, meshData: object | null,
 *   empty: boolean, sliced: boolean, annotationUnits: string }>}
 */
export function meshReader({ name = "" } = {}) {
  return async (document, { signal, onProgress }) => {
    onProgress(LOADING);
    const read = await loadMeshDocument(document, { signal });
    if (read.kind === "glb") {
      if (signal.aborted) { disposeGlbDocument(read.glb); throw signal.reason; }
      // A GLB's scene is in millimetres, whatever metres its file is written in.
      return { kind: "glb", scene: createGlbScene(THREE, read.glb), meshData: null, empty: false, sliced: false, annotationUnits: "mm" };
    }
    signal.throwIfAborted();
    const scene = buildMeshScene(THREE, read.meshData, { name });
    return { kind: read.kind, scene, meshData: read.kind === "stl" ? read.meshData : null, empty: !scene,
      sliced: !scene && Boolean(read.meshData.sliced), annotationUnits: scene?.units?.unit || "" };
  };
}

/** A mesh file's value let go: its scene (a GLB's, with the document it owns). */
export const releaseMesh = ({ scene }) => { scene?.dispose(); };
