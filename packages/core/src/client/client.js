import { createPersonSetting } from './personSetting.js';
import { DEFAULT_VIEWPORT_BACKGROUND, normalizeViewportBackground } from '../lib/viewportTheme.js';
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from '../lib/navigationGizmo.js';
import { createExportService } from './exports.js';
import { normalizeViewerOrigin } from '../lib/origin.js';
import { createViewCoreAt } from '../lib/xbf/viewCore.js';
import { createEngineDocuments } from './engineDocuments.js';
export * from '../lib/origin.js';

/** Whether `error` says the document a view asked for is not there (`CadDocuments.open`'s refusal). */
export function isMissingFileError(error) {
  return error?.code === 'cad-file-missing';
}

/**
 * The CAD service of a local engine (`CadService`): its documents, read by the engine's document routes and followed
 * through the host's events port, the export jobs every document's Export shares, and the page's view core, all with
 * the fetch the host sends every request with (the CAD app's goes through its tunnel). What the engine holds beside
 * its documents -- the home, the settings, the engine itself -- is its `Workspace` (`workspace.js`). Construction
 * starts no request.
 * @param {import("./types.js").CadClientOptions} options
 * @returns {import("./types.js").CadClient}
 */
export function createCadClient({ origin = '', fetch: fetchImpl = globalThis.fetch, viewCore = null, keepViewCore = false, events = null,
  store = null, given = null } = {}) {
  origin = normalizeViewerOrigin(origin);
  let disposed = false;
  // The view core every kernel document of this client is read by (made on its first document), its module beside the page.
  let core = viewCore;
  const coreOf = () => core || (core = createViewCoreAt({ origin, fetch: fetchImpl, keep: keepViewCore }));
  const documents = createEngineDocuments({ origin, fetch: fetchImpl, events, store, given });
  return {
    origin,
    documents,
    events,
    // The export jobs of every document (`/api/exports`): a job kept across a reload is picked up by them.
    exports: createExportService({ origin, fetch: fetchImpl }),
    viewCore: coreOf,
    dispose() {
      if (disposed) return;
      disposed = true;
      documents.cache.clear();
      if (core && core !== viewCore) core.dispose();
    },
  };
}
