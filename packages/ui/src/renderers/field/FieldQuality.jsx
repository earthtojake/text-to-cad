import { useEffect } from "react";

/**
 * A field's frames as the view draws them (`fieldQuality.js`, its scene's `quality`): the view draws a frame only when
 * asked (a field's frame can cost tens of milliseconds, so the loop is not held open through a gesture), caps its pixel
 * ratio at the draft's while the camera moves, takes the cap again when frames' cost moves the draft mid-gesture, and
 * draws the frames a draft owes until the picture is whole. Draws nothing itself: the viewport's layer hosts it.
 *
 * @param {{ viewport: { runtimeRef: { current: object | null }, viewerReadyTick?: number }, scene: object | null }} props
 */
export default function FieldQuality({ viewport, scene }) {
  const tick = viewport.viewerReadyTick;
  useEffect(() => {
    const runtime = viewport.runtimeRef.current;
    if (!runtime || !scene?.quality || typeof scene.setFrameRequest !== "function") return undefined;
    const kept = { renderOnDemandOnly: runtime.renderOnDemandOnly, resolveExtraPixelRatioCap: runtime.resolveExtraPixelRatioCap };
    runtime.renderOnDemandOnly = true;
    runtime.resolveExtraPixelRatioCap = interaction => scene.quality.pixelRatioCap(interaction);
    let timer = 0;
    scene.setFrameRequest(({ refine, draftChanged }) => {
      // The drawing buffer is not resized in the middle of a draw: the new cap is taken after it.
      if (draftChanged && runtime.interactionState?.active) {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => { runtime.refreshRenderQuality?.(); runtime.requestFrame?.(); }, 0);
      }
      if (refine) runtime.requestFrame?.();
    });
    return () => {
      window.clearTimeout(timer);
      scene.setFrameRequest(null);
      Object.assign(runtime, kept);
    };
  }, [viewport.runtimeRef, scene, tick]);
  return null;
}
