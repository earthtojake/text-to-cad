import { createContext, useContext, useSyncExternalStore } from 'react';
import type { RefObject } from 'react';
import type { Workspace } from '@cad/core/client';
import type { ViewerHost } from './types.js';

export const ViewerElementContext = createContext<RefObject<HTMLDivElement | null> | null>(null);
export const ViewerHostContext = createContext<ViewerHost | null>(null);
/** The page's engine workspace (`@cad/core/client`'s `Workspace`), where it has one (`CadViewer` provides it): none on a share's page. */
export const WorkspaceContext = createContext<Workspace | null>(null);
/** The person's Background as the host keeps it (`ViewerHost.background`), else `fallback` (System, where that is none). */
export function backgroundChoice(source?: ViewerHost['background'], fallback?: string) {
  return source ? source.value : fallback;
}
export function useViewerHost(): ViewerHost {
  const host = useContext(ViewerHostContext);
  if (!host) throw new Error('FileViewer requires an explicit ViewerHost. Supply file, clipboard and prompt services from the app.');
  return host;
}
export function usePromptDestination() {
  const { promptContext } = useViewerHost();
  return useSyncExternalStore(promptContext.subscribe, promptContext.getSnapshot, promptContext.getSnapshot);
}
