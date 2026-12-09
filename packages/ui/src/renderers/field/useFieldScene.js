import { useMemo, useState } from "react";
import * as THREE from "three";
import { buildFieldScene } from "@cad/core/lib/render/fieldScene.js";
import { useDocument } from "../workspace/useDocument.js";

/** What a field's load says before its engine answers: its field is compiled. */
export const FIELD_OPENING = Object.freeze({ phase: "read", label: "Compiling field", done: 0, total: 0, determinate: false });

// The panel the payload fills is painted before the scene is built: its first frame compiles the field's program.
const painted = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
const releaseField = value => value?.scene?.dispose();

/**
 * The reader of a GSL model's document (`DocumentReader`): its field as its engine compiles it (`document.field`, a
 * local engine's alone), then each texture it names, built into the scene that marches it (`buildFieldScene`). The
 * engine keeps the field by the model's bytes, and a field read before is asked by its key (its `etag`): a version of
 * the model that compiles to the same field is the value on screen again, nothing rebuilt. `onPayload` is told of each
 * field as soon as it is read, before its scene is built and its program compiled (seconds, on the first frame that
 * draws it).
 * @param {{ onPayload?: (payload: object) => void }} [options]
 * @returns {import("../workspace/document.js").DocumentReader<{ payload: object, scene: object }>}
 */
export function fieldReader({ onPayload = () => {} } = {}) {
  return async (document, { previous, signal }) => {
    const field = document.field;
    if (typeof field?.payload !== "function") {
      throw new Error(`${document.name} is drawn from the field its engine compiles of it, and this host compiles none: a GSL model is drawn by cad on the computer that holds it.`);
    }
    const held = previous[0] || null;
    const answer = await field.payload({ signal, etag: held?.payload?.key || "" });
    signal.throwIfAborted();
    if (answer?.unchanged && held) return held;
    onPayload(answer);
    await painted();
    const textures = Object.fromEntries(await Promise.all((answer.textures || []).map(
      async texture => [texture.name, await field.texture(texture.name, { signal })])));
    signal.throwIfAborted();
    return { payload: answer, scene: buildFieldScene(THREE, answer, textures) };
  };
}

/**
 * The model's field as the scene on screen, read from its document and followed as it changes (`useDocument`): a new
 * version is compiled behind the scene on screen, which stays (with the error beside it, where that version does not
 * compile) until the new one is ready.
 *
 * `payload` is the field as read, as soon as it is read: what the view's panel shows of the model (its sliders) needs
 * no scene, so it is shown, and painted, before the scene is built. Until the field of a new version is read, the last
 * one stays. `enabled` false (a device that cannot draw it, `FieldDevice.jsx`): nothing read, nothing built.
 *
 * @param {{ documents: import("@cad/core/client").CadDocuments | null | undefined, file: string, enabled?: boolean,
 *   onGone?: (() => void) | null }} options
 * @returns {{ scene: object | null, payload: object | null, load: import("../workspace/document.js").DocumentLoad<{ payload: object, scene: object }> }}
 */
export function useFieldScene({ documents, file, enabled = true, onGone = null }) {
  const [read, setRead] = useState(null);
  const reader = useMemo(() => fieldReader({ onPayload: setRead }), []);
  const load = useDocument({ documents, file: enabled ? file : "", read: reader, release: releaseField, opening: FIELD_OPENING, onGone });
  const scene = enabled ? load.value?.scene || null : null;
  const payload = enabled ? read || load.value?.payload || null : null;
  return { scene, payload, load };
}
