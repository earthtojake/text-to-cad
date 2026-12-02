import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DEFAULT_NAVIGATION_GIZMO, normalizeNavigationGizmo } from "./navigationGizmo.js";

/**
 * The person's navigation, as a host hands it to the viewer (`ViewerHost.navigationGizmo`): the control every 3D view's
 * corner draws, kept in their settings for every CAD view (a CAD client's `navigation`, `/api/v1/settings`'
 * `navigation`), as the language is (`useLanguage`). Read as the view starts and whenever the person comes back to the
 * page (another view may have changed it); a change shows at once and is kept, and one the server refuses or never
 * answers is read again. Until the first read answers, and with no call, it is the axis balls.
 *
 * @param {((gizmo?: "axes" | "cube") => Promise<{ gizmo?: string } | null | undefined>) | null | undefined} navigation
 * @returns {{ value: "axes" | "cube", onChange: (value: string) => void } | null}  null with no call.
 */
export function useNavigationGizmo(navigation) {
  const [value, setValue] = useState(DEFAULT_NAVIGATION_GIZMO);
  const turn = useRef(0);
  const read = useCallback(function read(change) {
    if (typeof navigation !== "function") return;
    const mine = ++turn.current;
    void Promise.resolve().then(() => navigation(change)).then(
      next => { if (mine === turn.current) setValue(normalizeNavigationGizmo(next?.gizmo)); },
      () => { if (change !== undefined && mine === turn.current) read(); });
  }, [navigation]);
  useEffect(() => { read(); }, [read]);
  useEffect(() => {
    if (typeof window === "undefined") return undefined;
    const recheck = () => read();
    window.addEventListener("focus", recheck);
    return () => window.removeEventListener("focus", recheck);
  }, [read]);
  const onChange = useCallback(next => {
    const wanted = normalizeNavigationGizmo(next);
    setValue(wanted);
    read(wanted);
  }, [read]);
  return useMemo(() => (typeof navigation === "function" ? { value, onChange } : null), [navigation, value, onChange]);
}
