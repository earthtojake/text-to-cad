import { useCallback, useMemo, useSyncExternalStore } from "react";
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from "./navigationGizmo.js";

const noSubscription = () => () => {};
const defaultGizmo = () => DEFAULT_NAVIGATION_GIZMO;

/**
 * The person's navigation, as a host hands it to the viewer (`ViewerHost.navigationGizmo`): the control every 3D view's
 * corner draws, kept in their settings for every CAD view (a CAD client's `navigation`, the live store
 * `@cad/core/client/personSetting.js` keeps over `/api/v1/settings`' `navigation`, as it keeps the Background). The
 * client reads it as the view starts and whenever the person comes back to the page; a change shows at once and is
 * kept. Until the first read answers, and with no store, it is the axis balls.
 *
 * @param {{ getSnapshot(): string, subscribe(listener: () => void): () => void, update(value: string): void } | null | undefined} navigation
 * @returns {{ value: "axes" | "cube", onChange: (value: string) => void } | null}  null with no store.
 */
export function useNavigationGizmo(navigation) {
  const value = normalizeNavigationGizmo(useSyncExternalStore(navigation?.subscribe ?? noSubscription,
    navigation?.getSnapshot ?? defaultGizmo, navigation?.getSnapshot ?? defaultGizmo));
  const onChange = useCallback(next => navigation?.update(normalizeNavigationGizmo(next)), [navigation]);
  return useMemo(() => (navigation ? { value, onChange } : null), [navigation, value, onChange]);
}
