import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { buildFieldScene } from "@cad/core/lib/render/fieldScene.js";

const COMPILING = Object.freeze({ phase: "read", label: "Compiling field", done: 0, total: 0, determinate: false });

/**
 * The model's field as the scene on screen: one `GET <document>/field` for the file, then each
 * texture it names, built into the scene that marches it (`buildFieldScene`). The server keeps the
 * field by the model's bytes, so reopening a file compiles nothing. A new revision of the same file
 * replaces the scene when it is ready, so the previous one stays visible meanwhile, and stays, with
 * the error beside it, if that revision does not compile.
 *
 * `payload` is the field as read, as soon as it is read: what the view's panel shows of the model (its sliders) needs
 * no scene, so it is shown, and painted, before the scene is built and its program compiled (seconds, on the first
 * frame that draws it). Until the payload of a new revision is read, the last one stays. `enabled` false: none of it.
 *
 * @returns {{ scene: object | null, payload: object | null, revision: string, busy: boolean, progress: object | null, error: unknown }}
 */
export function useFieldScene({ client, file, revision = "", enabled = true }) {
  const [state, setState] = useState({ scene: null, payload: null, file: "", revision: "", busy: true, progress: COMPILING, error: null });
  const sceneRef = useRef(null);
  const adopt = (scene) => {
    const previous = sceneRef.current;
    sceneRef.current = scene;
    previous?.dispose();
  };
  useEffect(() => () => adopt(null), []);
  useEffect(() => {
    // Not drawn here (a device that cannot, `FieldDevice.jsx`): nothing read, nothing built.
    if (!enabled) {
      adopt(null);
      setState({ scene: null, payload: null, file, revision, busy: false, progress: null, error: null });
      return undefined;
    }
    if (!file) {
      adopt(null);
      setState({ scene: null, payload: null, file, revision, busy: false, progress: null, error: new Error("This model has no file to read.") });
      return undefined;
    }
    const controller = new AbortController();
    const { signal } = controller;
    setState(current => ({ ...current, busy: true, progress: current.scene && current.file === file ? current.progress : COMPILING, error: null }));
    (async () => {
      const payload = await client.fieldPayload(file, { signal });
      if (signal.aborted) return;
      setState(current => ({ ...current, payload }));
      // The panel the payload fills is painted before the scene is built: its first frame compiles the field's program.
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const textures = Object.fromEntries(await Promise.all((payload.textures || []).map(
        async (texture) => [texture.name, await client.fieldTexture(file, texture.name, { signal })])));
      if (signal.aborted) return;
      const scene = buildFieldScene(THREE, payload, textures);
      adopt(scene);
      setState({ scene, payload, file, revision, busy: false, progress: null, error: null });
    })().catch((error) => {
      if (signal.aborted) return;
      // A revision that does not compile leaves the one on screen there, the error beside it.
      setState(current => ({ scene: current.file === file ? current.scene : null, payload: current.file === file || current.payload ? current.payload : null,
        file, revision, busy: false, progress: null, error }));
    });
    return () => controller.abort();
  }, [client, file, revision, enabled]);
  return state;
}
