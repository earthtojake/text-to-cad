import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from "./navigationGizmo.js";

/**
 * One of the person's own Display settings, as a host hands it to the viewer (`ViewerHost.navigationGizmo`,
 * `ViewerHost.showGrid`): kept in their settings for every CAD view through a CAD client's call (`navigation`, `grid`:
 * `/api/v1/settings`), as the language is (`useLanguage`). Read as the view starts and whenever the person comes back
 * to the page (another view may have changed it); a change shows at once and is kept, and one the server refuses or
 * never answers is read again. Until the first read answers, and with no call, it is `fallback`.
 *
 * @template T
 * @param {((value?: T) => Promise<Record<string, unknown> | null | undefined>) | null | undefined} call
 * @param {{ field: string, normalize: (value: unknown) => T, fallback: T }} shape  The answer's field and its reading.
 * @returns {{ value: T, onChange: (value: T) => void } | null}  null with no call.
 */
export function usePersonSetting(call, { field, normalize, fallback }) {
  const [value, setValue] = useState(fallback);
  const turn = useRef(0);
  const read = useCallback(function read(change) {
    if (typeof call !== "function") return;
    const mine = ++turn.current;
    void Promise.resolve().then(() => call(change)).then(
      next => { if (mine === turn.current) setValue(normalize(next?.[field])); },
      () => { if (change !== undefined && mine === turn.current) read(); });
  // The shape is the caller's constant.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [call]);
  useEffect(() => { read(); }, [read]);
  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const recheck = () => read();
    window.addEventListener("focus", recheck);
    return () => window.removeEventListener("focus", recheck);
  }, [read]);
  const onChange = useCallback(next => {
    const wanted = normalize(next);
    setValue(wanted);
    read(wanted);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [read]);
  return useMemo(() => (typeof call === "function" ? { value, onChange } : null), [call, value, onChange]);
}

const NAVIGATION = Object.freeze({ field: "gizmo", normalize: normalizeNavigationGizmo, fallback: DEFAULT_NAVIGATION_GIZMO });
const GRID = Object.freeze({ field: "show", normalize: value => value === true, fallback: false });

/**
 * The person's navigation: the control every 3D view's corner draws, the axis balls (the default) or the view cube.
 * @param {((gizmo?: "axes" | "cube") => Promise<{ gizmo?: string } | null | undefined>) | null | undefined} navigation
 * @returns {{ value: "axes" | "cube", onChange: (value: string) => void } | null}
 */
export function useNavigationGizmo(navigation) {
  return usePersonSetting(navigation, NAVIGATION);
}

/**
 * Whether the person's 3D views show the floor grid (off by default).
 * @param {((show?: boolean) => Promise<{ show?: boolean } | null | undefined>) | null | undefined} grid
 * @returns {{ value: boolean, onChange: (value: boolean) => void } | null}
 */
export function useShowGrid(grid) {
  return usePersonSetting(grid, GRID);
}
