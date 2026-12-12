import { useMemo } from "react";
import { backgroundChoice, useViewerHost } from "../../../host/context.js";
import { resolveViewportTheme } from "@cad/core/lib/viewportTheme.js";

/**
 * The viewport's theme, live: what the model area is drawn in, apart from the app's chrome
 * (`@cad/core/lib/viewportTheme.js`). The person's Background, the host's (`ViewerHost.background`: the same in every
 * file and every CAD view), System by default, which follows the app's colour scheme.
 *
 * `{ background, scheme, canvas, gradient }`: a view draws its scene in `scheme`, on `canvas` (a 3D view's background
 * `gradient`, top to bottom, where there is one), and hands `ViewFrame` the theme so what it draws over the picture
 * (labels, chips, the cube, the display column's bare buttons) takes it too. The Background is the person's, chosen in
 * the viewer's Settings where the host keeps it (`ViewerHost.background`), else the tab's settings' own.
 *
 * @param {{ viewportBackground?: string } | null | undefined} preferences  The renderer's preferences: their
 *   `viewportBackground` (`createCadPreferences`'), where the host keeps no Background.
 */
export function useViewportTheme(preferences) {
  const { environment, background: saved } = useViewerHost();
  const background = backgroundChoice(saved, preferences?.viewportBackground);
  return useMemo(() => resolveViewportTheme(background, environment.colorScheme), [background, environment.colorScheme]);
}
