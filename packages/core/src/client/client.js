import { normalizeViewerOrigin } from '../lib/origin.js';
import { createViewCoreAt } from '../lib/xbf/libcad.js';
import { createEngineDocuments } from './engineDocuments.js';

/** Whether `error` says the document a view asked for is not there (`CadDocuments.open`'s refusal). */
export function isMissingFileError(error) {
  return error?.code === 'cad-file-missing';
}

/**
 * The CAD service of a local engine (`CadService`): its documents, read by the engine's document routes and followed
 * through the host's events port, their exports written by the engine, and the page's view core (which a local
 * engine's documents never open: it makes what a page draws of each, a preview's too), all with
 * the fetch the host sends every request with (the CAD app's goes through its tunnel). What the engine holds beside
 * its documents -- the home, the settings, the engine itself -- is its `Workspace` (`workspace.js`). Construction
 * starts no request.
 * @param {import("./types.js").CadClientOptions} options
 * @returns {import("./types.js").CadClient}
 */
export function createCadClient({ origin = '', fetch: fetchImpl = globalThis.fetch, viewCore = null, keepViewCore = false, events = null,
  store = null, given = null, derived = null } = {}) {
  origin = normalizeViewerOrigin(origin);
  let disposed = false;
  // The view core every kernel document of this client is read by (made on its first document), its module beside the page.
  let core = viewCore;
  const coreOf = () => core || (core = createViewCoreAt({ origin, fetch: fetchImpl, keep: keepViewCore }));
  const documents = createEngineDocuments({ origin, fetch: fetchImpl, events, store, given, derived });
  return {
    origin,
    documents,
    events,
    viewCore: coreOf,
    dispose() {
      if (disposed) return;
      disposed = true;
      documents.cache.clear();
      if (core && core !== viewCore) core.dispose();
    },
  };
}
