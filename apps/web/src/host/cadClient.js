import { createCadClient } from "@cad/core/client";
import { viewerBase } from "./basePath.js";

/**
 * The web viewer's connection to the server it was loaded from. Its catalog is read every two
 * seconds while the page is seen. A hidden page asks nothing: it is read again the moment it is
 * shown (`CadViewer` refreshes the catalog on visibility and focus), so a tab in the background is
 * current when it is shown, and a build's feed reads the catalog itself when the build settles.
 * The CAD app polls nothing; this is the web's alone.
 *
 * The client's `origin` is the path the page is served under, not an address: the server's root on a
 * person's machine, `/cad-viewer` behind a deployment's own proxy (the page's own `<base href>`,
 * `basePath.js`). The client joins every address it asks for onto it, so a proxy forwards what the
 * page asks instead of rewriting the bundle. A caller that names one keeps it.
 */
export function createWebCadClient({ document: page = globalThis.document, ...options } = {}) {
  return createCadClient({ origin: viewerBase(page), ...options, shouldPoll: () => page.visibilityState !== "hidden" });
}
