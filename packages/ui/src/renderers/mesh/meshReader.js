import * as THREE from "three";
import { loadMeshDocument, peekMeshDocument } from "@cad/core/lib/render/meshDocument.js";
import { createGlbScene } from "@cad/core/lib/render/glbScene.js";
import { disposeGlbDocument } from "@cad/core/lib/render/glbMeshData.js";
import { buildMeshScene } from "@cad/core/lib/render/meshScene.js";
import { meshMadeOf } from "./view.js";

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
 * a slicer's print file, a 3MF of G-code, `sliced`); `meshData`, an STL's decode, whose bodies are split from it;
 * `readShort`, an STL that holds fewer whole triangles than its header counts (`{ held, stated }`: those it holds are
 * drawn, `readableStlBuffer`); and `annotationUnits`, the unit of the scene's coordinates that a prompt's ink is written
 * in. Released by `releaseMesh`.
 * @param {{ name?: string }} [options]  `name`: the file's, an STL's one unnamed body's.
 * @returns {import("../workspace/document.js").DocumentReader<{ kind: string, scene: object | null, meshData: object | null,
 *   empty: boolean, sliced: boolean, readShort: { held: number, stated: number } | null, annotationUnits: string }>}
 */
export function meshReader({ name = "" } = {}) {
  return async (document, { signal, onProgress }) => {
    onProgress(LOADING);
    const read = await loadMeshDocument(document, { signal });
    if (read.glb) {  // the decode's native glTF document, which a GLB's is
      // A read ended while it parsed: its native document is let go, never drawn.
      if (signal.aborted) { disposeGlbDocument(read.glb); throw signal.reason; }
      // A GLB's scene is in millimetres, whatever metres its file is written in.
      return { kind: read.kind, scene: createGlbScene(THREE, read.glb), meshData: null, empty: false, sliced: false, readShort: null,
        annotationUnits: "mm" };
    }
    signal.throwIfAborted();
    return trianglesValue(read, name);
  };
}

/** An STL's or a 3MF's value, of its decode: its scene, built here (views over the decode's arrays). */
function trianglesValue({ kind, meshData }, name) {
  const scene = buildMeshScene(THREE, meshData, { name });
  return { kind, scene, meshData: meshMadeOf(kind).of === "bodies" ? meshData : null, empty: !scene, sliced: !scene && Boolean(meshData.sliced),
    readShort: (scene && meshData.readShort) || null, annotationUnits: scene?.units?.unit || "" };
}

// The document each mesh file was last drawn of, by the backend that reads it (a host's `documents`) and the file as
// the view names it: what a file opened again is drawn of at once, where the page still holds its decode. A document
// is its listing, no bytes; the last `HELD` of a backend are kept.
const HELD = 32;
const drawnOf = new WeakMap();

/** `document` is on screen for `file` (`useDocument`'s `adopt`): remembered for the file's next open. */
export function rememberMesh(documents, file, document) {
  if (!documents || typeof documents !== "object") return;
  let files = drawnOf.get(documents);
  if (!files) drawnOf.set(documents, files = new Map());
  files.delete(file);
  files.set(file, document);
  while (files.size > HELD) files.delete(files.keys().next().value);
}

/**
 * What a mesh file opened again is drawn of on its first render (`useDocument`'s `initial`): the document it was last
 * drawn of and a value of the decode the page still holds of it (an STL's or a 3MF's; its scene built now), else null.
 * The hook opens the document all the same, and reads it only where its version has moved.
 */
export function heldMesh(documents, file, name = "") {
  const document = documents && typeof documents === "object" ? drawnOf.get(documents)?.get(file) : null;
  const held = document ? peekMeshDocument(document) : null;
  return held ? { document, value: trianglesValue(held, name) } : null;
}

/** A mesh file's value let go: its scene (a GLB's, with the document it owns). */
export const releaseMesh = ({ scene }) => { scene?.dispose(); };
