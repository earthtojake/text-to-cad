import { useEffect, useRef } from "react";

// A GSL model is drawn by running the shader omega writes of its field on the GPU, as it is written, or not at all: a
// device that cannot run it (its WebGL context lost while it does, no context to run it in, a program it cannot
// link, a limit the field needs more of) is said to, once, and the view stops there: the shell's card, the field gone
// from a viewport of its own made afresh (`FieldRenderer.jsx`). No retry by itself, no draw around it (fewer pixels,
// fewer steps, another shader): the person's one way on is Try again, which reloads the view.

// What each failure is, said in English in the card's Details (`fieldScene.js`'s `setFailureListener` names the last two).
const CAUSES = Object.freeze({
  lost: "The WebGL context was lost while the field's shader ran.",
  unavailable: "No WebGL context could be had to run the field's shader in.",
  shader: "The field's shader did not compile or link on this GPU.",
  unsupported: "This GPU allows less than the field's shader needs."
});

/** The card a field this device cannot draw shows (the shell's `load.alert`), said in the view's language. */
export function fieldDeviceAlert(failure, { file = "", t }) {
  const kind = Object.hasOwn(CAUSES, failure?.kind) ? failure.kind : "lost";
  return {
    severity: "error",
    blocking: true,
    summary: t("gsl.device.summary"),
    title: t("gsl.device.title"),
    message: t(`gsl.device.${kind}`),
    recovery: t("gsl.device.recovery"),
    reload: true,
    retryLabel: t("update.retry"),
    // The device's, not cad's: an issue is asked for only where the shader is ours to fix.
    reportable: kind === "shader",
    details: [file && `File: ${file}`, `Cause: ${CAUSES[kind]}`, failure?.detail].filter(Boolean).join("\n")
  };
}

/**
 * Whether the page can have a working WebGL 2 context at all just now: asked once, of a canvas of its own, where the
 * view could not start. WebKit hands over a context already lost while its GPU process cannot make one.
 */
export function webGlContextUnavailable() {
  try {
    const context = document.createElement("canvas").getContext("webgl2");
    const unavailable = !context || context.isContextLost();
    context?.getExtension("WEBGL_lose_context")?.loseContext();
    return unavailable;
  } catch {
    return true;
  }
}

/**
 * Hears, for a viewport drawing the field (the editor's, Preview's), that this device cannot: its context lost while the
 * field is on it, or the scene's own word (`setFailureListener`). Draws nothing.
 *
 * @param {{ viewport: { runtimeRef: { current: object | null }, viewerReadyTick?: number }, scene: object | null,
 *   onFailure: (failure: { kind: string, detail?: string }) => void }} props
 */
export function FieldDeviceWatch({ viewport, scene, onFailure }) {
  const failRef = useRef(onFailure);
  failRef.current = onFailure;
  const tick = viewport.viewerReadyTick;
  useEffect(() => {
    const canvas = viewport.runtimeRef.current?.renderer?.domElement;
    if (!canvas || !scene) return undefined;
    const lost = () => failRef.current({ kind: "lost" });
    canvas.addEventListener("webglcontextlost", lost, false);
    scene.setFailureListener?.(failure => failRef.current(failure));
    return () => {
      canvas.removeEventListener("webglcontextlost", lost, false);
      scene.setFailureListener?.(null);
    };
  }, [viewport.runtimeRef, scene, tick]);
  return null;
}
