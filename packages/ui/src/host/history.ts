import { useCallback, useMemo, useSyncExternalStore } from 'react';
import type { HomeLocation } from './types.js';

/**
 * Where a view is: a document, by its id (`document`), or, with none (`''`), the home at a place on it (`place`;
 * Recents where none is named).
 */
export interface ViewStep { document: string; place: HomeLocation }

/**
 * Where a host keeps a view's history (`CadViewer`'s `history`): the browser's address and its own Back and Forward on
 * the web (`/p/<id>`, the home's places in its query), memory in a page in an app's frame (`createMemoryHistory`). The
 * view asks it where it is and has it go elsewhere; the host says when it moved by itself (the browser's Back).
 */
export interface HistoryPort {
  /** The step on screen now: the same object until it moves. */
  current(): ViewStep;
  /** Hear the history move: the view's own moves and the host's. Answers how to stop. */
  subscribe(listener: () => void): () => void;
  /** Make `step` the one on screen: a new step after this one (`push`), or this one's, in its place (`replace`). */
  go(step: ViewStep, how?: 'push' | 'replace'): void;
  /**
   * Back and Forward drawn by the view (its navbar's, after the logo), where the host's page has none of its own (a page
   * in an app's frame). The web's are the browser's: none here.
   */
  readonly controls?: { canGoBack(): boolean; canGoForward(): boolean; back(): void; forward(): void };
  /** A step's own address, where the host's pages have addresses (a real link, a new tab): null for a step with none. */
  hrefOf?(step: ViewStep): string | null;
}

export const RECENTS_PLACE: HomeLocation = Object.freeze({ view: 'recents' }) as HomeLocation;
const placeKey = (place: HomeLocation) => (place.view === 'project' ? `project:${place.project}\n${place.path ?? ''}` : place.view);
/** Whether two steps are one: the same document, or the home at the same place. */
export const sameStep = (a: ViewStep, b: ViewStep) => a.document === b.document && (a.document !== '' || placeKey(a.place) === placeKey(b.place));

/** The history a page with no address keeps (a page in an app's frame), in memory: at most `limit` steps, the oldest going first. */
export function createMemoryHistory(first: ViewStep, { limit = 100 }: { limit?: number } = {}): HistoryPort {
  let entries: ViewStep[] = [first];
  let index = 0;
  const listeners = new Set<() => void>();
  const moved = () => { for (const listener of [...listeners]) listener(); };
  return {
    current: () => entries[index],
    subscribe(listener) { listeners.add(listener); return () => { listeners.delete(listener); }; },
    go(step, how = 'push') {
      if (how === 'replace') entries = [...entries.slice(0, index), step, ...entries.slice(index + 1)];
      else { entries = [...entries.slice(0, index + 1), step].slice(-limit); index = entries.length - 1; }
      moved();
    },
    controls: {
      canGoBack: () => index > 0,
      canGoForward: () => index < entries.length - 1,
      back() { if (index > 0) { index -= 1; moved(); } },
      forward() { if (index < entries.length - 1) { index += 1; moved(); } },
    },
  };
}

/**
 * A view's history over its host's port, ONE implementation for every host: where it is (`step`, read again as the port
 * moves), `go` there -- a new step, none where it is that step already (a press on what is on screen adds nothing),
 * `replace` for this step's place -- and Back and Forward where the view draws them (`controls`, `FileViewer`'s
 * `history`), and each step's address where the host has addresses.
 */
export function useViewerHistory(port: HistoryPort) {
  const step = useSyncExternalStore(port.subscribe, port.current, port.current);
  const go = useCallback((next: ViewStep, how: 'push' | 'replace' = 'push') => {
    if (sameStep(port.current(), next)) return;
    port.go(next, how);
  }, [port]);
  const controls = port.controls;
  const canGoBack = controls?.canGoBack() ?? false, canGoForward = controls?.canGoForward() ?? false;
  const history = useMemo(() => (controls ? { canGoBack, canGoForward, back: controls.back, forward: controls.forward } : undefined),
    [controls, canGoBack, canGoForward, step]);
  const hrefOf = useMemo(() => (port.hrefOf ? (target: ViewStep) => port.hrefOf!(target) : null), [port]);
  return { step, go, history, hrefOf };
}
