import { createCadClient } from "@cad/core/client";
import { viewerBase } from "./basePath.js";

/**
 * The web viewer's connection to the server it was loaded from. Its catalog is read every two
 * seconds while the page is seen. A hidden page asks nothing: it is read again the moment it is
 * shown (`CadViewer` refreshes the catalog on visibility and focus), so a tab in the background is
 * current when it is shown, and a build's feed reads the catalog itself when the build settles.
 * The CAD app polls nothing; this is the web's alone.
 *
 * The client's `origin` is the absolute address the page is served at: its origin plus the path a
 * deployment's own proxy mounts the viewer under (`basePath.js`, the page's own `<base href>`).
 * Absolute, so joining it to a URL that already carries it is a no-op: resources join again what
 * the catalog has already rebased.
 */
export function createWebCadClient({ document: page = globalThis.document, ...options } = {}) {
  const base = viewerBase(page);
  const at = page?.baseURI || globalThis.location?.href || "";
  const origin = base === "/" ? "" : at ? new URL(base, at).href.replace(/\/+$/u, "") : base.replace(/\/+$/u, "");
  return createCadClient({ origin, ...options, shouldPoll: () => page.visibilityState !== "hidden" });
}
