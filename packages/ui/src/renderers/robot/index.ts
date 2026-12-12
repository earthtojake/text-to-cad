import type { ComponentType } from 'react';
import { defineFileRenderer } from '../../file-viewer/registry.js';
import type { FileRendererProps } from '../../file-viewer/types.js';
import type { LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';
import { createCadPreferences, prepareWorkspaceEntry } from '../workspace/index.js';
import { robotView } from './view.js';
import type { CadPreferenceSource, PreparedWorkspaceEntry, ViewerCommandSource, WorkspaceClientOption } from '../workspace/index.js';

export type { LiveCameraSnapshot, LiveViewBinding, LiveViewController, LiveViewState } from '../kit/shell/liveBinding.js';

/** The live state of a mounted robot: the base state, plus what is selected in it. */
export interface RobotLiveState extends LiveViewState {
  /** The selected link, as the description names it. */
  selectedLinks: readonly string[];
  /** The selected mesh parts: a link's parts, or the named objects picked. */
  selectedPartIds: readonly string[];
}
export interface RobotLiveController extends LiveViewController<RobotLiveState> {
  clearSelection(): Promise<RobotLiveState>;
}
export interface RobotRendererOptions {
  client: WorkspaceClientOption;
  preferences?: CadPreferenceSource;
  /** Host requests. One to select a reference is consumed and declined in words: a robot description has none. */
  commands?: ViewerCommandSource;
  /** The mounted view's live command surface. `select` is declined, loudly; `clearSelection` clears the link selection. */
  live?: LiveViewBinding<any>;
}
export interface PreparedRobotDocument extends PreparedWorkspaceEntry {
  services: Omit<RobotRendererOptions, 'client'> & { preferences: CadPreferenceSource };
}


/** A `.urdf` or `.srdf` is shown as its kinematic tree. Registers without loading three.js, a viewport or a backend connection. */
export function createRobotRenderer({ client, ...options }: RobotRendererOptions) {
  const services = { ...options, preferences: options.preferences || createCadPreferences() };
  return defineFileRenderer<PreparedRobotDocument>({
    // The types it draws, its priority, its features and its icon: the view's own facts (`view.js`).
    ...robotView,
    async prepare(context) {
      const prepared = await prepareWorkspaceEntry(client, context);
      return { ...prepared, data: { ...prepared.data, services } };
    },
    load: () => import('./RobotRenderer.jsx') as Promise<{ default: ComponentType<FileRendererProps<PreparedRobotDocument>> }>
  });
}
