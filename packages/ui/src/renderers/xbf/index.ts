import type { ComponentType } from 'react';
import { defineFileRenderer } from '../../file-viewer/registry.js';
import type { FileRendererProps } from '../../file-viewer/types.js';
import type { LiveViewBinding } from '../kit/shell/liveBinding.js';
import { createCadPreferences, prepareWorkspaceEntry } from '../workspace/index.js';
import type { CadPreferenceSource, PreparedWorkspaceEntry, ViewerCommandSource, WorkspaceClientOption } from '../workspace/index.js';

export type { LiveCameraSnapshot, LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';

export interface XbfRendererOptions {
  client: WorkspaceClientOption;
  preferences?: CadPreferenceSource;
  /** Host requests. One to select a reference is consumed and declined in words. */
  commands?: ViewerCommandSource;
  /** The mounted view's live command surface. */
  live?: LiveViewBinding<any>;
}
export interface PreparedXbfDocument extends PreparedWorkspaceEntry {
  services: Omit<XbfRendererOptions, 'client'> & { preferences: CadPreferenceSource };
}
/** What the engine reads and serves as a document: an `.xbf` (a model's), and a STEP. */
export const ENGINE_DOCUMENT_FILE = /\.(?:xbf|step|stp)$/i;

/**
 * The xbf renderer: a kernel document -- a model's `.xbf`, named by its id or opened from disk, and a STEP -- read
 * from its file in the page by the view core (`xbfReader.js`), through the host's documents (`client.documents`,
 * `useDocument`): an engine's, a share's, files in hand. Registers without loading three.js, a viewport or a
 * backend connection.
 */
export function createXbfRenderer({ client, ...options }: XbfRendererOptions) {
  const services = { ...options, preferences: options.preferences || createCadPreferences() };
  return defineFileRenderer<PreparedXbfDocument>({
    id: 'xbf',
    // An .xbf and a STEP are this one's, above any renderer that takes whatever the viewer calls CAD,
    // and so is a document the engine holds by its id alone (a model's: `cad-document`).
    priority: 110,
    matches: (file) => ENGINE_DOCUMENT_FILE.test(file.path) || file.mediaType === 'cad-document',
    async prepare(context) {
      const prepared = await prepareWorkspaceEntry(client, context);
      return { ...prepared, data: { ...prepared.data, services } };
    },
    load: () => import('./XbfRenderer.jsx') as Promise<{ default: ComponentType<FileRendererProps<PreparedXbfDocument>> }>
  });
}
