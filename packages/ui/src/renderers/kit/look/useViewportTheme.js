import { useCallback, useMemo } from "react";
import { backgroundChoice, useViewerHost } from "../../../host/context.js";
import { normalizeViewportBackground, resolveViewportTheme } from "@cad/core/lib/viewportTheme.js";

/**
 * The viewport's theme, live: what the model area is drawn in, apart from the app's chrome
 * (`@cad/core/lib/viewportTheme.js`). The person's Background, the host's (`ViewerHost.background`: the same in every
 * file and every CAD view), System by default, which follows the app's colour scheme.
 *
 * `{ background, scheme, canvas, gradient, setBackground }`: a view draws its scene in `scheme`, on
 * `canvas` (a 3D view's background `gradient`, top to bottom, where there is one), and hands
 * `ViewFrame` the theme so what it draws over the picture (labels, chips, the cube, the corner's
 * bare buttons) takes it too; `setBackground` is Display's Background.
 *
 * @param {{ viewportBackground?: string } | null | undefined} preferences  The renderer's preferences: their
 *   `viewportBackground` (`createCadPreferences`'), where the host keeps no Background.
 * @param {((patch: object) => void) | null | undefined} onPreferenceChange
 */
export function useViewportTheme(preferences, onPreferenceChange = null) {
  const { environment, background: saved } = useViewerHost();
  const background = backgroundChoice(saved, preferences?.viewportBackground);
  const setBackground = useCallback(value => onPreferenceChange?.({ viewportBackground: normalizeViewportBackground(value) }), [onPreferenceChange]);
  const change = saved?.onChange;
  return useMemo(() => ({ ...resolveViewportTheme(background, environment.colorScheme), setBackground: change ?? setBackground }),
    [background, environment.colorScheme, change, setBackground]);
}

/** Display's Background, as its card's group takes it (`DisplaySettings.jsx`): the choice and its change. */
export function viewportBackgroundControl(viewport) {
  return viewport?.setBackground ? { value: viewport.background, onChange: viewport.setBackground } : null;
}
