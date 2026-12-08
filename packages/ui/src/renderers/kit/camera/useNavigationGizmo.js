import { useCallback, useMemo, useSyncExternalStore } from "react";
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from "./navigationGizmo.js";

const noSubscription = () => () => {};

/**
 * One of the person's own Display settings, as a host hands it to the viewer (`ViewerHost.navigationGizmo`,
 * `ViewerHost.showGrid`): kept in their settings for every CAD view by a CAD client's live store
 * (`@cad/core/client/personSetting.js` over `/api/v1/settings`, as it keeps the Background). The client reads it as the
 * view starts and whenever the person comes back to the page; a change shows at once and is kept. Until the first read
 * answers, and with no store, it is `fallback`.
 *
 * @template T
 * @param {{ getSnapshot(): T, subscribe(listener: () => void): () => void, update(value: T): void } | null | undefined} store
 * @param {(value: unknown) => T} normalize
 * @param {() => T} fallback
 * @returns {{ value: T, onChange: (value: T) => void } | null}  null with no store.
 */
function usePersonSetting(store, normalize, fallback) {
  const value = normalize(useSyncExternalStore(store?.subscribe ?? noSubscription, store?.getSnapshot ?? fallback, store?.getSnapshot ?? fallback));
  const onChange = useCallback(next => store?.update(normalize(next)), [store, normalize]);
  return useMemo(() => (store ? { value, onChange } : null), [store, value, onChange]);
}

const defaultGizmo = () => DEFAULT_NAVIGATION_GIZMO;
const noGrid = () => false;
const shown = value => value === true;

/**
 * The person's navigation: the control every 3D view's corner draws, the axis balls (the default) or the view cube.
 * @param {{ getSnapshot(): string, subscribe(listener: () => void): () => void, update(value: string): void } | null | undefined} navigation
 * @returns {{ value: "axes" | "cube", onChange: (value: string) => void } | null}  null with no store.
 */
export function useNavigationGizmo(navigation) {
  return usePersonSetting(navigation, normalizeNavigationGizmo, defaultGizmo);
}

/**
 * Whether the person's 3D views show the floor grid (on by default): Display's Show grid.
 * @param {{ getSnapshot(): boolean, subscribe(listener: () => void): () => void, update(value: boolean): void } | null | undefined} grid
 * @returns {{ value: boolean, onChange: (value: boolean) => void } | null}  null with no store.
 */
export function useShowGrid(grid) {
  return usePersonSetting(grid, shown, noGrid);
}

const alwaysShown = () => true;
const notHidden = value => value !== false;

/**
 * Whether the navbar shows one of its community buttons (Donate, Discord; shown by default): Settings' Community and
 * Donate's own X, kept as the grid is.
 * @param {{ getSnapshot(): boolean, subscribe(listener: () => void): () => void, update(value: boolean): void } | null | undefined} button
 * @returns {{ value: boolean, onChange: (value: boolean) => void } | null}  null with no store.
 */
export function useShownButton(button) {
  return usePersonSetting(button, notHidden, alwaysShown);
}

const neverYet = () => false;
const once = value => value === true;

/**
 * Whether the person has done something once, for good (false until then): Discord opened from the navbar, after
 * which its button is quiet. Kept as the grid is.
 * @param {{ getSnapshot(): boolean, subscribe(listener: () => void): () => void, update(value: boolean): void } | null | undefined} flag
 * @returns {{ value: boolean, onChange: (value: boolean) => void } | null}  null with no store.
 */
export function useOnceFlag(flag) {
  return usePersonSetting(flag, once, neverYet);
}
