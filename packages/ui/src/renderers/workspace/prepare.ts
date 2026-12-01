import type { CadService } from '@cad/core/client';
import type { PrepareContext, PreparedDocument } from '../../file-viewer/types.js';

/** The CAD service a viewer renderer is registered with: ready, or obtained when a file first needs it. */
export type WorkspaceClientOption = CadService | ((context: PrepareContext) => Promise<CadService>);

/** What every viewer renderer's document starts from: the CAD service its document is read through. */
export interface PreparedWorkspaceEntry {
  client: CadService;
}

/**
 * The CAD service one file's view reads through. Construction of a renderer fetches nothing; this runs when the host
 * selected that renderer for a file, whose document the file source has just opened (and kept for the renderer's own
 * first open of it, `useDocument`): the renderer reads it, and follows it, through the service's documents.
 */
export async function prepareWorkspaceEntry(client: WorkspaceClientOption, context: PrepareContext): Promise<PreparedDocument<PreparedWorkspaceEntry>> {
  const connection = typeof client === 'function' ? await client(context) : client;
  context.signal.throwIfAborted();
  return { data: { client: connection } };
}
