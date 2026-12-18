import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { entryMeshAssetHash, entryMeshAssetUrl } from "@cad/core/lib/entryAssets.js";
import { isAbortError, loadRenderBlendDocument, loadRenderGlbDocument } from "@cad/core/lib/renderAssetClient.js";
import { disposeGlbDocument } from "@cad/core/lib/render/glbMeshData.js";
import { entrySourceFormat, RENDER_FORMAT } from "@cad/core/lib/fileFormats.js";
import { createGlbScene } from "@cad/core/lib/render/glbScene.js";

const READING = Object.freeze({ phase: "read", label: "Reading model", done: 0, total: 0, determinate: false });
const LOADING = Object.freeze({ phase: "geometry", label: "Loading geometry", done: 0, total: 1, determinate: true });

/**
 * The entry's bytes as the scene on screen. A new revision of the same file
 * replaces the scene when it is ready, so the previous one stays visible
 * meanwhile; the replaced scene, the scene of a closed file, and a document that
 * arrives after its request was abandoned are all released here. Nothing is
 * cached: a native scene is mutable animation state with exactly one owner.
 *
 * A `.blend` is read into the same document; `left` says what it holds that only Blender draws (null for a GLB).
 *
 * @returns {{ scene: object | null, left: object | null, revision: string, busy: boolean, progress: object | null, error: unknown }}
 */
export function useGlbScene({ entry, resources }) {
  const url = entryMeshAssetUrl(entry);
  const revision = entryMeshAssetHash(entry);
  const blend = entrySourceFormat(entry) === RENDER_FORMAT.BLEND;
  const [state, setState] = useState({ scene: null, left: null, revision: "", busy: true, progress: READING, error: null });
  const resourcesRef = useRef(resources);
  resourcesRef.current = resources;
  const sceneRef = useRef(null);
  const adopt = (scene) => {
    const previous = sceneRef.current;
    sceneRef.current = scene;
    previous?.dispose();
  };
  useEffect(() => () => adopt(null), []);
  useEffect(() => {
    if (!url) {
      adopt(null);
      setState({ scene: null, left: null, revision, busy: false, progress: null,
        error: new Error(`GLB entry is missing its GLB asset: ${entry?.file || "(unknown)"}`) });
      return undefined;
    }
    const controller = new AbortController();
    setState(current => ({ ...current, busy: true, progress: current.scene ? current.progress : LOADING, error: null }));
    const options = { resources: resourcesRef.current, signal: controller.signal };
    const loading = blend ? loadRenderBlendDocument(url, options) : loadRenderGlbDocument(url, options).then(document => ({ document, left: null }));
    loading.then(({ document, left }) => {
      if (controller.signal.aborted) { disposeGlbDocument(document); return; }
      const scene = createGlbScene(THREE, document);
      adopt(scene);
      setState({ scene, left, revision, busy: false, progress: null, error: null });
    }, (error) => {
      if (controller.signal.aborted || isAbortError(error)) return;
      adopt(null);
      setState({ scene: null, left: null, revision, busy: false, progress: null, error });
    });
    return () => controller.abort();
  }, [url, revision, blend]);
  return state;
}
