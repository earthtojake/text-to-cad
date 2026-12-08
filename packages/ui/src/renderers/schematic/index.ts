import type { ComponentType } from 'react';
import { defineFileRenderer } from '../../file-viewer/registry.js';
import type { FileRendererProps } from '../../file-viewer/types.js';
import type { LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';
import { createCadPreferences, prepareWorkspaceEntry } from '../workspace/index.js';
import type { CadPreferenceSource, PreparedWorkspaceEntry, ViewerCommandSource, WorkspaceClientOption } from '../workspace/index.js';

export type { LiveCameraSnapshot, LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';

/**
 * A schematic's live state is the base state, its selection the references a person or a host picked
 * (`divider.kicad_sch#R1.2`), plus the sheet shown as a snapshot job reads it (`{ sheet, border }`: a snapshot is
 * drawn light, whatever the viewer's theme).
 * It has no camera: `resetCamera` fits the sheet again.
 */
export type SchematicLiveState = LiveViewState & {
  schematicDisplay?: { sheet: string; border: boolean };
};
export type SchematicLiveController = LiveViewController<SchematicLiveState>;

export interface SchematicRendererOptions {
  client: WorkspaceClientOption;
  preferences?: CadPreferenceSource;
  /** Host requests. One to select a reference selects it, showing the sheet it is on (`#U3`, `#U3.7`, `#net:VIN`, `#sheet:/Power/`). */
  commands?: ViewerCommandSource;
  /** The mounted view's live command surface. `select` and `clearSelection` are the schematic's; camera and Display commands are declined, loudly. */
  live?: LiveViewBinding<any>;
  /** The KiCad reader its files are plotted by, by default the page's one (`@cad/core`'s `sharedKicadPlotter`): a test's stand-in. */
  kicadPlotter?: { plot(request: { kind: string; path: string; files: [string, Uint8Array][]; sheet: string | null; index: boolean },
    options?: { signal?: AbortSignal }): Promise<any> } | null;
}
export interface PreparedSchematicDocument extends PreparedWorkspaceEntry {
  services: Omit<SchematicRendererOptions, 'client'> & { preferences: CadPreferenceSource };
}

/** A KiCad schematic. Never artifact-managed: the page draws the files as they are. */
export const SCHEMATIC_FILE = /\.kicad_sch$/i;

/**
 * A `.kicad_sch` is a flat view, as a board is: the page's KiCad reader reads the hierarchy from its document's files
 * (`schematicReader.js`: its index, then a sheet at a time), and the client paints it on a canvas, with Select,
 * Annotate and Measure, its Parts, Nets and Hierarchy in the view's panel, and its document's Export. Registering loads
 * no three.js, no viewport and no backend connection. A rewritten sheet reaches this tab as its document's next
 * version (its `watch`).
 *
 * It still opens a render session it never draws from, as a board does: that session is what registers the file as
 * OPEN with the client, whose catalog row it keeps current.
 */
export function createSchematicRenderer({ client, ...options }: SchematicRendererOptions) {
  const services = { ...options, preferences: options.preferences || createCadPreferences() };
  return defineFileRenderer<PreparedSchematicDocument>({
    id: 'schematic',
    priority: 100,
    matches: (file) => SCHEMATIC_FILE.test(file.path) || SCHEMATIC_FILE.test(file.name),
    async prepare(context) {
      const prepared = await prepareWorkspaceEntry(client, context);
      return { ...prepared, data: { ...prepared.data, services } };
    },
    load: () => import('./SchematicRenderer.jsx') as Promise<{ default: ComponentType<FileRendererProps<PreparedSchematicDocument>> }>
  });
}
