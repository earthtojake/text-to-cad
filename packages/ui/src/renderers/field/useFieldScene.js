import { useMemo, useState } from "react";
import * as THREE from "three";
import { DOCUMENT_MOVED } from "@cad/core/client";
import { buildFieldScene } from "@cad/core/lib/render/fieldScene.js";
import { DOCUMENT_UNREADABLE } from "@cad/core/lib/unreadable.js";
import { useDocument } from "../workspace/useDocument.js";

/** What a field's load says before its backend answers: its field is compiled. */
export const FIELD_OPENING = Object.freeze({ phase: "read", label: "Compiling field", done: 0, total: 0, determinate: false });

// The panel the payload fills is painted before the scene is built: its first frame compiles the field's program.
const painted = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
const releaseField = value => value?.scene?.dispose();

// A read of the model's pieces. What gsl refuses of the model is said as a model that does not compile (gsl's words
// and how to find the line), final until the model changes; what stood in gsl's way on this install (`refused`: no
// gsl here) is no word on the model, said as the request that failed, with the integration that makes the piece
// where the backend names it (`integration`: what this install lacks).
async function pieces(document, kind, ids, signal) {
  try {
    return await document.derived.read("", kind, ids, { signal });
  } catch (error) {
    if (error?.code !== DOCUMENT_UNREADABLE) throw error;
    const failure = { operation: "compiling", status: error.status, detail: [error.message, error.hint].filter(Boolean).join(" ") };
    if (error.refused) {
      throw Object.assign(new Error(error.message, { cause: error }), { refused: error.refused,
        ...(error.integration ? { integration: error.integration } : {}), failure: { ...failure, kind: "http" } });
    }
    throw Object.assign(error, { failure: { ...failure, kind: "compile" } });
  }
}
// A piece the store has none of: the model changed since its document was read, and is read again.
const moved = document => Object.assign(new Error(`${document.name} changed while it was read.`), { code: DOCUMENT_MOVED });

/**
 * The reader of a GSL model's document (`DocumentReader`): its field as its backend makes it of the document's
 * version (`document.derived`'s `field` piece, a local viewer's alone), then each texture it names (a `texture` piece,
 * `<version>/<name>`), built into the scene that marches it (`buildFieldScene`). A field is kept by the bytes of the
 * model and of what it reads (its `key`): a version of the model that compiles to the field on screen is the value on
 * screen again, nothing rebuilt. `onPayload` is told of each field as soon as it is read, before its scene is built
 * and its program compiled (seconds, on the first frame that draws it).
 * @param {{ onPayload?: (payload: object) => void }} [options]
 * @returns {import("../workspace/document.js").DocumentReader<{ payload: object, scene: object }>}
 */
export function fieldReader({ onPayload = () => {} } = {}) {
  return async (document, { previous, signal }) => {
    if (typeof document.derived?.read !== "function") {
      throw new Error(`${document.name} is drawn from the field its backend makes of it, and this host makes none: a GSL model is drawn by cad on the computer that holds it.`);
    }
    const held = previous[0] || null;
    const [bytes] = await pieces(document, "field", [document.version], signal);
    signal.throwIfAborted();
    if (!bytes) throw moved(document);
    let answer;
    try {
      answer = JSON.parse(new TextDecoder().decode(bytes));
    } catch (cause) {
      throw Object.assign(new Error(`The field read of ${document.name} is not JSON.`, { cause }), { code: DOCUMENT_UNREADABLE });
    }
    if (held && answer?.key && answer.key === held.payload?.key) return held;
    onPayload(answer);
    await painted();
    const names = (answer.textures || []).map(texture => texture.name);
    const read = names.length ? await pieces(document, "texture", names.map(name => `${document.version}/${name}`), signal) : [];
    signal.throwIfAborted();
    if (read.some(texels => !texels)) throw moved(document);
    return { payload: answer, scene: buildFieldScene(THREE, answer, Object.fromEntries(names.map((name, at) => [name, read[at]]))) };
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
