import type { ComponentType } from 'react';
import { defineFileRenderer } from '../../file-viewer/registry.js';
import type { FileRendererProps } from '../../file-viewer/types.js';
import type { LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';
import { createCadPreferences, prepareWorkspaceEntry } from '../workspace/index.js';
import type { CadPreferenceSource, PreparedWorkspaceEntry, ViewerCommandSource, WorkspaceClientOption } from '../workspace/index.js';

export type { LiveCameraSnapshot, LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';

/**
 * A board's live state is the base state, its selection the board references a person or a host
 * picked (`blinky.kicad_pcb#R1.2`), plus the board's Display as a snapshot job reads it. Drawn flat,
 * it has no camera to pose: `resetCamera` fits the board again. Its Display is the person's.
 */
export type BoardLiveState = LiveViewState & {
  boardDisplay?: { mode: string; side: 'top' | 'bottom'; poured: boolean; layers?: string[] };
};
export type BoardLiveController = LiveViewController<BoardLiveState>;

export interface BoardRendererOptions {
  client: WorkspaceClientOption;
  preferences?: CadPreferenceSource;
  /** Host requests. One to select a reference selects it on a board read with its index (`#U3`, `#U3.9`, `#net:VIN`, `#track:<uuid>`, `#F.Cu@x10y5..x20y15`). */
  commands?: ViewerCommandSource;
  /** The mounted view's live command surface. `select` and `clearSelection` are the board's; a camera is declined, loudly (a board is drawn flat), and so are Display commands. */
  live?: LiveViewBinding<any>;
  /** The KiCad reader its files are plotted by, by default the page's one (`@cad/core`'s `sharedKicadPlotter`): a test's stand-in. */
  kicadPlotter?: { plot(request: { kind: string; path: string; files: [string, Uint8Array][]; sheet: string | null; index: boolean },
    options?: { signal?: AbortSignal }): Promise<any> } | null;
}
export interface PreparedBoardDocument extends PreparedWorkspaceEntry {
  services: Omit<BoardRendererOptions, 'client'> & { preferences: CadPreferenceSource };
}

/** A KiCad board. Never artifact-managed: the page draws the file as it is. */
export const BOARD_FILE = /\.kicad_pcb$/i;

/**
 * A `.kicad_pcb` is a flat view, as a `.dxf` is: the page's KiCad reader reads the board from its project's files,
 * layer by layer (`@cad/core`'s `lib/kicad`), and the client paints the layers on a canvas, with Select (its parts,
 * pads, nets, tracks, vias, zones, texts, dimensions and graphics, or a point or an area), Annotate and Measure, its Board and
 * Layers in the view's panel, its Side and the rest of Display in the navbar, and Preview, as a 3D file's, the board
 * as it is made, lit, in a view of its own (`BoardPreviewView.jsx`, a chunk of its own, loaded as Preview is first
 * entered). Registering loads no three.js, no viewport and no backend connection, and nor does a board until it is
 * previewed. It needs nothing of a host but its project's files, its document's (`boardReader.js`); a rewritten board, or
 * its `.kicad_pro`, reaches this tab as its document's next version (its `watch`), and its Export is its document's.
 *
 * It still opens a render session it never draws from, as a DXF does: that session is what registers the file as OPEN
 * with the client, whose catalog row it keeps current.
 */
export function createBoardRenderer({ client, ...options }: BoardRendererOptions) {
  const services = { ...options, preferences: options.preferences || createCadPreferences() };
  return defineFileRenderer<PreparedBoardDocument>({
    id: 'board',
    priority: 100,
    matches: (file) => BOARD_FILE.test(file.path) || BOARD_FILE.test(file.name),
    async prepare(context) {
      const prepared = await prepareWorkspaceEntry(client, context);
      return { ...prepared, data: { ...prepared.data, services } };
    },
    load: () => import('./BoardRenderer.jsx') as Promise<{ default: ComponentType<FileRendererProps<PreparedBoardDocument>> }>
  });
}
