// A viewport outside the renderer shell: what `ShellViewport.jsx` needs from the view settings when
// nothing else applies them: Preview's own view (`PreviewView.jsx`). The shell (`useRendererShell.js`) applies its own, the
// same way, through the same pieces: `useAppliedViewSettings` and `projectionControl`.
import { useAppliedViewSettings } from "../view-settings/useAppliedViewSettings.js";

/**
 * The projection as Display's Projection row switches it: the view's settings' own, written back
 * through its store. `used(value)` counts the press, where the view counts them.
 */
export function projectionControl(store, scene, used = null) {
  return {
    value: scene.view.camera.projection,
    onChange: value => { used?.(value); store.patch({ camera: { projection: value } }); }
  };
}

/**
 * The applied view settings as a viewport's props: one coordinator over `desired` for the viewport in
 * `viewRef` (`scope`: what the viewport shows; a new one starts afresh). `update` is the coordinator's
 * result, the scene it has applied and its binding.
 * @returns {{ update: ReturnType<typeof useAppliedViewSettings>, props: object }}
 */
export function useStageView(desired, scope, viewRef, store = null) {
  const update = useAppliedViewSettings(desired, scope, viewRef, store);
  const drawn = update.scene;
  const props = {
    projection: drawn.camera.projection,
    focalLength: drawn.camera.focalLength,
    themeSettings: drawn.theme,
    displaySettings: drawn.display,
    appearance: drawn.appearance,
    receiveShadows: drawn.view.lighting.enabled,
    renderMode: drawn.render.enabled,
    renderConfiguration: drawn.render.configuration,
    quality: drawn.quality,
    viewUpdate: update
  };
  return { update, props };
}
