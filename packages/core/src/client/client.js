import { normalizeViewerOrigin } from '../lib/origin.js';
import { createEngineDocuments } from './engineDocuments.js';

/** Whether `error` says the document a view asked for is not there (`CadDocuments.open`'s refusal). */
export function isMissingFileError(error) {
  return error?.code === 'cad-file-missing';
}

/**
 * The CAD service of a local engine (`CadService`): its documents, read by the engine's document routes and followed
 * through the host's events port, their exports written by the engine, and what it makes of each that a page draws
 * (`derived`: a preview's too), all with the fetch the host sends every request with (the CAD app's goes through its
 * tunnel). What the engine holds beside its documents -- the home, the settings, the engine itself -- is its
 * `Workspace` (`workspace.js`). Construction starts no request.
 * @param {import("./types.js").CadClientOptions} options
 * @returns {import("./types.js").CadClient}
 */
export function createCadClient({ origin = '', fetch: fetchImpl = globalThis.fetch, events = null, store = null, given = null,
  derived = null } = {}) {
  origin = normalizeViewerOrigin(origin);
  let disposed = false;
  const documents = createEngineDocuments({ origin, fetch: fetchImpl, events, store, given, derived });
  return {
    origin,
    documents,
    events,
    dispose() {
      if (disposed) return;
      disposed = true;
      documents.cache.clear();
    },
  };
}
